"""Generate, list and download financial reports for a run. Each generation is a new stored file with a
checksum (deliverables framework); nothing is ever overwritten or posted anywhere."""

from __future__ import annotations

import calendar
import uuid

from sqlalchemy.orm import Session

from app.agents.financial_reporting.models import FrRun
from app.agents.financial_reporting.reports.data import AGENT, SUBJECT, build_pack, state_fingerprint
from app.agents.financial_reporting.reports.pdf import KINDS as PDF_KINDS
from app.agents.financial_reporting.reports.pdf import build_pdf
from app.agents.financial_reporting.reports.workbook import build_workbook
from app.agents.financial_reporting.services.runs import RunService
from app.core.errors import NotFound
from app.platform.deliverables import DeliverableService
from app.platform.exports import file_part
from app.platform.models import GeneratedReport
from app.platform.services.context import OrgContext

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
KINDS = {"workbook": "Excel financial reporting pack (all statements, schedules and reports)",
         **{f"{k}_pdf": f"PDF {v.lower()}" for k, v in PDF_KINDS.items()}}
PREFIX = {"workbook": "Financial_Reporting_Pack", "statements_pdf": "Financial_Statements",
          "trial_balance_pdf": "Trial_Balance", "schedules_pdf": "Supporting_Schedules",
          "variance_pdf": "Variance_Analysis", "validation_pdf": "Validation_Report",
          "commentary_pdf": "Management_Commentary", "pack_pdf": "Financial_Reporting_Pack"}


def period_part(start, end) -> str:
    if start.day == 1 and start.year == end.year and start.month == end.month \
            and end.day == calendar.monthrange(end.year, end.month)[1]:
        return f"{start:%Y-%m}"
    return f"{start:%Y%m%d}-{end:%Y%m%d}"


class FinancialReportService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx
        self.files = DeliverableService(db, ctx)

    def generate(self, run_id: uuid.UUID, kind: str) -> GeneratedReport:
        if kind not in KINDS:
            raise NotFound("Unknown report")
        pack = build_pack(self.db, self.ctx, run_id)
        if kind == "workbook":
            content, ext, ctype = build_workbook(pack), "xlsx", XLSX
        else:
            content, ext, ctype = build_pdf(pack, kind.removesuffix("_pdf")), "pdf", "application/pdf"
        h = pack.header
        parts = ["SACCO", PREFIX[kind], file_part(h["organisation_code"]), period_part(h["period_start"],
                                                                                      h["period_end"]),
                 f"Run{h['run_number']}"]
        if pack.preliminary:
            parts.append("PRELIMINARY")
        name = "_".join(parts) + f".{ext}"
        summary = {"status": pack.run.status, "exceptions": pack.run.exception_counts,
                   "total_assets": pack.results["summary"].get("total_assets"),
                   "net_surplus": pack.results["summary"].get("net_surplus"),
                   "commentary_sections": len(pack.commentary),
                   "ai_commentary": any(c["origin"] in ("ai", "ai_edited") for c in pack.commentary)}
        row = self.files.store(agent_code=AGENT, subject_type=SUBJECT, subject_id=pack.run.id, kind=kind,
                               file_name=name, content_type=ctype, extension=ext, data=content,
                               parameters={"run_number": pack.run.run_number}, summary=summary,
                               source_fingerprint=pack.fingerprint)
        self.db.commit()
        return row

    def history(self, run_id: uuid.UUID | None = None, limit: int = 200) -> list[dict]:
        ids = [RunService(self.db, self.ctx).get(run_id).id] if run_id else None
        rows = self.files.list(agent_code=AGENT, subject_type=SUBJECT, subject_ids=ids, limit=limit)
        names = self.files.user_names(rows)
        current: dict[uuid.UUID, str] = {}
        out = []
        for r in rows:
            if r.subject_id not in current:
                run = self.db.get(FrRun, r.subject_id)
                current[r.subject_id] = state_fingerprint(self.db, run) if run else ""
            out.append(self.out(r, names, out_of_date=r.source_fingerprint != current[r.subject_id]))
        return out

    def out(self, r: GeneratedReport, names: dict | None = None, out_of_date: bool = False) -> dict:
        names = names if names is not None else self.files.user_names([r])
        return {"id": str(r.id), "kind": r.kind, "kind_label": KINDS.get(r.kind, r.kind), "file_name": r.file_name,
                "content_type": r.content_type, "size_bytes": r.size_bytes, "sha256": r.sha256,
                "run_id": str(r.subject_id), "summary": r.summary, "parameters": r.parameters,
                "created_at": r.created_at.isoformat(), "created_by": names.get(r.created_by),
                "out_of_date": out_of_date}

    def download(self, report_id: uuid.UUID):
        return self.files.download(report_id, AGENT)
