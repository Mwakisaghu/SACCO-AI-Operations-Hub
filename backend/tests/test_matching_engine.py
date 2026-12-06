"""Matching engine and classification: pure unit tests (no database, no API, no AI)."""

import random
from datetime import date
from decimal import Decimal

import pytest

from app.agents.bank_reconciliation.domain.classification import (
    ClassifyConfig,
    classify,
)
from app.agents.bank_reconciliation.domain.matching import (
    MatchConfig,
    Txn,
    run_matching,
)
from app.agents.bank_reconciliation.domain.text import (
    compare_refs,
    description_similarity,
    ref_core,
)

D = Decimal
PE = date(2026, 10, 31)


def B(i, d, amt, ref=None, desc=None, prior=False):
    return Txn(f"b{i}", "bank", date(2026, 10, d) if isinstance(d, int) else d, D(amt), ref, desc, prior)


def K(i, d, amt, ref=None, desc=None, prior=False):
    return Txn(f"k{i}", "book", date(2026, 10, d) if isinstance(d, int) else d, D(amt), ref, desc, prior)


def only(result, status=None):
    ms = [m for m in result.matches if status is None or m.status == status]
    assert len(ms) == 1, result.matches
    return ms[0]


def classes(drafts):
    return {d.txn_id: d.classification for d in drafts}


def run_and_classify(bank, book, cfg=None, ccfg=None):
    r = run_matching(bank, book, cfg or MatchConfig())
    ub = [t for t in bank if t.id in r.unmatched_bank]
    uk = [t for t in book if t.id in r.unmatched_book]
    return r, classify(ub, uk, bank, book, ccfg or ClassifyConfig(period_end=PE))


# --- text helpers -------------------------------------------------------------------------------
def test_reference_normalisation():
    assert ref_core("CHQ-004512") == "4512" and ref_core("004512") == "4512"
    assert compare_refs("CHQ004512", "004512")["verdict"] == "core_equal"
    assert compare_refs("dep 2610001", "DEP2610001")["verdict"] == "equal"
    assert compare_refs("ABC123X", "ABD123X")["verdict"] == "similar"
    assert compare_refs("MPS7AB12C", "EFT99")["verdict"] == "different"
    assert compare_refs(None, "X1")["verdict"] == "missing"


def test_description_similarity_ignores_noise_words():
    assert description_similarity("Cash deposit Westlands branch", "CASH DEPOSIT - WESTLANDS") >= D("0.80")
    assert description_similarity("Salaries October", "Insurance premium") < D("0.50")


# --- matching scenarios ------------------------------------------------------------------------------
def test_exact_match_on_reference_and_amount():
    # Bank credit 50,000 (deposit) = cashbook debit 50,000: both are +50,000 in the signed convention.
    r = run_matching([B(1, 2, "50000.00", "DEP001", "Cash deposit")], [K(1, 1, "50000.00", "DEP001", "Cash banked")])
    m = only(r, "exact")
    assert m.rule == "R1_EXACT_REFERENCE_AMOUNT" and m.amount_difference == 0 and m.date_difference_days == 1
    assert m.reference_comparison["verdict"] == "equal" and r.unmatched_bank == [] and r.unmatched_book == []


def test_cheque_number_matches_cashbook_reference_by_core():
    r = run_matching([B(1, 6, "-45600.00", "004512")], [K(1, 4, "-45600.00", "CHQ004512")])
    assert only(r, "exact").reference_comparison["verdict"] == "core_equal"


def test_debit_columns_are_not_compared_directly():
    # A bank DEBIT (money out, -) must not match a cashbook DEBIT (money in, +) of the same size.
    r = run_matching([B(1, 2, "-500.00", "X1")], [K(1, 2, "500.00", "X1")])
    assert r.matches == []


def test_exact_amount_same_date_unique_is_exact():
    m = only(run_matching([B(1, 5, "-1250.00")], [K(1, 5, "-1250.00")]), "exact")
    assert m.rule == "R2_EXACT_AMOUNT_DATE" and m.evidence["unique_candidate"] is True


def test_exact_amount_within_tolerance_is_only_suggested():
    m = only(run_matching([B(1, 7, "-1250.00")], [K(1, 5, "-1250.00")], MatchConfig(date_tolerance_days=3)))
    assert m.status == "suggested" and m.date_difference_days == 2


def test_same_amount_different_references_not_auto_matched():
    r = run_matching([B(1, 5, "-10000.00", "EFT55102", "RTGS to NCBA")],
                     [K(1, 5, "-10000.00", "PV-1188", "Office supplies Ltd cheque")])
    assert not [m for m in r.matches if m.status == "exact"]
    assert r.matches == []  # conflicting references and dissimilar descriptions: no proposal at all


def test_ambiguous_same_amount_candidates_are_suggested_not_exact():
    r = run_matching([B(1, 5, "-500.00"), B(2, 5, "-500.00")], [K(1, 5, "-500.00"), K(2, 5, "-500.00")])
    assert len(r.matches) == 2 and all(m.status == "suggested" for m in r.matches)
    assert all(m.evidence["unique_candidate"] is False for m in r.matches)


