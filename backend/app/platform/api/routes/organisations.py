from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy import select

from app.core.errors import PermissionDenied
from app.core.permissions import Perm
from app.platform.api.deps import DB, CurrentUserDep, require
from app.platform.models import Role
from app.platform.schemas.org import OrganisationCreate, OrganisationOut, OrganisationUpdate, RoleOut
from app.platform.services.context import OrgContext
from app.platform.services.organisation_service import OrganisationService

router = APIRouter(prefix="/api/v1", tags=["organisation"])


@router.post("/organisations", response_model=OrganisationOut, status_code=status.HTTP_201_CREATED)
def create_organisation(body: OrganisationCreate, current: CurrentUserDep, db: DB):
    """Platform administrators provision new tenant organisations."""
    if not current.user.is_platform_admin:
        raise PermissionDenied("Only platform administrators can create organisations")
    data = body.model_dump()
    admin_id = data.pop("admin_user_id") or current.user.id
    return OrganisationService(db).create(current.actor, admin_user_id=admin_id, **data)


@router.get("/organisation", response_model=OrganisationOut)
def get_current_organisation(ctx: Annotated[OrgContext, Depends(require(Perm.ORG_VIEW))], db: DB):
    return OrganisationService(db).get(ctx.organisation_id)


@router.patch("/organisation", response_model=OrganisationOut)
def update_current_organisation(body: OrganisationUpdate,
                                ctx: Annotated[OrgContext, Depends(require(Perm.ORG_MANAGE))], db: DB):
    return OrganisationService(db).update(ctx, body.model_dump(exclude_unset=True))


@router.get("/roles", response_model=list[RoleOut])
def list_roles(ctx: Annotated[OrgContext, Depends(require(Perm.ORG_VIEW))], db: DB):
    roles = db.scalars(select(Role).order_by(Role.name)).all()
    return [RoleOut(code=r.code, name=r.name, permissions=sorted(p.code for p in r.permissions)) for r in roles]
