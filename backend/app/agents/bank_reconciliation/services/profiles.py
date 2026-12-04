"""Bank profile persistence: definitions in code are synced to the bank_profiles table (versioned)."""

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.agents.bank_reconciliation.bank_profiles import PROFILES, BankProfileDef
from app.agents.bank_reconciliation.models import BankProfile


def sync_bank_profiles(db: Session) -> None:
    for d in PROFILES:
        row = db.scalars(select(BankProfile).where(BankProfile.code == d.code, BankProfile.version == d.version)).first()
        if row is None:
            db.execute(update(BankProfile).where(BankProfile.code == d.code).values(is_current=False))
            row = BankProfile(code=d.code, version=d.version)
            db.add(row)
        row.bank_code, row.name, row.validation_status = d.bank_code, d.name, d.validation_status
        row.definition, row.is_current = d.as_dict(), True
    db.flush()


def current_profiles(db: Session) -> list[BankProfile]:
    return list(db.scalars(select(BankProfile).where(BankProfile.is_current.is_(True)).order_by(BankProfile.name)))


def resolve(db: Session, code: str | None, bank_code: str | None) -> BankProfileDef:
    """Profile chosen at upload, else the one for the account's bank; definitions come from the current DB row."""
    from app.agents.bank_reconciliation.bank_profiles import by_code, for_bank_code
    from app.core.errors import ValidationFailed

    d = by_code(code) if code else for_bank_code(bank_code)
    if d is None:
        raise ValidationFailed(f"Unknown bank profile '{code}'")
    row = db.scalars(select(BankProfile).where(BankProfile.code == d.code, BankProfile.is_current.is_(True))).first()
    if row is None:
        return d
    df = row.definition
    return BankProfileDef(code=df["code"], bank_code=df["bank_code"], name=df["name"], version=df["version"],
                          validation_status=df["validation_status"], formats=tuple(df["formats"]),
                          name_patterns=tuple(df["name_patterns"]), bic_codes=tuple(df["bic_codes"]),
                          mapping_defaults=df["mapping_defaults"], reader_options=df["reader_options"],
                          notes=df["notes"], verified_on=df.get("verified_on"), verified_with=df.get("verified_with"))