def test_description_similarity_alone_never_confirms():
    r = run_matching([B(1, 2, "86400.00", None, "Paybill collections member deposits")],
                     [K(1, 20, "86400.00", None, "Paybill collections - member deposits")])
    m = only(r)
    assert m.rule == "R3_AMOUNT_DESCRIPTION" and m.status == "suggested"


def test_similar_reference_and_amount_is_suggested():
    m = only(run_matching([B(1, 3, "-700.00", "INV2026103")], [K(1, 12, "-700.00", "INV2026108")]))
    assert m.rule == "R4_REFERENCE_SIMILARITY" and m.status == "suggested"


def test_amount_tolerance_with_same_reference():
    r = run_matching([B(1, 3, "-1000.50", "PV77")], [K(1, 3, "-1000.00", "PV77")],
                     MatchConfig(amount_tolerance=D("1.00")))
    m = only(r)
    assert m.rule == "R1B_REFERENCE_AMOUNT_TOLERANCE" and m.status == "suggested" and m.amount_difference == D("-0.50")


def test_split_transaction_one_bank_many_book():
    # One bank deposit of 30,000 banked three cashbook receipts.
    r = run_matching([B(1, 10, "30000.00", None, "Cash deposit")],
                     [K(1, 9, "12000.00"), K(2, 9, "8000.00"), K(3, 10, "10000.00"), K(4, 2, "999.00")])
    m = only(r, "group")
    assert m.rule == "R6_SPLIT" and set(m.book_ids) == {"k1", "k2", "k3"} and m.amount_difference == 0
    assert r.unmatched_book == ["k4"]


def test_consolidated_transaction_many_bank_one_book():
    # One cashbook entry of 5,000 cleared as two bank lines.
    r = run_matching([B(1, 11, "-3000.00"), B(2, 12, "-2000.00")], [K(1, 10, "-5000.00", None, "Salary advance batch")])
    m = only(r, "group")
    assert m.rule == "R7_CONSOLIDATED" and set(m.bank_ids) == {"b1", "b2"}


def test_one_allocation_guarantee():
    bank = [B(1, 5, "-100.00", "A1"), B(2, 5, "-100.00", "A1")]
    book = [K(1, 5, "-100.00", "A1")]
    r = run_matching(bank, book)
    used = [i for m in r.matches for i in (*m.bank_ids, *m.book_ids)]
    assert len(used) == len(set(used)) and len(r.matches) == 1 and len(r.unmatched_bank) == 1


def test_deterministic_regardless_of_input_order():
    bank = [B(i, (i % 28) + 1, f"-{100 + i % 7}.00", f"R{i % 13}", f"desc {i % 5}") for i in range(60)]
    book = [K(i, (i % 28) + 1, f"-{100 + i % 7}.00", f"R{i % 11}", f"desc {i % 5}") for i in range(60)]
    ref = run_matching(bank, book)
    sig = sorted((m.rule, m.bank_ids, m.book_ids, m.status, m.score) for m in ref.matches)
    for seed in range(5):
        random.Random(seed).shuffle(bank)
        random.Random(seed + 1).shuffle(book)
        again = run_matching(bank, book)
        assert sorted((m.rule, m.bank_ids, m.book_ids, m.status, m.score) for m in again.matches) == sig


def test_locked_and_rejected_pairs_are_respected():
    bank, book = [B(1, 5, "-100.00")], [K(1, 5, "-100.00"), K(2, 5, "-100.00")]
    r = run_matching(bank, book, excluded_pairs=frozenset({("b1", "k1")}))
    assert only(r).book_ids == ("k2",)
    r = run_matching(bank, book, locked=[(("b1",), ("k1",), "MANUAL")])
    assert only(r, "manual").book_ids == ("k1",)


def test_rejects_float_amounts():
    with pytest.raises(TypeError):
        run_matching([Txn("b1", "bank", date(2026, 10, 1), 1.5)], [])


# --- classification scenarios --------------------------------------------------------------------------
def test_deposit_in_transit_and_old_receipt_not_assumed_timing():
    _, ex = run_and_classify([], [K(1, 30, "49750.00", "DEP3", "Cash banked Nyeri"), K(2, 3, "1000.00", None, "Receipt")])
    c = classes(ex)
    assert c["k1"] == "deposit_in_transit"
    assert c["k2"] == "unidentified"  # 28 days old: not treated as a timing difference


def test_unpresented_payment_and_long_outstanding_flag():
    old = K(2, date(2026, 6, 1), "-27500.00", "CHQ004400", "Cheque security services")
    _, ex = run_and_classify([], [K(1, 29, "-27500.00", "CHQ004530", "Cheque 004530"), old])
    d = {e.txn_id: e for e in ex}
    assert d["k1"].classification == "unpresented_payment" and not d["k1"].long_outstanding
    assert d["k2"].classification == "unpresented_payment" and d["k2"].long_outstanding


