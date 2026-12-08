"""Generate, list and download management reports for an analysis (deliverables framework: each generation is a
new stored file with a checksum; nothing is overwritten or posted anywhere)."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.agents.financial_reporting.analyst.models import FaAnalysis
from app.agents.financial_reporting.analyst.reports.data import AGENT, SUBJECT, build_pack, state_fingerprint
from app.agents.financial_reporting.analyst.reports.pdf import KINDS as PDF_KINDS
from app.agents.financial_reporting.analyst.reports.pdf import NEEDS_FORECAST, build_pdf
from app.agents.financial_reporting.analyst.reports.workbook import build_analysis_workbook, build_model_workbook
from app.agents.financial_reporting.services.reports import period_part
from app.core.errors import NotFound
from app.platform.deliverables import DeliverableService
from app.platform.exports import file_part
from app.platform.models import GeneratedReport
from app.platform.services.context import OrgContext

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
KINDS = {**{f"{k}_pdf": f"PDF {v.lower()}" for k, v in PDF_KINDS.items()},
         "analysis_workbook": "Excel financial analysis workbook",
         "model_workbook": "Excel integrated three-statement financial model"}
PREFIX = {"performance_pdf": "Financial_Performance", "budget_pdf": "Budget_vs_Actual", "cash_flow_pdf": "Cash_Flow",
          "liquidity_pdf": "Liquidity", "forecast_pdf": "Financial_Forecast", "scenario_pdf": "Scenario_Analysis",
          "executive_summary_pdf": "Executive_Summary", "board_pack_pdf": "Board_Pack", "risk_pdf": "Risk_and_Exceptions",
          "analysis_workbook": "Financial_Analysis", "model_workbook": "Three_Statement_Model"}
FORECAST_KINDS = {f"{k}_pdf" for k in NEEDS_FORECAST} | {"model_workbook"}


class AnalystReportService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx
        self.files = DeliverableService(db, ctx)

    def generate(self, analysis_id: uuid.UUID, kind: str, forecast_id: uuid.UUID | None = None) -> GeneratedReport:
        if kind not in KINDS:
            raise NotFound("Unknown report")
        pack = build_pack(self.db, self.ctx, analysis_id, forecast_id, need_forecast=kind in FORECAST_KINDS)
        if kind == "analysis_workbook":
            content, ext, ctype = build_analysis_workbook(pack), "xlsx", XLSX
        elif kind == "model_workbook":
            content, ext, ctype = build_model_workbook(pack), "xlsx", XLSX
        else:
            content, ext, ctype = build_pdf(pack, kind.removesuffix("_pdf")), "pdf", "application/pdf"
        h = pack.header
        parts = ["SACCO", PREFIX[kind], file_part(h["organisation_code"]), period_part(h["period_start"],
                                                                                      h["period_end"]),
                 f"Analysis{h['analysis_number']}"]
        if pack.forecast and (kind in FORECAST_KINDS or kind == "board_pack_pdf"):
            parts.append(f"F{pack.forecast.forecast_number}v{pack.forecast.version}")
        if pack.preliminary:
            parts.append("PRELIMINARY")
        name = "_".join(parts) + f".{ext}"
        summary = {"analysis_number": h["analysis_number"], "run_number": h["run_number"],
                   "forecast": h["forecast"], "observations": len(pack.results.get("observations") or []),
                   "net_surplus": (pack.results["figures"].get("net_surplus") or {}).get("current"),
                   "ai_commentary": any(c["origin"] in ("ai", "ai_edited") for c in pack.commentary),
                   "preliminary": pack.preliminary}
        row = self.files.store(agent_code=AGENT, subject_type=SUBJECT, subject_id=pack.analysis.id, kind=kind,
                               file_name=name, content_type=ctype, extension=ext, data=content,
                               parameters={"analysis_number": h["analysis_number"],
                                           "forecast_id": str(pack.forecast.id) if pack.forecast else None},
                               summary=summary, source_fingerprint=pack.fingerprint)
        self.db.commit()
        return row

    def history(self, analysis_id: uuid.UUID | None = None, limit: int = 200) -> list[dict]:
        ids = None
        if analysis_id:
            a = self.db.get(FaAnalysis, analysis_id)
            if a is None or a.organisation_id != self.ctx.organisation_id:
                raise NotFound("Analysis not found")
            ids = [a.id]
        rows = self.files.list(agent_code=AGENT, subject_type=SUBJECT, subject_ids=ids, limit=limit)
        names = self.files.user_names(rows)
        out = []
        for r in rows:
            a = self.db.get(FaAnalysis, r.subject_id)
            fid = (r.parameters or {}).get("forecast_id")
            current = state_fingerprint(self.db, a, uuid.UUID(fid) if fid else None) if a else ""
            out.append(self.out(r, names, out_of_date=r.source_fingerprint != current))
        return out

    def out(self, r: GeneratedReport, names: dict | None = None, out_of_date: bool = False) -> dict:
        names = names if names is not None else self.files.user_names([r])
        return {"id": str(r.id), "kind": r.kind, "kind_label": KINDS.get(r.kind, r.kind), "file_name": r.file_name,
                "content_type": r.content_type, "size_bytes": r.size_bytes, "sha256": r.sha256,
                "analysis_id": str(r.subject_id), "summary": r.summary, "parameters": r.parameters,
                "created_at": r.created_at.isoformat(), "created_by": names.get(r.created_by), "out_of_date": out_of_date}
