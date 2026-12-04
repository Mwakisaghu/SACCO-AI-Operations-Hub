import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.agents.bank_reconciliation.ingestion import AGENT
from app.platform.api.deps import DB, require_agent
from app.agents.bank_reconciliation.permissions import P
from app.agents.bank_reconciliation.schemas import (
    BankAccountCreate,
    BankAccountOut,
    BankAccountUpdate,
    CashbookAccountCreate,
    CashbookAccountUpdate,
    CashbookAccountOut,
)
from app.platform.schemas.org import DeleteRequest
from app.agents.bank_reconciliation.services.bank_accounts import BankAccountService
from app.platform.services.context import OrgContext

router = APIRouter(tags=["bank reconciliation: accounts"])
View = Annotated[OrgContext, Depends(require_agent(AGENT, P.ACCOUNTS_VIEW))]
Manage = Annotated[OrgContext, Depends(require_agent(AGENT, P.ACCOUNTS_MANAGE))]


@router.get("/cashbook-accounts", response_model=list[CashbookAccountOut])
def list_cashbooks(ctx: View, db: DB):
    return BankAccountService(db, ctx).list_cashbooks()


@router.post("/cashbook-accounts", response_model=CashbookAccountOut, status_code=status.HTTP_201_CREATED)
def create_cashbook(body: CashbookAccountCreate, ctx: Manage, db: DB):
    return BankAccountService(db, ctx).create_cashbook(**body.model_dump())


@router.patch("/cashbook-accounts/{cashbook_id}", response_model=CashbookAccountOut)
def update_cashbook(cashbook_id: uuid.UUID, body: CashbookAccountUpdate, ctx: Manage, db: DB):
    return BankAccountService(db, ctx).update_cashbook(cashbook_id, body.model_dump(exclude_unset=True))


@router.get("/bank-profiles")
def list_bank_profiles(ctx: View, db: DB):
    """Versioned bank import profiles with their validation status."""
    from app.agents.bank_reconciliation.services.profiles import current_profiles

    return [{**p.definition, "id": str(p.id)} for p in current_profiles(db)]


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
