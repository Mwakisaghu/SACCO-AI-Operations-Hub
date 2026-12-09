"""Financial Data Provider: the only way the Financial Analyst reads data.

- Reads accepted accounting data that the Financial Reporting agent imported (chart of accounts, trial
  balances and budgets, G/L entries, fixed asset registers, loan portfolios) directly from its tables, and the
  analyst's own uploads. It does not import or call any Financial Reporting code (D-113).
- Every query is a fixed, parameterised statement filtered by organisation, run in a separate READ ONLY
  transaction: neither Claude nor this module can change data, and Claude never writes SQL.
- Loan data is aggregated (classification, arrears band, product, branch): loan and member numbers are never
  sent.
- Figures are passed as exact decimal strings, debit-positive, as stored.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import NotFound, ValidationFailed
from app.db.session import SessionLocal

PERIOD_RULES = {
    "latest": "Latest imported period",
    "previous_month": "Previous calendar month",
    "previous_quarter": "Previous calendar quarter",
    "previous_year": "Previous financial year",
    "year_to_date": "Latest year-to-date period",
    "dataset": "A specific dataset",
}
MAX_HISTORY = 12
MAX_UPLOAD_ROWS_IN_FACTS = 200
ZERO = Decimal(0)


class NoData(Exception):
    """No data matches the request (a scheduled run is then skipped, not failed)."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _d(v) -> Decimal:
    return v if isinstance(v, Decimal) else Decimal(str(v or 0))


def _s(v) -> str | None:
    """Exact decimal string; None stays None (missing is not zero)."""
    if v is None:
        return None
    q = _d(v).quantize(Decimal("0.01"))
    return format(q, "f")


def months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + end.month - start.month + 1


def _month_end(y: int, m: int) -> date:
    return (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))


def fy_start(d: date, fy_month: int) -> date:
    y = d.year if d.month >= fy_month else d.year - 1
    return date(y, fy_month, 1)


@dataclass
class Selection:
    current: dict | None = None
    comparative: dict | None = None
    history: list[dict] = field(default_factory=list)
    budget: dict | None = None
    annual_budget: dict | None = None
    portfolio: dict | None = None
    register: dict | None = None
    uploads: list[dict] = field(default_factory=list)
    gl_available: bool = False

    def data_used(self) -> dict:
        def ds(d):
            return {"id": str(d["id"]), "label": d["label"], "period_start": d["period_start"].isoformat(),
                    "period_end": d["period_end"].isoformat()} if d else None

        return {
            "current": ds(self.current), "comparative": ds(self.comparative),
            "history": [ds(h) for h in self.history], "budget": ds(self.budget),
            "annual_budget": ds(self.annual_budget),
            "loan_portfolio": {"id": str(self.portfolio["id"]), "label": self.portfolio["label"],
                               "as_at": self.portfolio["as_at"].isoformat()} if self.portfolio else None,
            "fixed_assets": {"id": str(self.register["id"]), "label": self.register["label"]}
            if self.register else None,
            "uploads": [{"id": str(u["id"]), "file_name": u["file_name"]} for u in self.uploads],
        }

    def fingerprint(self) -> str:
        """Identifies the data (accepted datasets never change, so ids and creation times suffice)."""
        def key(d):
            return [str(d["id"]), str(d.get("created_at"))] if d else None

        payload = {"current": key(self.current), "comparative": key(self.comparative),
                   "history": [key(h) for h in self.history], "budget": key(self.budget),
                   "annual_budget": key(self.annual_budget), "portfolio": key(self.portfolio),
                   "register": key(self.register), "uploads": sorted(u["sha256"] + str(u["id"]) for u in self.uploads)}
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()

    def available(self) -> set[str]:
        out = set()
        if self.current:
            out |= {"trial_balance", "chart_of_accounts"}
        if self.comparative:
            out.add("comparative_trial_balance")
        if self.history:
            out.add("history")
        if self.budget:
            out.add("budget")
        if self.annual_budget:
            out.add("annual_budget")
        if self.gl_available:
            out.add("gl_entries")
        if self.register:
            out.add("fixed_assets")
        if self.portfolio:
            out.add("loan_portfolio")
        if self.uploads:
            out.add("uploads")
        return out


