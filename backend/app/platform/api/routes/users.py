import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.platform.api.deps import DB, require
from app.core.permissions import Perm
from app.platform.models import UserOrganisation
from app.platform.schemas.org import MemberCreate, MemberCreated, MemberOut, MemberUpdate
from app.platform.services.context import OrgContext
from app.platform.services.user_service import UserService

router = APIRouter(prefix="/api/v1/users", tags=["users"])


def _out(m: UserOrganisation) -> MemberOut:
    return MemberOut(user_id=m.user_id, email=m.user.email, full_name=m.user.full_name, role_code=m.role.code,
                     role_name=m.role.name, is_active=m.is_active, user_is_active=m.user.is_active,
                     last_login_at=m.user.last_login_at)


@router.get("", response_model=list[MemberOut])
def list_users(ctx: Annotated[OrgContext, Depends(require(Perm.USER_VIEW))], db: DB):
    return [_out(m) for m in UserService(db).list_members(ctx)]


@router.post("", response_model=MemberCreated, status_code=status.HTTP_201_CREATED)
def add_user(body: MemberCreate, ctx: Annotated[OrgContext, Depends(require(Perm.USER_MANAGE))], db: DB):
    m, invite = UserService(db).add_user(ctx, email=body.email, full_name=body.full_name,
                                         role_code=body.role_code, password=body.password)
    return MemberCreated(**_out(m).model_dump(), invite_sent=invite)


@router.patch("/{user_id}", response_model=MemberOut)
def update_user(user_id: uuid.UUID, body: MemberUpdate,
                ctx: Annotated[OrgContext, Depends(require(Perm.USER_MANAGE))], db: DB):
    m = UserService(db).update_member(ctx, user_id, **body.model_dump(exclude_unset=True))
    return _out(m)


@router.post("/{user_id}/send-password-reset", status_code=status.HTTP_202_ACCEPTED)
def send_password_reset(user_id: uuid.UUID, ctx: Annotated[OrgContext, Depends(require(Perm.USER_MANAGE))],
                        db: DB):
    UserService(db).send_reset(ctx, user_id)
    return {"detail": "Password reset link issued"}
