"""Canonical output of structured statement readers."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from app.platform.ingestion.readers import RawTable

STD_HEADERS = ["Transaction Date", "Value Date", "Reference", "Bank Reference", "Description", "Transaction Type",
               "Debit", "Credit", "Balance", "Currency"]


@dataclass
class StatementLine:
    transaction_date: date | None
    value_date: date | None
    reference: str | None
    bank_reference: str | None
    description: str | None
    transaction_type: str | None
    debit: Decimal | None
    credit: Decimal | None
    balance: Decimal | None = None
    currency: str | None = None

    def cells(self) -> list:
        return [self.transaction_date, self.value_date, self.reference, self.bank_reference, self.description,
                self.transaction_type, self.debit, self.credit, self.balance, self.currency]


@dataclass
class StatementMeta:
    source_format: str
    account: str | None = None
    currency: str | None = None
    opening_balance: Decimal | None = None
    closing_balance: Decimal | None = None
    period_start: date | None = None
    period_end: date | None = None
    statement_reference: str | None = None
    bank_identifier: str | None = None          # e.g. BIC from MT940 envelope / :25:, CAMT servicer BIC
    text_sample: str = ""                        # used for bank profile detection
    warnings: list[str] = field(default_factory=list)
    extraction: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        def s(v):
            return None if v is None else str(v) if isinstance(v, Decimal) else v.isoformat() if isinstance(v, date) else v
        return {"source_format": self.source_format, "account": self.account, "currency": self.currency,
                "opening_balance": s(self.opening_balance), "closing_balance": s(self.closing_balance),
                "period_start": s(self.period_start), "period_end": s(self.period_end),
                "statement_reference": self.statement_reference, "bank_identifier": self.bank_identifier,
                "text_sample": self.text_sample[:4000], "warnings": self.warnings, "extraction": self.extraction}


def to_table(lines: list[StatementLine], meta: StatementMeta) -> RawTable:
    preamble = [f"Source format: {meta.source_format}"]
    if meta.account:
        preamble.append(f"Account Number: {meta.account}")
    if meta.statement_reference:
        preamble.append(f"Statement reference: {meta.statement_reference}")
    rows: list[list] = [[p] for p in preamble] + [list(STD_HEADERS)] + [ln.cells() for ln in lines]
    return RawTable(sheet_name=None, rows=rows, header_row=len(preamble), headers=list(STD_HEADERS),
                    meta=meta.as_dict())
