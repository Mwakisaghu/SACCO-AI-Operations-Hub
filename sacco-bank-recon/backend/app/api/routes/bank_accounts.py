import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import DB, require
from app.core.permissions import Perm
from app.schemas.org import (
    BankAccountCreate,
    BankAccountOut,
    BankAccountUpdate,
    CashbookAccountCreate,
    CashbookAccountOut,
    DeleteRequest,
)
from app.services.bank_account_service import BankAccountService
from app.services.context import OrgContext

router = APIRouter(prefix="/api/v1", tags=["bank accounts"])
View = Annotated[OrgContext, Depends(require(Perm.BANK_ACCOUNT_VIEW))]
Manage = Annotated[OrgContext, Depends(require(Perm.BANK_ACCOUNT_MANAGE))]


@router.get("/cashbook-accounts", response_model=list[CashbookAccountOut])
def list_cashbooks(ctx: View, db: DB):
    return BankAccountService(db, ctx).list_cashbooks()


@router.post("/cashbook-accounts", response_model=CashbookAccountOut, status_code=status.HTTP_201_CREATED)
def create_cashbook(body: CashbookAccountCreate, ctx: Manage, db: DB):
    return BankAccountService(db, ctx).create_cashbook(**body.model_dump())


@router.get("/bank-accounts", response_model=list[BankAccountOut])
def list_bank_accounts(ctx: View, db: DB, status_filter: Annotated[str | None, Query(alias="status")] = None,
                       search: str | None = None):
    return BankAccountService(db, ctx).list(status=status_filter, search=search)


@router.post("/bank-accounts", response_model=BankAccountOut, status_code=status.HTTP_201_CREATED)
def create_bank_account(body: BankAccountCreate, ctx: Manage, db: DB):
    return BankAccountService(db, ctx).create(body.model_dump())


@router.get("/bank-accounts/{account_id}", response_model=BankAccountOut)
def get_bank_account(account_id: uuid.UUID, ctx: View, db: DB):
    return BankAccountService(db, ctx).get(account_id)


@router.patch("/bank-accounts/{account_id}", response_model=BankAccountOut)
def update_bank_account(account_id: uuid.UUID, body: BankAccountUpdate, ctx: Manage, db: DB):
    return BankAccountService(db, ctx).update(account_id, body.model_dump(exclude_unset=True))


@router.post("/bank-accounts/{account_id}/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_bank_account(account_id: uuid.UUID, body: DeleteRequest, ctx: Manage, db: DB):
    """Soft delete with a mandatory reason (POST so the reason travels in the body)."""
    BankAccountService(db, ctx).delete(account_id, body.reason)
