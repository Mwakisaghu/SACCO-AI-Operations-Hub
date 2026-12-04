import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, EmailStr, Field

from app.platform.schemas.common import ApiModel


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