_DATASET_COLS = ("id, kind, source, label, period_start, period_end, currency, has_opening, has_movements, "
                 "has_closing, account_count, entry_count, totals, created_at")


class FinancialDataProvider:
    def __init__(self, organisation_id: uuid.UUID, session_factory=SessionLocal):
        self.org = organisation_id
        self._factory = session_factory

    @contextmanager
    def _ro(self):
        with self._factory() as s:
            s.execute(text("SET TRANSACTION READ ONLY"))
            try:
                yield s
            finally:
                s.rollback()

    def _rows(self, s: Session, sql: str, **params) -> list[dict]:
        return [dict(r._mapping) for r in s.execute(text(sql), {"org": self.org, **params})]

    def _has_fr(self, s: Session) -> bool:
        return bool(s.execute(text("SELECT to_regclass('fr_datasets') IS NOT NULL")).scalar())

    # -- what exists --------------------------------------------------------------------------------------------
    def _datasets(self, s: Session, kind: str) -> list[dict]:
        if not self._has_fr(s):
            return []
        return self._rows(s, f"SELECT {_DATASET_COLS} FROM fr_datasets WHERE organisation_id = :org AND kind = :kind "
                             "ORDER BY period_end DESC, created_at DESC", kind=kind)

    def catalogue(self) -> dict:
        with self._ro() as s:
            actual, budget = self._datasets(s, "actual"), self._datasets(s, "budget")
            registers = portfolios = []
            accounts = 0
            if self._has_fr(s):
                registers = self._rows(s, "SELECT id, label, period_start, period_end, asset_count, created_at "
                                          "FROM fr_asset_registers WHERE organisation_id = :org ORDER BY period_end DESC")
                portfolios = self._rows(s, "SELECT id, label, as_at, loan_count, created_at FROM fr_loan_portfolios "
                                           "WHERE organisation_id = :org ORDER BY as_at DESC")
                accounts = s.execute(text("SELECT count(*) FROM fr_accounts WHERE organisation_id = :org"),
                                     {"org": self.org}).scalar()
            uploads = self._rows(s, "SELECT id, file_name, description, row_count, sha256, created_at "
                                    "FROM analyst_uploads WHERE organisation_id = :org AND deleted_at IS NULL "
                                    "ORDER BY created_at DESC")

        def ds(d):
            return {"id": str(d["id"]), "label": d["label"], "source": d["source"],
                    "period_start": d["period_start"].isoformat(), "period_end": d["period_end"].isoformat(),
                    "months": months_between(d["period_start"], d["period_end"]), "accounts": d["account_count"],
                    "has_opening": d["has_opening"], "has_closing": d["has_closing"],
                    "created_at": d["created_at"].isoformat()}

        return {
            "chart_of_accounts": accounts,
            "actuals": [ds(d) for d in actual], "budgets": [ds(d) for d in budget],
            "asset_registers": [{"id": str(r["id"]), "label": r["label"], "period_end": r["period_end"].isoformat(),
                                 "assets": r["asset_count"]} for r in registers],
            "loan_portfolios": [{"id": str(p["id"]), "label": p["label"], "as_at": p["as_at"].isoformat(),
                                 "loans": p["loan_count"]} for p in portfolios],
            "uploads": [{"id": str(u["id"]), "file_name": u["file_name"], "description": u["description"],
                         "rows": u["row_count"], "created_at": u["created_at"].isoformat()} for u in uploads],
        }

    # -- choosing the data for a run ----------------------------------------------------------------------------
    def resolve(self, *, period_rule: str = "latest", dataset_id: str | None = None, today: date | None = None,
                fy_month: int = 1, upload_ids: list[str] | None = None, include_all_uploads: bool = False) -> Selection:
        if period_rule not in PERIOD_RULES:
            raise ValidationFailed("Unknown period rule")
        today = today or today_in(None)
        sel = Selection()
        with self._ro() as s:
            actual = self._datasets(s, "actual")
            budgets = self._datasets(s, "budget")
            sel.current = self._pick(actual, period_rule, dataset_id, today, fy_month)
            if sel.current:
                cur = sel.current
                length = months_between(cur["period_start"], cur["period_end"])
                prev_end = cur["period_start"] - timedelta(days=1)
                earlier = [d for d in actual if d["period_end"] < cur["period_end"] and d["id"] != cur["id"]]
                same_len = [d for d in earlier if months_between(d["period_start"], d["period_end"]) == length]
                sel.comparative = next((d for d in same_len if d["period_end"] == prev_end), None) or next(
                    (d for d in same_len if d["period_start"] == _shift_year(cur["period_start"])), None)
                hist = same_len or earlier
                seen_ends = set()
                for d in hist:  # one dataset per period end (the latest import)
                    if d["period_end"] not in seen_ends:
                        seen_ends.add(d["period_end"])
                        sel.history.append(d)
                sel.history = sel.history[:MAX_HISTORY]
                sel.budget = next((b for b in budgets if b["period_start"] == cur["period_start"]
                                   and b["period_end"] == cur["period_end"]), None)
                fs = fy_start(cur["period_end"], fy_month)
                fe = _month_end(fs.year + (1 if fy_month > 1 else 0), (fy_month - 2) % 12 + 1)
                sel.annual_budget = next((b for b in budgets if b["period_start"] == fs and b["period_end"] == fe),
                                         None)
                if sel.annual_budget and sel.budget and sel.annual_budget["id"] == sel.budget["id"]:
                    sel.annual_budget = None
                sel.gl_available = bool(s.execute(text(
                    "SELECT EXISTS (SELECT 1 FROM fr_gl_entries WHERE organisation_id = :org AND dataset_id = :ds)"),
                    {"org": self.org, "ds": cur["id"]}).scalar())
                end = cur["period_end"]
                sel.portfolio = (self._first(s, "SELECT id, label, as_at, loan_count, totals, created_at "
                                                "FROM fr_loan_portfolios WHERE organisation_id = :org AND as_at <= :end "
                                                "ORDER BY as_at DESC, created_at DESC LIMIT 1", end=end))
                sel.register = (self._first(s, "SELECT id, label, period_start, period_end, asset_count, totals, "
                                               "created_at FROM fr_asset_registers WHERE organisation_id = :org AND "
                                               "period_end <= :end ORDER BY period_end DESC, created_at DESC LIMIT 1",
                                            end=end))
            elif self._has_fr(s) and period_rule == "latest":
                sel.portfolio = self._first(s, "SELECT id, label, as_at, loan_count, totals, created_at FROM "
                                               "fr_loan_portfolios WHERE organisation_id = :org ORDER BY as_at DESC "
                                               "LIMIT 1")
            ids = [uuid.UUID(str(u)) for u in (upload_ids or [])]
            if ids or include_all_uploads:
                q = ("SELECT id, file_name, description, headers, rows, row_count, truncated, sha256, sheet_name "
                     "FROM analyst_uploads WHERE organisation_id = :org AND deleted_at IS NULL")
                rows = self._rows(s, q + (" AND id = ANY(:ids)" if ids else "") + " ORDER BY created_at",
                                  **({"ids": ids} if ids else {}))
                if ids and len(rows) != len(set(ids)):
                    raise NotFound("One of the selected uploads was not found")
                sel.uploads = rows
        if sel.current is None and not sel.uploads and sel.portfolio is None:
            raise NoData(self._no_data_message(period_rule, actual))
        return sel

    def _first(self, s, sql, **params):
        rows = self._rows(s, sql, **params)
        return rows[0] if rows else None

    def _no_data_message(self, rule: str, actual: list[dict]) -> str:
        if not actual:
            return ("No accounting data is available. Import a trial balance in Financial Reporting, or upload a file "
                    "to the Financial Analyst.")
        return f"No imported period matches the rule '{PERIOD_RULES[rule]}'. The latest period is {actual[0]['label']}."

    def _pick(self, actual: list[dict], rule: str, dataset_id: str | None, today: date, fy_month: int):
        if rule == "dataset" or dataset_id:
            if not dataset_id:
                raise ValidationFailed("Choose a dataset")
            d = next((d for d in actual if str(d["id"]) == str(dataset_id)), None)
            if d is None:
                raise NotFound("Dataset not found (only actual figures can be analysed)")
            return d
        if not actual:
            return None
        if rule == "latest":
            return actual[0]
        if rule == "previous_month":
            end = today.replace(day=1) - timedelta(days=1)
            start = end.replace(day=1)
        elif rule == "previous_quarter":
            q_start = date(today.year, (today.month - 1) // 3 * 3 + 1, 1)
            end = q_start - timedelta(days=1)
            start = date(end.year, (end.month - 1) // 3 * 3 + 1, 1)
        elif rule == "previous_year":
            end = fy_start(today, fy_month) - timedelta(days=1)
            start = fy_start(end, fy_month)
        else:  # year_to_date
            return next((d for d in actual if d["period_start"] == fy_start(d["period_end"], fy_month)), None)
        exact = [d for d in actual if d["period_end"] == end and d["period_start"] == start]
        return exact[0] if exact else next((d for d in actual if d["period_end"] == end), None)

    # -- the facts sent with a request -------------------------------------------------------------------------
    def facts(self, sel: Selection, *, organisation: dict, required: set[str]) -> dict:
        with self._ro() as s:
            facts: dict = {"organisation": organisation}
            data_checks: list[str] = []
            if sel.current:
                cur = sel.current
                facts["period"] = {"label": cur["label"], "start": cur["period_start"].isoformat(),
                                   "end": cur["period_end"].isoformat(),
                                   "months": months_between(cur["period_start"], cur["period_end"])}
                tb = self._trial_balance(s, cur)
                facts["trial_balance"] = tb
                data_checks += tb.pop("_checks")
                accounts = {r[0] for r in tb["rows"]}
                if sel.comparative:
                    ctb = self._trial_balance(s, sel.comparative)
                    data_checks += ctb.pop("_checks")
                    facts["comparative_trial_balance"] = ctb
                    accounts |= {r[0] for r in ctb["rows"]}
                    data_checks += self._continuity(tb, ctb, sel.comparative, cur)
                for key, b in (("budget", sel.budget), ("annual_budget", sel.annual_budget)):
                    if b:
                        bt = self._trial_balance(s, b, budget=True)
                        bt.pop("_checks")
                        facts[key] = bt
                        accounts |= {r[0] for r in bt["rows"]}
                facts["chart_of_accounts"] = self._accounts(s, accounts)
                if sel.history:
                    facts["history"] = self._history(s, sel.history)
            if sel.portfolio:
                facts["loan_portfolio"] = self._loans(s, sel.portfolio)
            if sel.register:
                facts["fixed_assets"] = self._assets(s, sel.register)
            if sel.uploads:
                facts["uploads"] = [{"upload_id": str(u["id"]), "file_name": u["file_name"],
                                     "description": u["description"], "sheet": u["sheet_name"],
                                     "headers": u["headers"], "row_count": u["row_count"],
                                     "rows": (u["rows"] or [])[:MAX_UPLOAD_ROWS_IN_FACTS],
                                     "rows_included": min(u["row_count"], MAX_UPLOAD_ROWS_IN_FACTS),
                                     "note": "Use get_upload_rows for further rows." if u["row_count"]
                                     > MAX_UPLOAD_ROWS_IN_FACTS else None} for u in sel.uploads]
        available = sel.available()
        facts["data_available"] = sorted(available)
        facts["data_missing"] = sorted(required - available)
        facts["data_checks"] = data_checks
        facts["gl_entries"] = ("Available for the current period through the get_gl_entries tool."
                               if sel.gl_available else "Not available (the period was imported as a trial balance).")
        return facts

    def _balances(self, s, dataset_id) -> list[dict]:
        return self._rows(s, "SELECT account_no, max(account_name) AS name, sum(opening) AS opening, "
                             "bool_or(opening IS NULL) AS opening_missing, sum(debit) AS debit, sum(credit) AS credit, "
                             "sum(closing) AS closing, bool_or(closing IS NULL) AS closing_missing "
                             "FROM fr_balances WHERE organisation_id = :org AND dataset_id = :ds "
                             "GROUP BY account_no ORDER BY account_no", ds=dataset_id)

    def _trial_balance(self, s, d: dict, budget: bool = False) -> dict:
        rows, checks = [], []
        tot = {"opening": ZERO, "debit": ZERO, "credit": ZERO, "closing": ZERO}
        for b in self._balances(s, d["id"]):
            opening = None if b["opening_missing"] else b["opening"]
            closing = None if b["closing_missing"] else b["closing"]
            rows.append([b["account_no"], _s(opening), _s(b["debit"]), _s(b["credit"]), _s(closing)])
            for k, v in (("opening", opening), ("debit", b["debit"]), ("credit", b["credit"]), ("closing", closing)):
                tot[k] += _d(v) if v is not None else ZERO
        out = {"dataset_id": str(d["id"]), "label": d["label"], "kind": "budget" if budget else "actual",
               "source": d["source"], "period_start": d["period_start"].isoformat(),
               "period_end": d["period_end"].isoformat(), "months": months_between(d["period_start"], d["period_end"]),
               "has_opening": d["has_opening"], "has_movements": d["has_movements"], "has_closing": d["has_closing"],
               "columns": ["account_no", "opening", "debit", "credit", "closing"], "rows": rows,
               "totals": {k: _s(v) for k, v in tot.items()}}
        if not budget and d["has_closing"] and tot["closing"] != ZERO:
            checks.append(f"{d['label']}: closing balances do not sum to zero (difference {_s(tot['closing'])}).")
        if not budget and tot["debit"] != tot["credit"] and d["has_movements"]:
            checks.append(f"{d['label']}: total debits {_s(tot['debit'])} differ from total credits "
                          f"{_s(tot['credit'])}.")
        out["balanced"] = not checks
        out["_checks"] = checks
        return out

    def _continuity(self, tb: dict, ctb: dict, prev: dict, cur: dict) -> list[str]:
        if prev["period_end"] != cur["period_start"] - timedelta(days=1) or not tb["has_opening"]:
            return []
        prev_close = {r[0]: _d(r[4]) for r in ctb["rows"] if r[4] is not None}
        diffs = [r[0] for r in tb["rows"] if r[1] is not None and abs(_d(r[1]) - prev_close.get(r[0], ZERO))
                 > Decimal("0.01")]
        if not diffs:
            return []
        return [(f"Opening balances of {len(diffs)} account(s) in {cur['label']} differ from the closing balances of "
                 f"{prev['label']} (for example {', '.join(diffs[:5])}).")]

    def _accounts(self, s, account_nos: set[str]) -> list[dict]:
        if not account_nos:
            return []
        rows = self._rows(s, "SELECT account_no, name, account_type, nature, income_balance, category, subcategory "
                             "FROM fr_accounts WHERE organisation_id = :org AND account_no = ANY(:nos) "
                             "ORDER BY account_no", nos=sorted(account_nos))
        known = {r["account_no"] for r in rows}
        out = [{"account_no": r["account_no"], "name": r["name"], "nature": r["nature"],
                "statement": r["income_balance"], "category": r["category"], "subcategory": r["subcategory"]}
               for r in rows]
        out += [{"account_no": n, "name": None, "nature": None, "statement": None, "category": None,
                 "subcategory": None, "note": "not in the chart of accounts"} for n in sorted(account_nos - known)]
        return out

    def _history(self, s, history: list[dict]) -> dict:
        """Per period: closing by nature (balance sheet) and movement by nature (income statement)."""
        ids = [h["id"] for h in history]
        rows = self._rows(s, "SELECT b.dataset_id, coalesce(a.nature, 'unknown') AS nature, sum(b.closing) AS closing, "
                             "sum(b.debit - b.credit) AS movement FROM fr_balances b LEFT JOIN fr_accounts a "
                             "ON a.organisation_id = b.organisation_id AND a.account_no = b.account_no "
                             "WHERE b.organisation_id = :org AND b.dataset_id = ANY(:ids) "
                             "GROUP BY b.dataset_id, coalesce(a.nature, 'unknown')", ids=ids)
        by: dict = {}
        for r in rows:
            by.setdefault(r["dataset_id"], {})[r["nature"]] = r
        periods = []
        for h in sorted(history, key=lambda d: d["period_end"]):
            n = by.get(h["id"], {})

            def closing(k, n=n):
                return _s(n[k]["closing"]) if k in n and n[k]["closing"] is not None else None

            def movement(k, n=n):
                return _s(n[k]["movement"]) if k in n else None

            inc, exp = movement("income"), movement("expense")
            periods.append({"dataset_id": str(h["id"]), "label": h["label"], "period_start": h["period_start"].isoformat(),
                            "period_end": h["period_end"].isoformat(),
                            "closing": {k: closing(k) for k in ("asset", "liability", "equity")},
                            "movement": {"income": inc, "expense": exp,
                                         "net_surplus": _s(-(_d(inc) + _d(exp))) if inc is not None
                                         and exp is not None else None}})
        return {"note": "Debit-positive sums by account nature. net_surplus = -(income + expense movements), "
                        "positive for a surplus. Use get_account_history for account detail.", "periods": periods}

    def _loans(self, s, p: dict) -> dict:
        def group(expr: str, limit: int = 20) -> list[dict]:
            rows = self._rows(s, f"SELECT {expr} AS k, count(*) AS n, sum(balance) AS balance, "
                                 "sum(coalesce(arrears_amount, 0)) AS arrears, sum(provision) AS provision, "
                                 "bool_or(provision IS NULL) AS provision_missing FROM fr_loans "
                                 "WHERE organisation_id = :org AND portfolio_id = :p GROUP BY 1 ORDER BY 3 DESC "
                                 f"LIMIT {int(limit)}", p=p["id"])
            return [{"group": r["k"] or "(not given)", "loans": r["n"], "balance": _s(r["balance"]),
                     "arrears": _s(r["arrears"]),
                     "provision": None if r["provision_missing"] else _s(r["provision"])} for r in rows]

        band = ("CASE WHEN days_in_arrears IS NULL THEN 'unknown' WHEN days_in_arrears = 0 THEN '0' "
                "WHEN days_in_arrears <= 30 THEN '1-30' WHEN days_in_arrears <= 90 THEN '31-90' "
                "WHEN days_in_arrears <= 180 THEN '91-180' WHEN days_in_arrears <= 360 THEN '181-360' "
                "ELSE 'over 360' END")
        tot = self._rows(s, "SELECT count(*) AS n, sum(balance) AS gross, "
                            "sum(CASE WHEN days_in_arrears > 30 THEN balance ELSE 0 END) AS par30, "
                            "sum(CASE WHEN days_in_arrears > 90 THEN balance ELSE 0 END) AS par90, "
                            "bool_or(days_in_arrears IS NULL) AS dpd_missing FROM fr_loans "
                            "WHERE organisation_id = :org AND portfolio_id = :p", p=p["id"])[0]
        return {"portfolio_id": str(p["id"]), "label": p["label"], "as_at": p["as_at"].isoformat(),
                "loans": tot["n"], "gross_loans": _s(tot["gross"]),
                "balance_over_30_days": _s(tot["par30"]), "balance_over_90_days": _s(tot["par90"]),
                "days_in_arrears_missing_for_some": bool(tot["dpd_missing"]),
                "by_classification": group("coalesce(classification, 'unclassified')"),
                "by_arrears_band": group(band), "by_product": group("product", 15), "by_branch": group("branch", 15),
                "note": "Aggregated; individual loans and members are not shared."}

    def _assets(self, s, r: dict) -> dict:
        rows = self._rows(s, "SELECT coalesce(asset_class, '(no class)') AS k, count(*) AS n, sum(cost_opening) AS co, "
                             "sum(additions) AS ad, sum(disposals) AS di, sum(cost_closing) AS cc, "
                             "sum(depreciation_opening) AS do_, sum(depreciation_charge) AS dc, "
                             "sum(depreciation_disposals) AS dd, sum(depreciation_closing) AS dcl, "
                             "sum(disposal_proceeds) AS dp FROM fr_fixed_assets WHERE organisation_id = :org "
                             "AND register_id = :r GROUP BY 1 ORDER BY 1", r=r["id"])
        return {"register_id": str(r["id"]), "label": r["label"], "period_start": r["period_start"].isoformat(),
                "period_end": r["period_end"].isoformat(),
                "columns": ["class", "assets", "cost_opening", "additions", "disposals", "cost_closing",
                            "depreciation_opening", "depreciation_charge", "depreciation_disposals",
                            "depreciation_closing", "net_book_value", "disposal_proceeds"],
                "rows": [[x["k"], x["n"], _s(x["co"]), _s(x["ad"]), _s(x["di"]), _s(x["cc"]), _s(x["do_"]),
                          _s(x["dc"]), _s(x["dd"]), _s(x["dcl"]), _s(_d(x["cc"]) - _d(x["dcl"])), _s(x["dp"])]
                         for x in rows]}

    # -- tools (Claude may call these during an analysis) -------------------------------------------------------
    def _dataset(self, s, dataset_id) -> dict:
        try:
            ds_id = uuid.UUID(str(dataset_id))
        except ValueError as exc:
            raise NotFound("Unknown dataset_id") from exc
        rows = self._rows(s, f"SELECT {_DATASET_COLS} FROM fr_datasets WHERE organisation_id = :org AND id = :id",
                          id=ds_id)
        if not rows:
            raise NotFound("Unknown dataset_id")
        return rows[0]

    def tool_list_data(self) -> dict:
        return self.catalogue()

    def tool_dataset_balances(self, dataset_id: str, account_prefix: str | None = None) -> dict:
        with self._ro() as s:
            d = self._dataset(s, dataset_id)
            tb = self._trial_balance(s, d, budget=d["kind"] == "budget")
            tb.pop("_checks")
            if account_prefix:
                tb["rows"] = [r for r in tb["rows"] if r[0].startswith(account_prefix)]
            tb["chart_of_accounts"] = self._accounts(s, {r[0] for r in tb["rows"]})
            return tb

    def tool_account_history(self, account_nos: list[str], periods: int = 12) -> dict:
        nos = [str(n)[:40] for n in account_nos][:30]
        if not nos:
            raise ValidationFailed("Give at least one account number")
        periods = max(1, min(int(periods or 12), 24))
        with self._ro() as s:
            ds = self._rows(s, "SELECT id, label, period_start, period_end FROM fr_datasets WHERE organisation_id = :org "
                               "AND kind = 'actual' ORDER BY period_end DESC, created_at DESC LIMIT :n", n=periods * 3)
            seen, chosen = set(), []
            for d in ds:
                if (d["period_start"], d["period_end"]) not in seen:
                    seen.add((d["period_start"], d["period_end"]))
                    chosen.append(d)
            chosen = sorted(chosen[:periods * 2], key=lambda d: (d["period_end"], d["period_start"]))
            rows = self._rows(s, "SELECT dataset_id, account_no, sum(closing) AS closing, bool_or(closing IS NULL) AS cm, "
                                 "sum(debit - credit) AS movement FROM fr_balances WHERE organisation_id = :org AND "
                                 "dataset_id = ANY(:ids) AND account_no = ANY(:nos) GROUP BY dataset_id, account_no",
                              ids=[d["id"] for d in chosen], nos=nos)
        idx = {(r["dataset_id"], r["account_no"]): r for r in rows}
        return {"columns": ["period", "period_start", "period_end", "account_no", "closing", "movement"],
                "rows": [[d["label"], d["period_start"].isoformat(), d["period_end"].isoformat(), n,
                          None if (r := idx.get((d["id"], n))) is None or r["cm"] else _s(r["closing"]),
                          _s(r["movement"]) if r else None] for d in chosen for n in nos],
                "note": "Debit-positive. Periods of different lengths may be listed; compare like with like."}

    def tool_gl_entries(self, dataset_id: str, account_no: str | None = None, account_prefix: str | None = None,
                        search: str | None = None, limit: int = 200) -> dict:
        limit = max(1, min(int(limit or 200), 500))
        with self._ro() as s:
            d = self._dataset(s, dataset_id)
            sql = ("SELECT posting_date, document_no, account_no, description, debit, credit FROM fr_gl_entries "
                   "WHERE organisation_id = :org AND dataset_id = :ds AND in_period")
            params: dict = {"ds": d["id"], "lim": limit}
            if account_no:
                sql += " AND account_no = :acc"
                params["acc"] = str(account_no)[:40]
            if account_prefix:
                sql += " AND account_no LIKE :pre"
                params["pre"] = str(account_prefix)[:40].replace("%", "").replace("_", r"\_") + "%"
            if search:
                sql += " AND description ILIKE :q"
                params["q"] = "%" + str(search)[:60].replace("%", "").replace("_", r"\_") + "%"
            total = s.execute(text(sql.replace("SELECT posting_date, document_no, account_no, description, debit, "
                                               "credit", "SELECT count(*), sum(debit), sum(credit)")),
                              {"org": self.org, **params}).first()
            rows = self._rows(s, sql + " ORDER BY posting_date, entry_no LIMIT :lim", **params)
        return {"dataset": d["label"], "matching_entries": total[0], "total_debit": _s(total[1] or 0),
                "total_credit": _s(total[2] or 0), "returned": len(rows),
                "columns": ["date", "document_no", "account_no", "description", "debit", "credit"],
                "rows": [[r["posting_date"].isoformat(), r["document_no"], r["account_no"], (r["description"] or "")[:120],
                          _s(r["debit"]), _s(r["credit"])] for r in rows]}

    def tool_loan_portfolio(self, portfolio_id: str | None = None) -> dict:
        with self._ro() as s:
            if not self._has_fr(s):
                raise NotFound("No loan portfolio has been imported")
            if portfolio_id:
                try:
                    pid = uuid.UUID(str(portfolio_id))
                except ValueError as exc:
                    raise NotFound("Unknown portfolio_id") from exc
                p = self._first(s, "SELECT id, label, as_at, loan_count, totals, created_at FROM fr_loan_portfolios "
                                   "WHERE organisation_id = :org AND id = :id", id=pid)
            else:
                p = self._first(s, "SELECT id, label, as_at, loan_count, totals, created_at FROM fr_loan_portfolios "
                                   "WHERE organisation_id = :org ORDER BY as_at DESC LIMIT 1")
            if p is None:
                raise NotFound("No loan portfolio found")
            return self._loans(s, p)

    def tool_upload_rows(self, upload_id: str, offset: int = 0, limit: int = 200) -> dict:
        offset, limit = max(0, int(offset or 0)), max(1, min(int(limit or 200), 500))
        try:
            uid = uuid.UUID(str(upload_id))
        except ValueError as exc:
            raise NotFound("Unknown upload_id") from exc
        with self._ro() as s:
            u = self._first(s, "SELECT file_name, headers, rows, row_count, truncated FROM analyst_uploads "
                               "WHERE organisation_id = :org AND id = :id AND deleted_at IS NULL", id=uid)
        if u is None:
            raise NotFound("Unknown upload_id")
        return {"file_name": u["file_name"], "headers": u["headers"], "row_count": u["row_count"], "offset": offset,
                "rows": (u["rows"] or [])[offset:offset + limit],
                "truncated_at_upload": u["truncated"]}


def _shift_year(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:  # 29 February
        return d.replace(year=d.year - 1, day=28)


def today_in(tz_name: str | None, now: datetime | None = None) -> date:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        tz = ZoneInfo(tz_name or "UTC")
    except ZoneInfoNotFoundError:
        tz = ZoneInfo("UTC")
    return (now or datetime.now(tz)).astimezone(tz).date()
