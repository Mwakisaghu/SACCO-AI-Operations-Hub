import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field

from app.schemas.common import ApiModel, Money


class OrganisationOut(ApiModel):
    id: uuid.UUID
    name: str
    code: str
    base_currency: str
    time_zone: str
    contact_email: str | None
    contact_phone: str | None
    address: str | None
    reporting_config: dict[str, Any]
    is_active: bool
    is_sample_data: bool
    created_at: datetime
    updated_at: datetime


class OrganisationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    code: str = Field(min_length=2, max_length=50, pattern=r"^[A-Za-z0-9_-]+$")
    base_currency: str = Field(default="KES", min_length=3, max_length=3)
    time_zone: str = "Africa/Nairobi"
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=50)
    admin_user_id: uuid.UUID | None = None


class OrganisationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    base_currency: str | None = Field(default=None, min_length=3, max_length=3)
    time_zone: str | None = None
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=1000)
    reporting_config: dict[str, Any] | None = None


class RoleOut(ApiModel):
    code: str
    name: str
    permissions: list[str]


class MemberOut(ApiModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role_code: str
    role_name: str
    is_active: bool
    user_is_active: bool
    last_login_at: datetime | None


class MemberCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    role_code: str
    password: str | None = Field(default=None, max_length=256)


class MemberUpdate(BaseModel):
    role_code: str | None = None
    is_active: bool | None = None
    full_name: str | None = Field(default=None, min_length=2, max_length=200)


class MemberCreated(MemberOut):
    invite_sent: bool


class CashbookAccountOut(ApiModel):
    id: uuid.UUID
    gl_account_no: str
    name: str
    currency: str
    source_system: str | None


class CashbookAccountCreate(BaseModel):
    gl_account_no: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)
    currency: str = Field(min_length=3, max_length=3)
    source_system: str | None = Field(default=None, max_length=100)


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
    opening_balance: Money = Field(default=0, max_digits=20, decimal_places=2)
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


class DeleteRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


class AuditLogOut(ApiModel):
    id: uuid.UUID
    occurred_at: datetime
    actor_user_id: uuid.UUID | None
    actor_email: str | None = None
    action: str
    entity_type: str | None
    entity_id: str | None
    reason: str | None
    details: dict[str, Any]
    ip_address: str | None


class SettingUpdate(BaseModel):
    key: str
    value: Any
    reason: str | None = Field(default=None, max_length=1000)
