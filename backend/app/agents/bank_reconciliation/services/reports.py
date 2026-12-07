"""Generate, list and download reconciliation reports (Phase 7).

Every generation builds the file from the current data, stores it through the deliverables framework
(checksum, audit) and never overwrites an earlier file.
"""

from __future__ import annotations

import uuid
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.bank_reconciliation.models import BankAccount, Reconciliation
from app.agents.bank_reconciliation.reports import journal as jr
from app.agents.bank_reconciliation.reports.data import (
    AGENT,
    SUBJECT,
    build_report_data,
    state_fingerprint,
)
from app.agents.bank_reconciliation.reports.naming import report_file_name
from app.agents.bank_reconciliation.reports.pdf import exception_pdf, statement_pdf
from app.agents.bank_reconciliation.reports.workbook import build_workbook
from app.agents.bank_reconciliation.services.financial import FinancialService
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.platform.deliverables import DeliverableService
from app.platform.models import GeneratedReport, Organisation
from app.platform.services.context import OrgContext

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
KINDS = {
    "reconciliation_workbook": "Excel reconciliation workbook",
    "reconciliation_statement_pdf": "PDF reconciliation statement",
    "exception_report_pdf": "PDF exception report",
    "bc_general_journal": "Business Central general journal",
}


class ReportService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx
        self.files = DeliverableService(db, ctx)

    def _rec(self, rec_id) -> Reconciliation:
        return FinancialService(self.db, self.ctx)._rec(rec_id)

    def generate(self, rec_id: uuid.UUID, kind: str, *, include_ai_commentary: bool = True,
                 journal: jr.JournalOptions | None = None) -> GeneratedReport:
        if kind not in KINDS:
            raise NotFound("Unknown report")
        rec = self._rec(rec_id)
        if kind == "bc_general_journal":
            return self._journal(rec, journal)
        data = build_report_data(self.db, self.ctx, rec.id, include_ai_commentary=include_ai_commentary)
        if kind == "reconciliation_workbook":
            content, ext, ctype = build_workbook(data), "xlsx", XLSX
            name = report_file_name("SACCO_Bank_Reconciliation", data, ext)
        elif kind == "reconciliation_statement_pdf":
            content, ext, ctype = statement_pdf(data), "pdf", "application/pdf"
            name = report_file_name("SACCO_Bank_Reconciliation_Statement", data, ext)
        else:
            content, ext, ctype = exception_pdf(data), "pdf", "application/pdf"
            name = report_file_name("SACCO_Exception_Report", data, ext)
        summary = {"status": rec.status, "balanced": data.calc.get("balanced"),
                   "difference": data.calc.get("difference"),
                   "open_items": sum(1 for e in data.exceptions if e["status"] == "open"),
                   "matched": len(data.matched), "ai_commentary_included": bool(data.ai_commentary)}
        row = self.files.store(agent_code=AGENT, subject_type=SUBJECT, subject_id=rec.id, kind=kind, file_name=name,
                               content_type=ctype, extension=ext, data=content,
                               parameters={"include_ai_commentary": include_ai_commentary,
                                           "run_id": data.header["run_id"]},
                               summary=summary, source_fingerprint=data.fingerprint)
        self.db.commit()
        return row

    def _journal(self, rec: Reconciliation, opts: jr.JournalOptions | None) -> GeneratedReport:
        if rec.status != "completed":
            raise Conflict("Mark the reconciliation complete first. Business Central journal lines are only "
                           "produced from a completed reconciliation.")
        if opts is None:
            raise ValidationFailed("Journal options are required.")
        errors = jr.validate_options(opts)
        if errors:
            raise ValidationFailed(" ".join(errors))
        data = build_report_data(self.db, self.ctx, rec.id, include_ai_commentary=False)
        lines, summary = jr.build_lines(data, opts)
        if not lines:
            raise ValidationFailed("No accepted adjustments in this reconciliation need a cashbook entry (bank "
                                   "charges, direct debits, direct credits or cashbook corrections).")
        earlier = defaultdict(list)
        for r in self.files.list(agent_code=AGENT, subject_type=SUBJECT, subject_ids=[rec.id],
                                 kind="bc_general_journal"):
            for aid in r.summary.get("adjustment_ids", []):
                earlier[aid].append(r)
        repeated = [aid for aid in summary["adjustment_ids"] if aid in earlier]
        if repeated:
            last = max((r for aid in repeated for r in earlier[aid]), key=lambda r: r.created_at)
            summary["warnings"].append(
                f"{len(repeated)} of these lines were already exported on {last.created_at:%d %b %Y %H:%M} UTC "
                f"({last.file_name}). Check Business Central before importing again, to avoid posting twice.")
        summary["previously_exported"] = repeated
        base = self.db.get(Organisation, self.ctx.organisation_id).base_currency
        if opts.file_format == "csv":
            content, ext, ctype = jr.to_csv(lines, opts, data, base), "csv", "text/csv"
        else:
            content, ext, ctype = jr.to_xlsx(lines, opts, data, base, summary), "xlsx", XLSX
        name = report_file_name("SACCO_BC_General_Journal", data, ext)
        params = {"bc_bank_account_no": opts.bc_bank_account_no, "offset_accounts": opts.offset_accounts,
                  "document_no_prefix": opts.document_no_prefix, "posting_date": opts.posting_date,
                  "columns": list(opts.columns), "template_name": opts.template_name,
                  "batch_name": opts.batch_name, "file_format": opts.file_format,
                  "bank_account_id": str(rec.bank_account_id), "run_id": data.header["run_id"]}
        row = self.files.store(agent_code=AGENT, subject_type=SUBJECT, subject_id=rec.id, kind="bc_general_journal",
                               file_name=name, content_type=ctype, extension=ext, data=content, parameters=params,
                               summary=summary, source_fingerprint=data.fingerprint)
        self.db.commit()
        return row

    def journal_defaults(self, rec_id) -> dict:
        """Prefill: the last journal options used for this bank account, else the cashbook account's codes."""
        rec = self._rec(rec_id)
        fin = FinancialService(self.db, self.ctx)
        recs = [r.id for r in self.db.scalars(select(Reconciliation).where(
            Reconciliation.organisation_id == self.ctx.organisation_id,
            Reconciliation.bank_account_id == rec.bank_account_id))]
        last = self.files.list(agent_code=AGENT, subject_type=SUBJECT, subject_ids=recs, kind="bc_general_journal",
                               limit=1)
        calc = fin.calculation(rec.id)
        lines = sum(c["count"] for c in calc.get("components", []) if c["code"] in jr.JOURNAL_COMPONENTS)
        acct = self.db.get(BankAccount, rec.bank_account_id)
        codes = list(acct.cashbook_account.external_codes or []) if acct.cashbook_account else []
        base = {"bc_bank_account_no": codes[0] if codes else "", "offset_accounts": {k: "" for k in jr.CATEGORIES},
                "document_no_prefix": "BREC", "posting_date": "transaction", "columns": list(jr.DEFAULT_COLUMNS),
                "template_name": "", "batch_name": "", "file_format": "xlsx"}
        if last:
            p = last[0].parameters
            base.update({k: p[k] for k in base if p.get(k) not in (None,)})
            base["offset_accounts"] = {k: (p.get("offset_accounts") or {}).get(k) or "" for k in jr.CATEGORIES}
        return {"defaults": base, "all_columns": list(jr.ALL_COLUMNS), "categories": jr.CATEGORIES,
                "completed": rec.status == "completed", "candidate_lines": lines,
                "from_previous_export": bool(last)}

    def history(self, *, rec_id: uuid.UUID | None = None, bank_account_id: uuid.UUID | None = None,
                kind: str | None = None, limit: int = 100) -> list[dict]:
        q = select(Reconciliation).where(Reconciliation.organisation_id == self.ctx.organisation_id,
                                         Reconciliation.deleted_at.is_(None))
        if rec_id:
            self._rec(rec_id)
            q = q.where(Reconciliation.id == rec_id)
        if bank_account_id:
            q = q.where(Reconciliation.bank_account_id == bank_account_id)
        recs = {r.id: r for r in self.db.scalars(q)}
        rows = self.files.list(agent_code=AGENT, subject_type=SUBJECT, subject_ids=list(recs), kind=kind,
                               limit=limit)
        names = self.files.user_names(rows)
        current: dict = {}
        fin = FinancialService(self.db, self.ctx)
        out = []
        for r in rows:
            rec = recs[r.subject_id]
            if rec.id not in current:
                calc = fin.calculation(rec.id) if rec.current_run_id else {}
                current[rec.id] = state_fingerprint(self.db, rec, calc) if rec.current_run_id else None
            out.append(self.out(r, rec, names, out_of_date=current[rec.id] != r.source_fingerprint))
        return out

    def out(self, r: GeneratedReport, rec: Reconciliation | None = None, names: dict | None = None,
            out_of_date: bool | None = None) -> dict:
        rec = rec or self.db.get(Reconciliation, r.subject_id)
        names = names if names is not None else self.files.user_names([r])
        return {"id": str(r.id), "kind": r.kind, "kind_label": KINDS.get(r.kind, r.kind), "file_name": r.file_name,
                "content_type": r.content_type, "size_bytes": r.size_bytes, "sha256": r.sha256,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "created_by": names.get(r.created_by), "summary": r.summary, "parameters": r.parameters,
                "reconciliation_id": str(rec.id), "period_start": rec.period_start.isoformat(),
                "period_end": rec.period_end.isoformat(), "bank_account_id": str(rec.bank_account_id),
                "out_of_date": out_of_date}

    def download(self, report_id: uuid.UUID) -> tuple[GeneratedReport, bytes]:
        r, data = self.files.download(report_id, AGENT)
        return r, data
