"""Rule-based mapping suggestions. Deterministic (no AI) and always reviewed by a person.

Confidence:
- high:   the chart of accounts gives the account's category and a keyword in its name points to one
          line of that category
- medium: a keyword matched but the category is unknown, or the line splits current and non-current
          items (loans, borrowings) so the choice needs checking
- low:    only the category (or the account number's first digit) was available

A suggestion is stored with status 'suggested' and every reporting run flags it until a person
confirms or changes it (D-103).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# (nature, pattern, line_code, needs_review) in priority order within each nature
_RULES: dict[str, list[tuple[str, str, bool]]] = {
    "asset": [
        (r"provision|impairment|allowance|bad and doubtful", "LOAN_PROVISION", False),
        (r"accumulated depreciation|acc\.? ?dep|depreciation", "PPE", False),
        (r"amorti[sz]ation|software|intangible|licen[cs]e", "INTANGIBLES", False),
        (r"interest receivable|accrued interest|receivable|debtor|prepay", "RECEIVABLES", False),
        (r"fixed deposit|treasury bill|t-?bill|call deposit|money market", "INVESTMENTS_CURRENT", True),
        (r"investment|shares in|\bshares\b|bond|unit trust", "INVESTMENTS_NONCURRENT", True),
        (r"\b(cash|petty|m-?pesa|float|till)\b|\bbank\b(?!.*loan)", "CASH", False),
        (r"(emergency|school|instant|short[- ]term|salary advance).*loan|loan.*(emergency|school|instant)",
         "LOANS_CURRENT", True),
        (r"\bloans?\b|advances? to members", "LOANS_NONCURRENT", True),
        (r"land|building|furniture|equipment|motor|vehicle|computer|fitting|property|plant", "PPE", False),
        (r"staff advance|deposit paid|sundry", "RECEIVABLES", False),
    ],
    "liability": [
        (r"non[- ]?withdrawable|bosa", "MEMBER_DEPOSITS", False),
        (r"savings|fosa|\bwithdrawable|junior|holiday|christmas", "MEMBER_SAVINGS", False),
        (r"members?'? deposits?", "MEMBER_DEPOSITS", False),
        (r"interest on deposits payable|dividends? payable|interest payable|rebate payable|interest on shares",
         "INTEREST_DIVIDENDS_PAYABLE", False),
        (r"(income|corporation) tax|tax payable", "TAX_PAYABLE", False),
        (r"\bloan|borrowing|overdraft|\bbank\b|line of credit", "BORROWINGS_NONCURRENT", True),
        (r"payable|creditor|accru|withholding|excise|levy|deferred|suspense|unclaimed", "PAYABLES", False),
    ],
    "equity": [
        (r"statutory reserve", "STATUTORY_RESERVE", False),
        (r"share capital|\bshares?\b", "SHARE_CAPITAL", False),
        (r"grant|donation", "CAPITAL_GRANTS", False),
        (r"retained|accumulated (surplus|profit)|revenue reserve|surplus", "RETAINED_EARNINGS", False),
        (r"proposed dividend|dividend|honorari", "PROPOSED_DIVIDENDS", False),
        (r"reserve|revaluation", "OTHER_RESERVES", False),
    ],
    "income": [
        (r"gain|disposal|exceptional|recover(y|ies) of bad", "NON_OPERATING", False),
        (r"interest", "INTEREST_INCOME", False),
        (r"entrance|registration|membership fee", "OTHER_OPERATING_INCOME", False),
        (r"fee|commission|charges|penalt|processing|ledger", "FEE_INCOME", False),
        (r"dividend|rent|grant|sundry|other", "OTHER_OPERATING_INCOME", False),
    ],
    "expense": [
        (r"(income|corporation) tax|tax expense", "TAX_EXPENSE", False),
        (r"provision|impairment|bad debt|loan loss|write[- ]?off", "IMPAIRMENT", False),
        (r"depreciation|amorti[sz]ation", "DEPRECIATION", False),
        (r"interest", "INTEREST_EXPENSE", False),
        (r"salar|wage|staff|nssf|nhif|shif|pension|medical|gratuity|paye|bonus|housing levy|personnel|overtime",
         "PERSONNEL", False),
        (r"\bagm\b|annual general|delegate|board|committee|education|governance|honorari|supervisory",
         "OTHER_OPERATING_EXPENSES", False),
    ],
}
_FALLBACK = {"asset": "RECEIVABLES", "liability": "PAYABLES", "equity": "OTHER_RESERVES",
             "income": "OTHER_OPERATING_INCOME", "expense": "ADMINISTRATIVE"}
_DIGIT_NATURE = {"1": "asset", "2": "liability", "3": "equity", "4": "income", "5": "expense", "6": "expense",
                 "7": "expense"}


@dataclass(frozen=True)
class Suggestion:
    line_code: str
    confidence: str
    reason: str


def suggest(account_no: str, name: str | None, nature: str | None, income_balance: str | None = None,
            subcategory: str | None = None, available: set[str] | None = None) -> Suggestion | None:
    """Suggest a report line. `available` restricts suggestions to lines in the current template."""
    text = f"{name or ''} {subcategory or ''}".lower()
    source = "the chart of accounts category"
    if nature is None and income_balance == "balance_sheet":
        for n in ("asset", "liability", "equity"):
            s = _match(n, text, available)
            if s:
                return Suggestion(s[0], "medium", f"Balance sheet account; name suggests {s[1]}")
        return None
    if nature is None and income_balance == "income_statement":
        for n in ("expense", "income"):
            s = _match(n, text, available)
            if s:
                return Suggestion(s[0], "medium", f"Income statement account; name suggests {s[1]}")
        return None
    guessed = False
    if nature is None:
        first = (account_no or "").strip()[:1]
        nature = _DIGIT_NATURE.get(first)
        guessed = True
        source = f"the account number starting with {first} (a common numbering convention)"
        if nature is None:
            return None
    s = _match(nature, text, available)
    if s:
        line, kw, review = s
        if guessed:
            return Suggestion(line, "low", f"Category guessed from {source}; name matches '{kw}'")
        return Suggestion(line, "medium" if review else "high",
                          f"{nature.capitalize()} per {source}; name matches '{kw}'"
                          + ("; check current/non-current" if review else ""))
    fb = _FALLBACK[nature]
    if available is not None and fb not in available:
        return None
    return Suggestion(fb, "low", f"{nature.capitalize()} per {source}; no keyword matched, so the general "
                                 f"{nature} line was chosen")


def _match(nature: str, text: str, available: set[str] | None) -> tuple[str, str, bool] | None:
    for pattern, line, review in _RULES.get(nature, []):
        if available is not None and line not in available:
            continue
        mo = re.search(pattern, text)
        if mo:
            return line, mo.group(0).strip(), review
    return None
