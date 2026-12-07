"""Reconciliation calculation: pure unit tests (no database, no API, no AI)."""

from decimal import Decimal

import pytest

from app.agents.bank_reconciliation.domain.calculation import (
    AdjustmentLine,
    CalculationInput,
    balance_at_period_end,
    calculate,
    propose_adjustment,
)

D = Decimal


def line(i, component, amount, source="system", status="accepted", evidence=True, txn=None):
    return AdjustmentLine(f"a{i}", component, D(amount), f"item {i}", source, status, evidence, txn or f"t{i}")


def october_lines():
    """The sample month: 2 timing items in the cashbook, 4 bank items not yet in the cashbook."""
    return [line(1, "deposits_in_transit", "49750.00"), line(2, "unpresented_payments", "-27500.00"),
            line(3, "unrecorded_bank_credits", "60000.00"), line(4, "unrecorded_bank_credits", "2140.00"),
            line(5, "unrecorded_bank_debits", "-1250.00"), line(6, "unrecorded_bank_debits", "-187.50")]


def test_sample_month_balances():
    c = calculate(CalculationInput(statement_closing=D("1527802.50"), cashbook_closing=D("1489350.00"),
                                   precision=D("0.01"), adjustments=october_lines()))
    assert c.components["deposits_in_transit"] == D("49750.00")
    assert c.components["unpresented_payments"] == D("-27500.00")
    assert c.components["unrecorded_bank_credits"] == D("62140.00")
    assert c.components["unrecorded_bank_debits"] == D("-1437.50")
    assert c.adjusted_bank == D("1550052.50") == c.adjusted_cashbook
    assert c.difference == D("0.00") and c.balanced and c.problems == []
    d = c.as_dict()
    assert d["adjusted_bank"] == "1550052.50" and d["difference"] == "0.00"
    assert [x["code"] for x in d["components"]][:3] == ["deposits_in_transit", "unpresented_payments", "bank_errors"]


def test_reconciliation_difference_is_reported_not_hidden():
    lines = october_lines()[:-1]                      # excise duty not adjusted
    c = calculate(CalculationInput(D("1527802.50"), D("1489350.00"), D("0.01"), lines))
    assert c.difference == D("-187.50") and not c.balanced


def test_precision_rule():
    lines = october_lines() + [line(9, "cashbook_corrections", "0.01")]
    c = calculate(CalculationInput(D("1527802.50"), D("1489350.00"), D("0.01"), lines))
    assert c.difference == D("-0.01") and c.balanced           # within 0.01
    c = calculate(CalculationInput(D("1527802.50"), D("1489350.00"), D("0.00"), lines))
    assert not c.balanced                                       # exact agreement required


def test_bank_errors_and_cashbook_corrections_both_signs():
    c = calculate(CalculationInput(D("1000.00"), D("1000.00"), D("0.01"), [
        line(1, "bank_errors", "-200.00"), line(2, "cashbook_corrections", "-200.00"),
        line(3, "bank_errors", "50.00"), line(4, "cashbook_corrections", "50.00")]))
    assert c.adjusted_bank == c.adjusted_cashbook == D("850.00") and c.balanced


def test_missing_balances_cannot_balance():
    c = calculate(CalculationInput(None, D("1000.00"), D("0.01"), []))
    assert c.difference is None and not c.balanced and "statement closing" in c.problems[0]


def test_duplicate_adjustment_application_is_refused():
    with pytest.raises(ValueError, match="included twice"):
        calculate(CalculationInput(D("0.00"), D("0.00"), D("0.01"), [line(1, "bank_errors", "1.00")] * 2))
    with pytest.raises(ValueError, match="more than one adjustment"):
        calculate(CalculationInput(D("0.00"), D("0.00"), D("0.01"), [
            line(1, "bank_errors", "1.00", txn="t1"), line(2, "cashbook_corrections", "1.00", txn="t1")]))


def test_wrong_sign_is_a_problem_and_blocks_balance():
    c = calculate(CalculationInput(D("100.00"), D("100.00"), D("0.01"), [
        line(1, "unpresented_payments", "10.00"), line(2, "cashbook_corrections", "10.00")]))
    assert c.difference == D("0.00") and not c.balanced and "wrong sign" in c.problems[0]


def test_only_proposed_or_accepted_adjustments_included():
    with pytest.raises(ValueError):
        calculate(CalculationInput(D("0"), D("0"), D("0.01"), [line(1, "bank_errors", "1.00", status="rejected")]))


def test_floats_refused():
    with pytest.raises(TypeError):
        calculate(CalculationInput(1527802.5, D("0"), D("0.01"), []))
    with pytest.raises(TypeError):
        propose_adjustment("bank", "bank_charge", -1.5)


@pytest.mark.parametrize("side,cls,amount,expected", [
    ("book", "deposit_in_transit", "49750.00", ("deposits_in_transit", "49750.00")),
    ("book", "unpresented_payment", "-27500.00", ("unpresented_payments", "-27500.00")),
    ("bank", "bank_charge", "-1250.00", ("unrecorded_bank_debits", "-1250.00")),
    ("bank", "direct_debit", "-18750.00", ("unrecorded_bank_debits", "-18750.00")),
    ("bank", "direct_credit", "60000.00", ("unrecorded_bank_credits", "60000.00")),
    ("bank", "duplicate_bank", "-500.00", ("bank_errors", "500.00")),       # the bank reverses the duplicate
    ("book", "duplicate_book", "-800.00", ("cashbook_corrections", "800.00")),
])
def test_proposal_mapping(side, cls, amount, expected):
    p = propose_adjustment(side, cls, D(amount))
    assert (p.component, p.amount) == (expected[0], D(expected[1]))


@pytest.mark.parametrize("side,cls,amount", [
    ("bank", "unidentified", "100.00"), ("book", "unidentified", "-100.00"),
    ("bank", "amount_discrepancy", "-412000.00"), ("book", "date_discrepancy", "-6000.00"),
    ("bank", "bank_error", "-10.00"), ("book", "cashbook_error", "10.00"),
    ("book", "deposit_in_transit", "-5.00"),          # a 'deposit' that takes money out is not a timing item
    ("bank", "direct_credit", "-5.00"),
])
def test_unknown_meaning_gets_no_automatic_adjustment(side, cls, amount):
    # Never treat every unmatched item as a timing difference.
    assert propose_adjustment(side, cls, D(amount)) is None


def test_balance_at_period_end_removes_later_movements():
    # Statement runs to 5 November: closing 1,000.00 includes +300 and -50 dated after 31 October.
    assert balance_at_period_end(D("1000.00"), [D("300.00"), D("-50.00")]) == D("750.00")
    assert balance_at_period_end(D("1000.00"), []) == D("1000.00")
