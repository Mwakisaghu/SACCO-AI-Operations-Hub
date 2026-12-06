"""Deterministic, explainable matching engine.

Sign convention: Txn.amount is signed with + = money INTO the bank account on both sides
(bank: credit - debit; cashbook GL: debit - credit), so equal amounts mean the same money.

Rule hierarchy (each rule only sees transactions not taken by an earlier rule):

  R1  EXACT_REFERENCE_AMOUNT   reference equal (or same cheque/core number) and amount equal,
                               dates within the reference window                    -> exact
  R1b REFERENCE_AMOUNT_TOLERANCE  reference equal, amount differs but within the configured
                               amount tolerance                                     -> suggested
  R2  EXACT_AMOUNT_DATE        amount equal, dates within the date tolerance, references not
                               conflicting. Exact only if same date AND the pair is the only
                               candidate for both transactions; otherwise suggested
  R3  AMOUNT_DESCRIPTION       amount equal and description similarity >= threshold  -> suggested
                               (never exact: a similar description alone is not proof)
  R4  REFERENCE_SIMILARITY     references similar (not equal) and amount equal       -> suggested
  R6  SPLIT                    one bank transaction = sum of 2..N cashbook entries   -> group
  R7  CONSOLIDATED             2..N bank transactions = one cashbook entry           -> group

Each transaction is used by at most one match. Ties are broken by fixed keys (score, date
difference, date, amount, id) so the same inputs always give the same result, regardless
of input order.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from itertools import combinations
from typing import Literal

from app.agents.bank_reconciliation.domain.text import (
    compare_refs,
    description_similarity,
)

ZERO = Decimal("0.00")

RULE_LABELS = {
    "MANUAL": "Manual match",
    "R1_EXACT_REFERENCE_AMOUNT": "Exact reference and amount",
    "R1B_REFERENCE_AMOUNT_TOLERANCE": "Exact reference, amount within tolerance",
    "R2_EXACT_AMOUNT_DATE": "Exact amount and compatible date",
    "R3_AMOUNT_DESCRIPTION": "Exact amount and similar description",
    "R4_REFERENCE_SIMILARITY": "Similar reference and amount",
    "R6_SPLIT": "Split: one bank transaction, several cashbook entries",
    "R7_CONSOLIDATED": "Consolidated: several bank transactions, one cashbook entry",
}


@dataclass(frozen=True)
class Txn:
    id: str
    side: Literal["bank", "book"]
    date: date
    amount: Decimal
    reference: str | None = None
    description: str | None = None
    prior_period: bool = False

    @property
    def key(self):
        return (self.date, self.amount, self.id)


@dataclass(frozen=True)
class MatchConfig:
    date_tolerance_days: int = 3
    reference_date_window_days: int = 31
    group_date_window_days: int = 5
    amount_tolerance: Decimal = ZERO
    description_similarity_threshold: Decimal = Decimal("0.80")
    reference_similarity_threshold: Decimal = Decimal("0.85")
    max_group_size: int = 5
    max_group_candidates: int = 25
    auto_confirm_exact: bool = True

    def as_dict(self) -> dict:
        return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in self.__dict__.items()}


@dataclass
class Match:
    rule: str
    status: Literal["exact", "suggested", "group", "manual"]
    bank_ids: tuple[str, ...]
    book_ids: tuple[str, ...]
    score: Decimal
    amount_difference: Decimal          # sum(bank) - sum(book)
    date_difference_days: int           # largest absolute date gap within the match
    reference_comparison: dict
    description_comparison: dict
    evidence: dict = field(default_factory=dict)


@dataclass
class MatchResult:
    matches: list[Match]
    unmatched_bank: list[str]
    unmatched_book: list[str]
    config: dict
    stats: dict


def _days(a: date, b: date) -> int:
    return abs((a - b).days)


def _refs_conflict(c: dict) -> bool:
    return c["verdict"] == "different"


def _pair_match(rule: str, status: str, b: Txn, k: Txn, score: Decimal, evidence: dict) -> Match:
    rc = compare_refs(b.reference, k.reference)
    dsim = description_similarity(b.description, k.description)
    return Match(rule=rule, status=status, bank_ids=(b.id,), book_ids=(k.id,), score=score.quantize(Decimal("0.01")),
                 amount_difference=b.amount - k.amount, date_difference_days=_days(b.date, k.date),
                 reference_comparison=rc,
                 description_comparison={"bank": b.description, "book": k.description, "similarity": str(dsim)},
                 evidence={"rule": RULE_LABELS[rule], **evidence})


class _Engine:
    def __init__(self, bank: list[Txn], book: list[Txn], cfg: MatchConfig,
                 excluded_pairs: frozenset[tuple[str, str]]):
        self.cfg = cfg
        self.bank = sorted(bank, key=lambda t: t.key)
        self.book = sorted(book, key=lambda t: t.key)
        self.free_bank = {t.id for t in self.bank}
        self.free_book = {t.id for t in self.book}
        self.excluded = excluded_pairs
        self.matches: list[Match] = []
        # Index cashbook entries by amount for O(1) exact-amount lookups.
        self.book_by_amount: dict[Decimal, list[Txn]] = {}
        for t in self.book:
            self.book_by_amount.setdefault(t.amount, []).append(t)

    # -- helpers -------------------------------------------------------------------------
    def _avail_bank(self):
        return [t for t in self.bank if t.id in self.free_bank]

    def _avail_book(self):
        return [t for t in self.book if t.id in self.free_book]

    def _take(self, m: Match) -> None:
        self.free_bank.difference_update(m.bank_ids)
        self.free_book.difference_update(m.book_ids)
        self.matches.append(m)

    def _same_amount_candidates(self, b: Txn) -> list[Txn]:
        return [k for k in self.book_by_amount.get(b.amount, []) if k.id in self.free_book and (b.id, k.id) not in self.excluded]

    def _resolve(self, candidates: list[tuple[Decimal, int, Txn, Txn, str, str, dict]]) -> None:
        """Greedy assignment by (score desc, date gap, bank key, book key): deterministic."""
        candidates.sort(key=lambda c: (-c[0], c[1], c[2].key, c[3].key))
        for score, _gap, b, k, rule, status, ev in candidates:
            if b.id in self.free_bank and k.id in self.free_book:
                self._take(_pair_match(rule, status, b, k, score, ev))

    # -- rules ---------------------------------------------------------------------------
    def r1(self) -> None:
        c = self.cfg
        cands = []
        for b in self._avail_bank():
            pool = self._avail_book() if c.amount_tolerance > 0 else self._same_amount_candidates(b)
            for k in pool:
                if (b.id, k.id) in self.excluded or _days(b.date, k.date) > c.reference_date_window_days:
                    continue
                if (b.amount > 0) != (k.amount > 0):
                    continue
                rc = compare_refs(b.reference, k.reference)
                if rc["verdict"] not in ("equal", "core_equal"):
                    continue
                diff = abs(b.amount - k.amount)
                gap = _days(b.date, k.date)
                if diff == 0:
                    cands.append((Decimal(100) - Decimal(min(gap, 10)) / 10, gap, b, k, "R1_EXACT_REFERENCE_AMOUNT",
                                  "exact", {"reference_verdict": rc["verdict"]}))
                elif diff <= c.amount_tolerance:
                    cands.append((Decimal(85) - Decimal(min(gap, 10)) / 10, gap, b, k,
                                  "R1B_REFERENCE_AMOUNT_TOLERANCE", "suggested",
                                  {"reference_verdict": rc["verdict"], "amount_tolerance": str(c.amount_tolerance)}))
        self._resolve(cands)

    def r2(self) -> None:
        c = self.cfg
        pairs: list[tuple[Txn, Txn]] = []
        for b in self._avail_bank():
            for k in self._same_amount_candidates(b):
                if _days(b.date, k.date) <= c.date_tolerance_days and not _refs_conflict(
                        compare_refs(b.reference, k.reference)):
                    pairs.append((b, k))
        per_bank: dict[str, int] = {}
        per_book: dict[str, int] = {}
        for b, k in pairs:
            per_bank[b.id] = per_bank.get(b.id, 0) + 1
            per_book[k.id] = per_book.get(k.id, 0) + 1
        cands = []
        for b, k in pairs:
            gap = _days(b.date, k.date)
            unique = per_bank[b.id] == 1 and per_book[k.id] == 1
            exact = unique and gap == 0
            score = (Decimal(95) if exact else Decimal(80)) - Decimal(gap) * 3 - (0 if unique else 10)
            cands.append((score, gap, b, k, "R2_EXACT_AMOUNT_DATE", "exact" if exact else "suggested",
                          {"date_tolerance_days": c.date_tolerance_days, "unique_candidate": unique,
                           "candidates_for_bank": per_bank[b.id], "candidates_for_book": per_book[k.id]}))
        self._resolve(cands)

    def r3(self) -> None:
        c = self.cfg
        cands = []
        for b in self._avail_bank():
            for k in self._same_amount_candidates(b):
                gap = _days(b.date, k.date)
                if gap > c.reference_date_window_days:
                    continue
                sim = description_similarity(b.description, k.description)
                if sim >= c.description_similarity_threshold:
                    cands.append((Decimal(60) + sim * 20 - Decimal(min(gap, 20)) / 2, gap, b, k,
                                  "R3_AMOUNT_DESCRIPTION", "suggested",
                                  {"description_similarity": str(sim),
                                   "threshold": str(c.description_similarity_threshold),
                                   "note": "Suggested only: a similar description is never enough to confirm"}))
        self._resolve(cands)

    def r4(self) -> None:
        c = self.cfg
        cands = []
        for b in self._avail_bank():
            for k in self._same_amount_candidates(b):
                gap = _days(b.date, k.date)
                if gap > c.reference_date_window_days:
                    continue
                rc = compare_refs(b.reference, k.reference)
                sim = Decimal(rc["similarity"])
                if rc["verdict"] in ("similar",) and sim >= c.reference_similarity_threshold:
                    cands.append((Decimal(65) + sim * 15 - Decimal(min(gap, 20)) / 2, gap, b, k,
                                  "R4_REFERENCE_SIMILARITY", "suggested",
                                  {"reference_similarity": str(sim), "threshold": str(c.reference_similarity_threshold)}))
        self._resolve(cands)

    def groups(self, one: Literal["bank", "book"]) -> None:
        """R6 (one bank -> many book) when one='bank'; R7 (many bank -> one book) when one='book'."""
        c = self.cfg
        singles = self._avail_bank() if one == "bank" else self._avail_book()
        for s in singles:
            if (s.id in self.free_bank) if one == "bank" else (s.id in self.free_book):
                pool = self._avail_book() if one == "bank" else self._avail_bank()
                cands = [t for t in pool
                         if (t.amount > 0) == (s.amount > 0) and abs(t.amount) < abs(s.amount)
                         and _days(t.date, s.date) <= c.group_date_window_days]
                cands.sort(key=lambda t: (_days(t.date, s.date), -abs(t.amount), t.id))
                cands = cands[: c.max_group_candidates]
                found, alternatives, explored = None, 0, 0
                for n in range(2, min(c.max_group_size, len(cands)) + 1):
                    for combo in combinations(cands, n):
                        explored += 1
                        if sum((t.amount for t in combo), ZERO) == s.amount:
                            if found is None:
                                found = combo
                            else:
                                alternatives += 1
                                if alternatives >= 5:
                                    break
                    if found is not None:
                        break
                if found is None:
                    continue
                members = sorted(found, key=lambda t: t.key)
                bank_ids = (s.id,) if one == "bank" else tuple(t.id for t in members)
                book_ids = tuple(t.id for t in members) if one == "bank" else (s.id,)
                gap = max(_days(t.date, s.date) for t in members)
                score = Decimal(75) - Decimal(len(members) - 2) * 5 - Decimal(gap) - (10 if alternatives else 0)
                rule = "R6_SPLIT" if one == "bank" else "R7_CONSOLIDATED"
                m = Match(rule=rule, status="group", bank_ids=bank_ids, book_ids=book_ids,
                          score=max(score, Decimal(10)).quantize(Decimal("0.01")), amount_difference=ZERO,
                          date_difference_days=gap,
                          reference_comparison={"single": s.reference, "members": [t.reference for t in members]},
                          description_comparison={"single": s.description, "members": [t.description for t in members]},
                          evidence={"rule": RULE_LABELS[rule], "group_size": len(members),
                                    "candidates_considered": len(cands), "combinations_explored": explored,
                                    "alternative_combinations": alternatives,
                                    "note": "Other combinations also add up; review carefully" if alternatives else
                                    "Unique combination within the date window"})
                self._take(m)


def run_matching(bank: list[Txn], book: list[Txn], cfg: MatchConfig | None = None, *,
                 locked: list[tuple[tuple[str, ...], tuple[str, ...], str]] = (),
                 excluded_pairs: frozenset[tuple[str, str]] = frozenset()) -> MatchResult:
    """Match bank against cashbook transactions.

    locked: matches decided by a reviewer in an earlier run, (bank_ids, book_ids, rule), kept as-is.
    excluded_pairs: (bank_id, book_id) pairs a reviewer rejected; never proposed again.
    """
    cfg = cfg or MatchConfig()
    ids = [t.id for t in bank] + [t.id for t in book]
    if len(ids) != len(set(ids)):
        raise ValueError("Transaction ids must be unique")
    for t in [*bank, *book]:
        if not isinstance(t.amount, Decimal):
            raise TypeError("Amounts must be Decimal")
    eng = _Engine(bank, book, cfg, excluded_pairs)
    by_id = {t.id: t for t in [*bank, *book]}
    for bank_ids, book_ids, rule in locked:
        if not set(bank_ids) <= eng.free_bank or not set(book_ids) <= eng.free_book:
            continue  # a locked match whose transactions are no longer in scope
        bs, ks = [by_id[i] for i in bank_ids], [by_id[i] for i in book_ids]
        eng._take(Match(rule=rule or "MANUAL", status="manual", bank_ids=tuple(bank_ids), book_ids=tuple(book_ids),
                        score=Decimal("100.00"),
                        amount_difference=sum((t.amount for t in bs), ZERO) - sum((t.amount for t in ks), ZERO),
                        date_difference_days=max((_days(b.date, k.date) for b in bs for k in ks), default=0),
                        reference_comparison={"bank": [t.reference for t in bs], "book": [t.reference for t in ks]},
                        description_comparison={"bank": [t.description for t in bs], "book": [t.description for t in ks]},
                        evidence={"rule": "Confirmed by a reviewer in an earlier run (carried forward)"}))
    eng.r1()
    eng.r2()
    eng.r3()
    eng.r4()
    eng.groups("bank")
    eng.groups("book")
    stats = {s: sum(1 for m in eng.matches if m.status == s) for s in ("exact", "suggested", "group", "manual")}
    stats.update({"bank_total": len(bank), "book_total": len(book),
                  "unmatched_bank": len(eng.free_bank), "unmatched_book": len(eng.free_book)})
    return MatchResult(matches=eng.matches,
                       unmatched_bank=[t.id for t in eng.bank if t.id in eng.free_bank],
                       unmatched_book=[t.id for t in eng.book if t.id in eng.free_book],
                       config=cfg.as_dict(), stats=stats)