def test_bank_charges_direct_debits_direct_credits_unidentified():
    bank = [B(1, 15, "-1250.00", "LF1510", "Ledger fees"), B(2, 22, "-18750.00", "STO3301", "Standing order insurance"),
            B(3, 31, "2140.00", "INT3110", "Interest on current account"), B(4, 12, "-333.00", None, "XQZ 99")]
    _, ex = run_and_classify(bank, [])
    assert classes(ex) == {"b1": "bank_charge", "b2": "direct_debit", "b3": "direct_credit", "b4": "unidentified"}


def test_duplicate_bank_and_cashbook_transactions():
    bank = [B(1, 15, "-500.00", "CHG1", "Service charge"), B(2, 15, "-500.00", "CHG1", "Service charge")]
    book = [K(1, 15, "-500.00", "CHG1", "Service charge"),
            K(2, 9, "-800.00", "PV9", "Fuel"), K(3, 9, "-800.00", "PV9", "Fuel"), ]
    bank.append(B(3, 9, "-800.00", "PV9", "Fuel"))
    _, ex = run_and_classify(bank, book)
    c = classes(ex)
    assert c["b2"] == "duplicate_bank" or c["b1"] == "duplicate_bank"
    assert c.get("k2") == "duplicate_book" or c.get("k3") == "duplicate_book"


def test_amount_mismatch_on_same_reference():
    r, ex = run_and_classify([B(1, 10, "-412000.00", "EFT77120", "Salaries")],
                             [K(1, 10, "-421000.00", "EFT77120", "October salaries")])
    assert r.matches == []
    d = {e.txn_id: e for e in ex}
    assert d["b1"].classification == d["k1"].classification == "amount_discrepancy"
    assert d["b1"].related_ids == ["k1"] and "9,000.00" in d["b1"].reason


def test_date_mismatch_beyond_window():
    r, ex = run_and_classify([B(1, 30, "-6000.00", "PV500", "Audit fees")],
                             [K(1, date(2026, 8, 20), "-6000.00", "PV500", "Audit fees")])
    assert r.matches == []
    assert classes(ex) == {"b1": "date_discrepancy", "k1": "date_discrepancy"}


def test_prior_period_outstanding_items():
    carried = K(9, date(2026, 9, 28), "-15000.00", "CHQ004401", "Cheque 004401", prior=True)
    cleared = K(8, date(2026, 9, 29), "-7000.00", "CHQ004402", "Cheque 004402", prior=True)
    bank = [B(1, 3, "-7000.00", "004402", "Cheque 004402 presented")]
    r, ex = run_and_classify(bank, [carried, cleared])
    assert only(r).book_ids == ("k8",)               # cleared this period
    assert classes(ex) == {"k9": "prior_period"}     # still outstanding, carried again


def test_classification_never_assigns_bank_or_cashbook_errors():
    bank = [B(i, 5, f"-{i}.00", None, "random text") for i in range(1, 6)]
    book = [K(i, 1, f"{i}.00", None, "random text") for i in range(1, 6)]
    _, ex = run_and_classify(bank, book)
    assert not {e.classification for e in ex} & {"bank_error", "cashbook_error"}


def test_reconciliation_sample_month_end_to_end():
    """The October sample files: everything matches except the documented exceptions."""
    bank = [B(1, 2, "350000.00", "DEP2610001", "Cash deposit Westlands branch"),
            B(2, 5, "-45600.00", "CHQ004512", "Cheque 004512 Office supplies Ltd"),
            B(3, 7, "128450.00", "MPS8KX21Q", "Paybill collections member loans"),
            B(4, 10, "-412000.00", "EFT77120", "EFT salaries October staff"),
            B(5, 15, "-1250.00", "LF1510", "Ledger fees"),
            B(6, 18, "215000.00", "DEP2610002", "Cash deposit Thika branch"),
            B(7, 22, "-18750.00", "STO3301", "Standing order insurance premium"),
            B(8, 25, "60000.00", "RTGS90012", "RTGS from Partner Bank dividend"),
            B(9, 31, "2140.00", "INT3110", "Interest on current account"),
            B(10, 31, "-187.50", "EXD3110", "Excise duty on charges")]
    book = [K(1, 2, "350000.00", "DEP2610001", "Cash banked Westlands"),
            K(2, 4, "-45600.00", "CHQ004512", "Office supplies Ltd cheque"),
            K(3, 7, "128450.00", "MPS8KX21Q", "Paybill loan repayments"),
            K(4, 10, "-412000.00", "EFT77120", "October salaries"),
            K(5, 18, "215000.00", "DEP2610002", "Cash banked Thika"),
            K(6, 22, "-18750.00", "STO3301", "Insurance premium October"),
            K(7, 29, "-27500.00", "CHQ004530", "Cheque 004530 Security services"),
            K(8, 30, "49750.00", "DEP2610003", "Cash banked Nyeri (in transit)")]
    r, ex = run_and_classify(bank, book)
    assert r.stats["exact"] == 6 and r.stats["suggested"] == 0
    assert classes(ex) == {"b5": "bank_charge", "b8": "direct_credit", "b9": "direct_credit", "b10": "bank_charge",
                           "k7": "unpresented_payment", "k8": "deposit_in_transit"}
