import uuid

from pydantic import BaseModel, EmailStr, Field

from app.platform.schemas.common import ApiModel


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class MembershipOut(ApiModel):
    organisation_id: uuid.UUID
    organisation_name: str
    organisation_code: str
    role_code: str
    role_name: str
    permissions: list[str]
    is_sample_data: bool


class MeOut(ApiModel):
    id: uuid.UUID
    email: str
    full_name: str
    is_platform_admin: bool
    memberships: list[MembershipOut]


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: MeOut


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class ResetRequest(BaseModel):
    email: EmailStr


class ResetConfirm(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    new_password: str = Field(min_length=1, max_length=256)
