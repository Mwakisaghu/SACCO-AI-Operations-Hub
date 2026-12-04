"""Mapping Studio API (shared by all agents)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.permissions import Perm
from app.platform.api.deps import DB, require
from app.platform.ingestion.mapping import MappingConfig
from app.platform.ingestion.profiles import ProfileService
from app.platform.ingestion.schemas import all_schemas
from app.platform.models import ImportProfile
from app.platform.services.context import OrgContext

router = APIRouter(prefix="/api/v1", tags=["mapping studio"])
View = Annotated[OrgContext, Depends(require(Perm.MAPPING_VIEW))]
Manage = Annotated[OrgContext, Depends(require(Perm.MAPPING_MANAGE))]


def profile_out(p: ImportProfile) -> dict:
    return {"id": str(p.id), "profile_key": str(p.profile_key), "target_schema": p.target_schema, "name": p.name,
            "version": p.version, "is_current": p.is_current, "retired": p.retired, "config": p.config,
            "sample_headers": p.sample_headers, "change_note": p.change_note,
            "created_at": p.created_at.isoformat(), "created_by": str(p.created_by) if p.created_by else None}


class ProfileCreate(BaseModel):
    target_schema: str
    name: str = Field(min_length=2, max_length=150)
    headers: list[str] = Field(min_length=1, max_length=200)
    config: MappingConfig
    note: str | None = Field(default=None, max_length=500)


class VersionCreate(BaseModel):
    config: MappingConfig
    name: str | None = Field(default=None, min_length=2, max_length=150)
    headers: list[str] | None = None
    note: str = Field(min_length=3, max_length=500)


class RetireRequest(BaseModel):
    retired: bool
    reason: str = Field(min_length=3, max_length=500)


@router.get("/ingestion/schemas")
def list_schemas(ctx: View):
    """Target schemas (field definitions) registered by enabled agents, for the mapping editor."""
    return [s.describe() for s in all_schemas()]


@router.get("/mapping-profiles")
def list_profiles(ctx: View, db: DB, target_schema: str | None = None, include_retired: bool = False):
    return [profile_out(p) for p in ProfileService(db, ctx).list_current(target_schema, include_retired)]


@router.post("/mapping-profiles", status_code=201)
def create_profile(body: ProfileCreate, ctx: Manage, db: DB):
    p = ProfileService(db, ctx).create(target_schema=body.target_schema, name=body.name, headers=body.headers,
                                       config=body.config, note=body.note)
    db.commit()
    return profile_out(p)


@router.get("/mapping-profiles/{profile_key}/versions")
def profile_versions(profile_key: uuid.UUID, ctx: View, db: DB):
    return [profile_out(p) for p in ProfileService(db, ctx).versions(profile_key)]


@router.post("/mapping-profiles/{profile_key}/versions", status_code=201)
def new_version(profile_key: uuid.UUID, body: VersionCreate, ctx: Manage, db: DB):
    p = ProfileService(db, ctx).new_version(profile_key, config=body.config, name=body.name, headers=body.headers,
                                            note=body.note)
    db.commit()
    return profile_out(p)


@router.post("/mapping-profiles/{profile_key}/retire")
def retire(profile_key: uuid.UUID, body: RetireRequest, ctx: Manage, db: DB):
    p = ProfileService(db, ctx).set_retired(profile_key, body.retired, body.reason)
    db.commit()
    return profile_out(p)
