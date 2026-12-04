import uuid
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import Conflict, ValidationFailed
from app.agents.bank_reconciliation.models import BankAccount, CashbookAccount
from app.platform.repositories.tenant import TenantRepository
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext

BANK_CODES = {"NCBA", "KCB", "COOP", "EQUITY", "OTHER"}
STATUSES = {"active", "inactive", "closed"}


def _check_currency(cur: str) -> None:
    if len(cur) != 3 or not cur.isalpha() or not cur.isupper():
        raise ValidationFailed("Currency must be a 3-letter ISO 4217 code, e.g. KES")


class BankAccountService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db = db
        self.ctx = ctx
        self.accounts = TenantRepository(db, BankAccount, ctx.organisation_id)
        self.cashbooks = TenantRepository(db, CashbookAccount, ctx.organisation_id)
        self.audit = AuditService(db)

    # --- cashbook GL accounts ----------------------------------------------------
    def list_cashbooks(self):
        return self.cashbooks.list(self.cashbooks.query().order_by(CashbookAccount.gl_account_no), limit=1000)

    @staticmethod
    def _codes(codes: list[str] | None) -> list[str]:
        out = []
        for c in codes or []:
            c = c.strip()
            if c and c not in out:
                if len(c) > 50:
                    raise ValidationFailed("Account codes must be at most 50 characters")
                out.append(c)
        return out

    def create_cashbook(self, *, gl_account_no: str, name: str, currency: str,
                        source_system: str | None = None, external_codes: list[str] | None = None) -> CashbookAccount:
        _check_currency(currency)
        cb = CashbookAccount(gl_account_no=gl_account_no.strip(), name=name.strip(), currency=currency,
                             source_system=source_system, external_codes=self._codes(external_codes))
        try:
            self.cashbooks.add(cb)
        except IntegrityError as exc:
            self.db.rollback()
            raise Conflict(f"GL account {gl_account_no} already exists") from exc
        self.audit.record("cashbook_account.created", actor=self.ctx.actor, organisation_id=self.ctx.organisation_id,
                          entity_type="cashbook_account", entity_id=cb.id,
                          details={"gl_account_no": cb.gl_account_no, "currency": currency})
        self.db.commit()
        return cb

    def update_cashbook(self, cashbook_id: uuid.UUID, changes: dict) -> CashbookAccount:
        cb = self.cashbooks.get(cashbook_id)
        before = {k: getattr(cb, k) for k in changes}
        if "external_codes" in changes:
            changes["external_codes"] = self._codes(changes["external_codes"])
        for k, v in changes.items():
            setattr(cb, k, v)
        self.audit.record("cashbook_account.updated", actor=self.ctx.actor, organisation_id=self.ctx.organisation_id,
                          entity_type="cashbook_account", entity_id=cb.id, details={"before": before, "after": changes})
        self.db.commit()
        self.db.refresh(cb)
        return cb

    # --- bank accounts ---------------------------------------------------------
    def list(self, *, status: str | None = None, search: str | None = None):
        stmt = self.accounts.query()
        if status:
            stmt = stmt.where(BankAccount.status == status)
        if search:
            like = f"%{search.strip()}%"
            stmt = stmt.where(BankAccount.account_name.ilike(like) | BankAccount.account_number.ilike(like)
                              | BankAccount.bank_name.ilike(like))
        return self.accounts.list(stmt.order_by(BankAccount.bank_name, BankAccount.account_number), limit=1000)

    def get(self, account_id: uuid.UUID) -> BankAccount:
        return self.accounts.get(account_id)

    def _validate(self, data: dict) -> None:
        if data.get("currency") is not None:
            _check_currency(data["currency"])
        if data.get("bank_code") is not None and data["bank_code"] not in BANK_CODES:
            raise ValidationFailed(f"bank_code must be one of {sorted(BANK_CODES)}")
        if data.get("status") is not None and data["status"] not in STATUSES:
            raise ValidationFailed(f"status must be one of {sorted(STATUSES)}")
        if data.get("opening_balance") is not None and not isinstance(data["opening_balance"], Decimal):
            raise ValidationFailed("opening_balance must be a decimal amount")
        cb_id = data.get("cashbook_account_id")
        if cb_id is not None:
            cb = self.cashbooks.get(cb_id)  # NotFound if it belongs to another organisation
            cur = data.get("currency")
            if cur and cb.currency != cur:
                raise ValidationFailed(f"Cashbook GL account currency {cb.currency} does not match {cur}")

    def create(self, data: dict) -> BankAccount:
        self._validate(data)
        acct = BankAccount(**data)
        try:
            self.accounts.add(acct)
        except IntegrityError as exc:
            self.db.rollback()
            raise Conflict("A bank account with this bank and account number already exists") from exc
        self.audit.record("bank_account.created", actor=self.ctx.actor, organisation_id=self.ctx.organisation_id,
                          entity_type="bank_account", entity_id=acct.id, details=data)
        self.db.commit()
        self.db.refresh(acct)
        return acct

    def update(self, account_id: uuid.UUID, changes: dict) -> BankAccount:
        acct = self.get(account_id)
        self._validate({k: v for k, v in changes.items() if k != "cashbook_account_id"})
        cb_id = changes.get("cashbook_account_id", acct.cashbook_account_id)
        currency = changes.get("currency", acct.currency)
        if cb_id is not None:
            cb = self.cashbooks.get(cb_id)
            if cb.currency != currency:
                raise ValidationFailed(f"Cashbook GL account currency {cb.currency} does not match {currency}")
        before = {k: getattr(acct, k) for k in changes}
        for k, v in changes.items():
            setattr(acct, k, v)
        try:
            self.db.flush()
        except IntegrityError as exc:
            self.db.rollback()
            raise Conflict("A bank account with this bank and account number already exists") from exc
        self.audit.record("bank_account.updated", actor=self.ctx.actor, organisation_id=self.ctx.organisation_id,
                          entity_type="bank_account", entity_id=acct.id,
                          details={"before": before, "after": changes})
        self.db.commit()
        self.db.refresh(acct)
        return acct

    def delete(self, account_id: uuid.UUID, reason: str) -> None:
        from datetime import UTC, datetime

        if not reason or not reason.strip():
            raise ValidationFailed("A reason is required to delete a bank account")
        acct = self.get(account_id)
        acct.deleted_at = datetime.now(UTC)
        self.audit.record("bank_account.deleted", actor=self.ctx.actor, organisation_id=self.ctx.organisation_id,
                          entity_type="bank_account", entity_id=acct.id, reason=reason.strip())
        self.db.commit()
