"""Account mappings: account -> report line, with effective dates, suggestions and confirmation. Audited."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.financial_reporting.domain.engine import MapEntry
from app.agents.financial_reporting.domain.suggestions import suggest
from app.agents.financial_reporting.domain.template import line_index, mappable_lines
from app.agents.financial_reporting.models import FrAccount, FrAccountMapping, FrBalance, FrDataset
from app.agents.financial_reporting.services.common import org_today
from app.agents.financial_reporting.services.templates import current_template
from app.core.errors import NotFound, ValidationFailed
from app.platform.exports import safe_text
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext

FAR_PAST, FAR_FUTURE = date(1, 1, 1), date(9999, 12, 31)


def mapping_at(db: Session, organisation_id: uuid.UUID, when: date) -> dict[str, FrAccountMapping]:
    rows = db.scalars(select(FrAccountMapping).where(
        FrAccountMapping.organisation_id == organisation_id,
        (FrAccountMapping.effective_from.is_(None)) | (FrAccountMapping.effective_from <= when),
        (FrAccountMapping.effective_to.is_(None)) | (FrAccountMapping.effective_to >= when))
        .order_by(FrAccountMapping.account_no, FrAccountMapping.effective_from.desc().nulls_last())).all()
    out: dict[str, FrAccountMapping] = {}
    for r in rows:
        out.setdefault(r.account_no, r)
    return out


def to_entries(rows: dict[str, FrAccountMapping]) -> dict[str, MapEntry]:
    return {no: MapEntry(r.line_code, r.status, r.confidence) for no, r in rows.items()}


def snapshot(rows: dict[str, FrAccountMapping]) -> dict:
    return {no: {"line_code": r.line_code, "status": r.status, "confidence": r.confidence,
                 "effective_from": r.effective_from.isoformat() if r.effective_from else None,
                 "effective_to": r.effective_to.isoformat() if r.effective_to else None} for no, r in rows.items()}


def out(r: FrAccountMapping, lines: dict | None = None) -> dict:
    return {"id": str(r.id), "account_no": r.account_no, "line_code": r.line_code,
            "line_label": (lines or {}).get(r.line_code, {}).get("label"),
            "line_valid": lines is None or (r.line_code in lines and lines[r.line_code]["kind"] == "line"),
            "effective_from": r.effective_from.isoformat() if r.effective_from else None,
            "effective_to": r.effective_to.isoformat() if r.effective_to else None, "status": r.status,
            "confidence": r.confidence, "reason": r.reason, "updated_at": r.updated_at.isoformat()}


class MappingService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx
        self.audit = AuditService(db)

    @property
    def org(self) -> uuid.UUID:
        return self.ctx.organisation_id

    # -- queries ----------------------------------------------------------------------------------------
    def accounts(self, as_at: date | None = None) -> dict:
        """Every account known from the chart of accounts or any dataset, with its mappings."""
        template, version = current_template(self.db, self.org)
        lines = line_index(template)
        chart = {a.account_no: a for a in self.db.scalars(select(FrAccount).where(FrAccount.organisation_id == self.org))}
        seen = dict(self.db.execute(
            select(FrBalance.account_no, func.max(FrBalance.account_name)).join(FrDataset, FrDataset.id ==
                                                                                FrBalance.dataset_id)
            .where(FrBalance.organisation_id == self.org).group_by(FrBalance.account_no)).all())
        latest = self.db.scalars(select(FrDataset).where(FrDataset.organisation_id == self.org,
                                                         FrDataset.kind == "actual", FrDataset.has_closing.is_(True))
                                 .order_by(FrDataset.period_end.desc(), FrDataset.created_at.desc())).first()
        balances = {}
        if latest:
            for no, closing in self.db.execute(select(FrBalance.account_no, func.sum(FrBalance.closing)).where(
                    FrBalance.dataset_id == latest.id).group_by(FrBalance.account_no)):
                balances[no] = closing
        maps: dict[str, list[FrAccountMapping]] = {}
        for r in self.db.scalars(select(FrAccountMapping).where(FrAccountMapping.organisation_id == self.org)
                                 .order_by(FrAccountMapping.account_no,
                                           FrAccountMapping.effective_from.asc().nulls_first())):
            maps.setdefault(r.account_no, []).append(r)
        when = as_at or org_today(self.db, self.org)
        current = mapping_at(self.db, self.org, when)
        items = []
        for no in sorted(set(chart) | set(seen) | set(maps), key=_sort_key):
            a = chart.get(no)
            cur = current.get(no)
            items.append({
                "account_no": no, "name": a.name if a else seen.get(no), "in_chart": a is not None,
                "account_type": a.account_type if a else None, "nature": a.nature if a else None,
                "income_balance": a.income_balance if a else None, "category": a.category if a else None,
                "subcategory": a.subcategory if a else None, "blocked": a.blocked if a else False,
                "latest_closing": None if balances.get(no) is None else f"{balances[no]:.2f}",
                "current": out(cur, lines) if cur else None,
                "mappings": [out(r, lines) for r in maps.get(no, [])],
            })
        posting = [i for i in items if i["account_type"] in (None, "posting")]
        stats = {"accounts": len(posting), "mapped": sum(1 for i in posting if i["current"]),
                 "suggested": sum(1 for i in posting if i["current"] and i["current"]["status"] == "suggested"),
                 "unmapped": sum(1 for i in posting if not i["current"]),
                 "invalid": sum(1 for i in posting if i["current"] and not i["current"]["line_valid"])}
        return {"as_at": when.isoformat(), "template_version": version, "items": items, "stats": stats,
                "latest_dataset": {"id": str(latest.id), "label": latest.label,
                                   "period_end": latest.period_end.isoformat()} if latest else None,
                "lines": [{"code": ln["code"], "label": ln["label"], "statement": ln["statement"],
                           "nature": ln.get("nature")} for ln in mappable_lines(template)]}

    # -- changes -----------------------------------------------------------------------------------------
    def suggest_unmapped(self) -> dict:
        template, _ = current_template(self.db, self.org)
        available = {ln["code"] for ln in mappable_lines(template)}
        data = self.accounts()
        created = skipped = 0
        by_conf: dict[str, int] = {}
        for i in data["items"]:
            if i["mappings"] or i["account_type"] not in (None, "posting"):
                continue
            s = suggest(i["account_no"], i["name"], i["nature"], i["income_balance"], i["subcategory"], available)
            if s is None:
                skipped += 1
                continue
            self.db.add(FrAccountMapping(organisation_id=self.org, account_no=i["account_no"], line_code=s.line_code,
                                         status="suggested", confidence=s.confidence, reason=s.reason[:300],
                                         updated_by=self.ctx.actor.user_id))
            created += 1
            by_conf[s.confidence] = by_conf.get(s.confidence, 0) + 1
        self.audit.record("financial_reporting.mappings_suggested", actor=self.ctx.actor, organisation_id=self.org,
                          entity_type="fr_account_mapping", entity_id=None,
                          details={"created": created, "no_suggestion": skipped, "by_confidence": by_conf})
        self.db.commit()
        return {"created": created, "no_suggestion": skipped, "by_confidence": by_conf}

    def save(self, account_no: str, line_code: str, effective_from: date | None, effective_to: date | None,
             mapping_id: uuid.UUID | None = None) -> dict:
        account_no = account_no.strip()
        if not account_no or len(account_no) > 40:
            raise ValidationFailed("Enter an account number of up to 40 characters")
        template, version = current_template(self.db, self.org)
        lines = line_index(template)
        code = line_code.strip().upper()
        if code not in lines or lines[code]["kind"] != "line":
            raise ValidationFailed(f"{code} is not a line accounts can be mapped to in template {version}")
        if effective_from and effective_to and effective_from > effective_to:
            raise ValidationFailed("Effective from is after effective to")
        row = self._get(mapping_id) if mapping_id else None
        if row is not None and row.account_no != account_no:
            raise ValidationFailed("A mapping cannot be moved to another account; create a new one")
        others = [r for r in self.db.scalars(select(FrAccountMapping).where(
            FrAccountMapping.organisation_id == self.org, FrAccountMapping.account_no == account_no))
            if row is None or r.id != row.id]
        s1, e1 = effective_from or FAR_PAST, effective_to or FAR_FUTURE
        for o in others:
            s2, e2 = o.effective_from or FAR_PAST, o.effective_to or FAR_FUTURE
            if s1 <= e2 and s2 <= e1:
                raise ValidationFailed(f"Account {account_no} already maps to {o.line_code} for an overlapping period "
                                       f"({_span(o)}). Set effective dates so the periods do not overlap.")
        before = out(row) if row else None
        if row is None:
            row = FrAccountMapping(organisation_id=self.org, account_no=account_no)
            self.db.add(row)
        row.line_code, row.effective_from, row.effective_to = code, effective_from, effective_to
        row.status, row.confidence, row.reason = "confirmed", None, "Set by a person"
        row.updated_by = self.ctx.actor.user_id
        self.db.flush()
        self.audit.record("financial_reporting.mapping_saved", actor=self.ctx.actor, organisation_id=self.org,
                          entity_type="fr_account_mapping", entity_id=row.id,
                          details={"account_no": account_no, "before": before, "after": out(row)})
        self.db.commit()
        return out(row, lines)

    def confirm(self, ids: list[uuid.UUID]) -> dict:
        rows = list(self.db.scalars(select(FrAccountMapping).where(FrAccountMapping.organisation_id == self.org,
                                                                    FrAccountMapping.id.in_(ids))))
        if len(rows) != len(set(ids)):
            raise NotFound("One or more mappings were not found")
        template, version = current_template(self.db, self.org)
        lines = line_index(template)
        bad = [r.account_no for r in rows if r.line_code not in lines or lines[r.line_code]["kind"] != "line"]
        if bad:
            raise ValidationFailed(f"These mappings point to lines that are not in template {version}: "
                                   f"{', '.join(bad)}. Change them instead.")
        changed = [r for r in rows if r.status != "confirmed"]
        for r in changed:
            r.status, r.updated_by = "confirmed", self.ctx.actor.user_id
        self.audit.record("financial_reporting.mappings_confirmed", actor=self.ctx.actor, organisation_id=self.org,
                          entity_type="fr_account_mapping", entity_id=None,
                          details={"accounts": [{"account_no": r.account_no, "line_code": r.line_code} for r in
                                                changed]})
        self.db.commit()
        return {"confirmed": len(changed)}

    def delete(self, mapping_id: uuid.UUID) -> None:
        row = self._get(mapping_id)
        before = out(row)
        self.db.delete(row)
        self.audit.record("financial_reporting.mapping_deleted", actor=self.ctx.actor, organisation_id=self.org,
                          entity_type="fr_account_mapping", entity_id=mapping_id, details={"before": before})
        self.db.commit()

    def export_csv(self) -> bytes:
        template, _ = current_template(self.db, self.org)
        lines = line_index(template)
        names = dict(self.db.execute(select(FrAccount.account_no, FrAccount.name).where(
            FrAccount.organisation_id == self.org)).all())
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Account No.", "Line Code", "Effective From", "Effective To", "Account Name", "Line Label",
                    "Status"])
        for r in self.db.scalars(select(FrAccountMapping).where(FrAccountMapping.organisation_id == self.org)
                                 .order_by(FrAccountMapping.account_no, FrAccountMapping.effective_from.nulls_first())):
            w.writerow([safe_text(r.account_no), r.line_code, r.effective_from or "", r.effective_to or "",
                        safe_text(names.get(r.account_no) or ""), safe_text(lines.get(r.line_code, {}).get("label")
                                                                             or ""), r.status])
        return buf.getvalue().encode("utf-8-sig")

    def _get(self, mapping_id: uuid.UUID) -> FrAccountMapping:
        r = self.db.scalars(select(FrAccountMapping).where(FrAccountMapping.id == mapping_id,
                                                           FrAccountMapping.organisation_id == self.org)).first()
        if r is None:
            raise NotFound("Mapping not found")
        return r


def _span(r: FrAccountMapping) -> str:
    return f"{r.effective_from or 'always'} to {r.effective_to or 'open-ended'}"


def _sort_key(no: str):
    return (0, int(no), no) if no.isdigit() else (1, 0, no)


