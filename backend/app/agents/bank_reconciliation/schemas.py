"""Bank Reconciliation agent API schemas."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.platform.schemas.common import ApiModel, Money


class CashbookAccountOut(ApiModel):
    id: uuid.UUID
    gl_account_no: str
    name: str
    currency: str
    source_system: str | None
    external_codes: list[str] = Field(default_factory=list)


class CashbookAccountCreate(BaseModel):
    gl_account_no: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)
    currency: str = Field(min_length=3, max_length=3)
    source_system: str | None = Field(default=None, max_length=100)
    external_codes: list[str] = Field(default_factory=list, max_length=10,
                                      description="Other codes for this account in exports, e.g. the Business Central "
                                                  "bank account code")


class CashbookAccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    source_system: str | None = Field(default=None, max_length=100)
    external_codes: list[str] | None = Field(default=None, max_length=10)


BankCode = Literal["NCBA", "KCB", "COOP", "EQUITY", "OTHER"]
AccountStatus = Literal["active", "inactive", "closed"]


class BankAccountOut(ApiModel):
    id: uuid.UUID
    bank_name: str
    bank_code: str | None
    branch: str | None
    account_name: str
    account_number: str
    currency: str
    cashbook_account_id: uuid.UUID | None
    cashbook_account: CashbookAccountOut | None
    description: str | None
    opening_balance: Money
    status: str
    created_at: datetime
    updated_at: datetime


class BankAccountCreate(BaseModel):
    bank_name: str = Field(min_length=2, max_length=100)
    bank_code: BankCode | None = None
    branch: str | None = Field(default=None, max_length=100)
    account_name: str = Field(min_length=2, max_length=200)
    account_number: str = Field(min_length=3, max_length=50, pattern=r"^[A-Za-z0-9 -]+$")
    currency: str = Field(min_length=3, max_length=3)
    cashbook_account_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=2000)
    # Accepts "1234.50" or 1234.50 in JSON; parsed to Decimal (strict: max 2 dp).
    opening_balance: Money = Field(default=Decimal("0.00"), max_digits=20, decimal_places=2)
    status: AccountStatus = "active"


class BankAccountUpdate(BaseModel):
    bank_name: str | None = Field(default=None, min_length=2, max_length=100)
    bank_code: BankCode | None = None
    branch: str | None = Field(default=None, max_length=100)
    account_name: str | None = Field(default=None, min_length=2, max_length=200)
    account_number: str | None = Field(default=None, min_length=3, max_length=50, pattern=r"^[A-Za-z0-9 -]+$")
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    cashbook_account_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=2000)
    opening_balance: Money | None = Field(default=None, max_digits=20, decimal_places=2)
    status: AccountStatus | None = None
