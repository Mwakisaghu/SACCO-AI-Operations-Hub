from fastapi import APIRouter, Depends, Request, Response, status

from app.core.config import get_settings
from app.core.errors import AuthenticationFailed
from app.core.rate_limit import limited
from app.platform.api.deps import DB, CurrentUserDep, client_ip
from app.platform.models import User
from app.platform.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    MembershipOut,
    MeOut,
    ResetConfirm,
    ResetRequest,
    TokenOut,
)
from app.platform.services.auth_service import AuthService, IssuedTokens

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def me_out(user: User) -> MeOut:
    return MeOut(
        id=user.id, email=user.email, full_name=user.full_name, is_platform_admin=user.is_platform_admin,
        memberships=[
            MembershipOut(
                organisation_id=m.organisation_id, organisation_name=m.organisation.name,
                organisation_code=m.organisation.code, role_code=m.role.code, role_name=m.role.name,
                permissions=sorted(p.code for p in m.role.permissions),
                is_sample_data=m.organisation.is_sample_data,
            )
            for m in user.memberships
            if m.is_active and m.organisation.deleted_at is None and m.organisation.is_active
        ],
    )


def _token_response(response: Response, tokens: IssuedTokens) -> TokenOut:
    s = get_settings()
    response.set_cookie(
        s.refresh_cookie_name, tokens.refresh_token, httponly=True, secure=s.cookie_secure, samesite="strict",
        max_age=s.session_days * 86400, path="/api/v1/auth",
    )
    return TokenOut(access_token=tokens.access_token, expires_in=s.access_token_minutes * 60,
                    user=me_out(tokens.user))


@router.post("/login", response_model=TokenOut, dependencies=[Depends(limited("login"))])
def login(body: LoginRequest, request: Request, response: Response, db: DB):
    tokens = AuthService(db).login(body.email, body.password, ip=client_ip(request),
                                   user_agent=request.headers.get("user-agent"))
    return _token_response(response, tokens)


@router.post("/refresh", response_model=TokenOut)
def refresh(request: Request, response: Response, db: DB):
    token = request.cookies.get(get_settings().refresh_cookie_name)
    if not token:
        raise AuthenticationFailed("No session")
    tokens = AuthService(db).refresh(token, ip=client_ip(request), user_agent=request.headers.get("user-agent"))
    return _token_response(response, tokens)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, current: CurrentUserDep, db: DB):
    AuthService(db).logout(current.session_id, current.actor)
    response.delete_cookie(get_settings().refresh_cookie_name, path="/api/v1/auth")


@router.get("/me", response_model=MeOut)
def me(current: CurrentUserDep):
    return me_out(current.user)


@router.post("/password/change", status_code=status.HTTP_204_NO_CONTENT)
def change_password(body: ChangePasswordRequest, current: CurrentUserDep, db: DB):
    AuthService(db).change_password(current.user, body.current_password, body.new_password, current.actor)


@router.post("/password-reset/request", status_code=status.HTTP_202_ACCEPTED,
             dependencies=[Depends(limited("reset_request"))])
def password_reset_request(body: ResetRequest, db: DB):
    AuthService(db).request_password_reset(body.email)
    return {"detail": "If an account exists for that email, a reset link has been sent."}


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT,
             dependencies=[Depends(limited("reset_confirm"))])
def password_reset_confirm(body: ResetConfirm, db: DB):
    AuthService(db).confirm_password_reset(body.token, body.new_password)
