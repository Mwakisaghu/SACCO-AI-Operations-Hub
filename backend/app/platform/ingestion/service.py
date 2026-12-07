"""Import workflow shared by all agents: upload -> map -> validate -> accept | discard."""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, Gone, NotFound, ValidationFailed
from app.platform.ingestion.files import detect_file
from app.platform.ingestion.mapping import (
    MappingConfig,
    ParsedRow,
    apply_mapping,
    mapping_problems,
    suggest_mapping,
)
from app.platform.ingestion.profiles import ProfileService
from app.platform.ingestion.readers import RawTable, read_table
from app.platform.ingestion.schemas import TargetSchema, get_schema
from app.platform.ingestion.validation import build_report
from app.platform.models import ImportBatch, ImportProfile, ImportRow, UploadedFile
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext
from app.platform.services.settings_service import SettingsService
from app.platform.storage import get_storage

PREVIEW_ROWS = 15
AUTO_MAP_FORMATS = {"mt940", "camt053", "ofx"}


@dataclass
class BatchView:
    batch: ImportBatch
    file: UploadedFile
    preview: list[list[str]]
    suggested_mapping: dict | None
    profile: ImportProfile | None


class IngestionService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db = db
        self.ctx = ctx
        self.audit = AuditService(db)
        self.profiles = ProfileService(db, ctx)
        self._table_cache: dict = {}

    # -- queries ------------------------------------------------------------------
    def get_batch(self, batch_id: uuid.UUID, agent_code: str, *, lock: bool = False) -> ImportBatch:
        q = select(ImportBatch).where(ImportBatch.id == batch_id, ImportBatch.organisation_id == self.ctx.organisation_id,
                                      ImportBatch.agent_code == agent_code)
        if lock:
            q = q.with_for_update()
        b = self.db.scalars(q).first()
        if b is None:
            raise NotFound("Import not found")
        return b

    def file_for(self, batch: ImportBatch) -> UploadedFile:
        return self.db.get(UploadedFile, batch.uploaded_file_id)

    def list_batches(self, agent_code: str, *, target_schema: str | None = None, status: str | None = None,
                     context_filters: dict[str, str] | None = None, limit: int = 50, offset: int = 0):
        q = select(ImportBatch).where(ImportBatch.organisation_id == self.ctx.organisation_id,
                                      ImportBatch.agent_code == agent_code)
        if target_schema:
            q = q.where(ImportBatch.target_schema == target_schema)
        if status:
            q = q.where(ImportBatch.status == status)
        for k, v in (context_filters or {}).items():
            q = q.where(ImportBatch.context[k].astext == v)
        total = self.db.scalar(select(func.count()).select_from(q.subquery())) or 0
        rows = list(self.db.scalars(q.order_by(ImportBatch.created_at.desc()).limit(limit).offset(offset)))
        return rows, total

    def list_rows(self, batch: ImportBatch, *, status: str | None = None, limit: int = 100, offset: int = 0):
        q = select(ImportRow).where(ImportRow.batch_id == batch.id)
        if status:
            q = q.where(ImportRow.status == status)
        total = self.db.scalar(select(func.count()).select_from(q.subquery())) or 0
        return list(self.db.scalars(q.order_by(ImportRow.row_number).limit(limit).offset(offset))), total

    def view(self, batch: ImportBatch) -> BatchView:
        f = self.file_for(batch)
        table = self._read(batch, f, MappingConfig(**batch.mapping) if batch.mapping else None)
        preview = []
        for _, row in table.data_rows():
            preview.append([_cell(v) for v in row])
            if len(preview) >= PREVIEW_ROWS:
                break
        profile = self.db.get(ImportProfile, batch.profile_id) if batch.profile_id else None
        return BatchView(batch, f, preview, batch.table_meta.get("suggested_mapping"), profile)

    # -- upload -------------------------------------------------------------------
    def upload(self, *, agent_code: str, target_schema: str, filename: str, content_type: str | None, data: bytes,
               context_input: dict, profile_id: uuid.UUID | None = None) -> ImportBatch:
        schema = get_schema(target_schema)
        if schema.agent_code != agent_code:
            raise ValidationFailed("Schema does not belong to this agent")
        detected = detect_file(filename, data)
        context = schema.resolve_context(self.db, self.ctx, context_input) if schema.resolve_context else {}

        sha = hashlib.sha256(data).hexdigest()
        key = get_storage().save(self.ctx.organisation_id, detected.extension, data)
        retention_days = SettingsService(self.db).effective(self.ctx.organisation_id)[
            "retention.source_files_days"]["value"]
        f = UploadedFile(organisation_id=self.ctx.organisation_id, agent_code=agent_code, purpose=target_schema,
                         original_filename=filename[:255], declared_content_type=(content_type or "")[:150] or None,
                         detected_format=detected.format, size_bytes=len(data), sha256=sha, storage_key=key,
                         uploaded_by=self.ctx.actor.user_id,
                         retention_until=datetime.now(UTC) + timedelta(days=int(retention_days)))
        self.db.add(f)
        self.db.flush()
        batch = ImportBatch(organisation_id=self.ctx.organisation_id, agent_code=agent_code,
                            target_schema=target_schema, uploaded_file_id=f.id, status="uploaded",
                            context=context, created_by=self.ctx.actor.user_id, table_meta={})
        self.db.add(batch)
        self.db.flush()
        self.audit.record("import.uploaded", actor=self.ctx.actor, organisation_id=self.ctx.organisation_id,
                          entity_type="import_batch", entity_id=batch.id,
                          details={"file": f.original_filename, "sha256": sha, "size": f.size_bytes,
                                   "format": f.detected_format, "target_schema": target_schema, "context": context})

        table = self._read(batch, f, None)
        suggestion = suggest_mapping(table.headers, schema)
        md = context.get("mapping_defaults") or {}  # e.g. a bank profile's date rules and extra skip patterns
        if md:
            suggestion = suggestion.model_copy(update={
                **{k: v for k, v in md.items() if k in ("day_first", "date_format", "decimal_separator")},
                "skip_row_patterns": list(dict.fromkeys(suggestion.skip_row_patterns + md.get("skip_row_patterns", []))),
            })
        batch.table_meta = {**self._meta(table), "suggested_mapping": suggestion.model_dump()}

        profile = (self.profiles.get(profile_id) if profile_id
                   else self.profiles.find_for_headers(target_schema, table.headers))
        if profile and profile.target_schema != target_schema:
            raise ValidationFailed("That mapping profile is for a different kind of file")
        if profile:
            cfg = MappingConfig(**profile.config)
            if not mapping_problems(cfg, self._read(batch, f, cfg).headers, schema):
                self._run(batch, f, schema, cfg, profile)
            else:
                batch.status = "needs_mapping"
                batch.profile_id = profile.id
        elif f.detected_format in AUTO_MAP_FORMATS and not mapping_problems(suggestion, table.headers, schema):
            # Structured statements (MT940, camt.053, OFX) have fixed fields: no manual mapping needed.
            self._run(batch, f, schema, suggestion, None)
        else:
            batch.status = "needs_mapping"
        self.db.commit()
        return batch

    # -- mapping + validation -------------------------------------------------------
    def apply_mapping(self, batch_id: uuid.UUID, agent_code: str, config: MappingConfig, *,
                      save_as: str | None = None, update_profile_key: uuid.UUID | None = None,
                      note: str | None = None, can_manage_profiles: bool = False) -> ImportBatch:
        batch = self.get_batch(batch_id, agent_code, lock=True)
        if batch.status in ("accepted", "discarded"):
            raise Conflict(f"This import is already {batch.status}")
        schema = get_schema(batch.target_schema)
        f = self.file_for(batch)
        table = self._read(batch, f, config)
        problems = mapping_problems(config, table.headers, schema)
        if problems:
            raise ValidationFailed("The mapping is incomplete: " + "; ".join(problems), details={"problems": problems})
        profile = None
        if save_as or update_profile_key:
            if not can_manage_profiles:
                from app.core.errors import PermissionDenied
                raise PermissionDenied("Saving mapping profiles requires the Mapping Studio permission")
            if update_profile_key:
                profile = self.profiles.new_version(update_profile_key, config=config, headers=table.headers, note=note)
            else:
                profile = self.profiles.create(target_schema=batch.target_schema, name=save_as, headers=table.headers,
                                               config=config, note=note)
        batch.table_meta = {**batch.table_meta, **self._meta(table)}
        self._run(batch, f, schema, config, profile)
        self.db.commit()
        return batch

    def _run(self, batch: ImportBatch, f: UploadedFile, schema: TargetSchema, config: MappingConfig,
             profile: ImportProfile | None) -> None:
        table = self._read(batch, f, config)
        rows: list[ParsedRow] = apply_mapping(table, config, schema)
        batch.mapping = config.model_dump()  # visible to the agent's batch validation
        if schema.normalise_row:
            for r in rows:
                if r.status != "skipped":
                    schema.normalise_row(r, batch.context)
        result = schema.validate_batch(self.db, self.ctx, batch, f, table, rows) if schema.validate_batch else {}
        row_checks = tuple(result.get("row_checks", ()))
        report = build_report(rows, row_checks, result.get("checks", []))

        self.db.execute(delete(ImportRow).where(ImportRow.batch_id == batch.id))
        self.db.add_all([ImportRow(organisation_id=self.ctx.organisation_id, batch_id=batch.id,
                                   row_number=r.row_number, status=r.status, raw=r.raw,
                                   normalised={k: v for k, v in r.normalised.items() if not k.startswith("_")},
                                   issues=r.issues + ([{"level": "info", "check": "skipped", "field": None,
                                                        "message": r.skip_reason}] if r.skip_reason else []))
                         for r in rows])
        batch.mapping = config.model_dump()
        batch.profile_id = profile.id if profile else None
        batch.report = report
        batch.summary = {**report["summary"], **result.get("summary", {})}
        batch.status = "validated"
        self.audit.record("import.validated", actor=self.ctx.actor, organisation_id=self.ctx.organisation_id,
                          entity_type="import_batch", entity_id=batch.id,
                          details={"summary": batch.summary, "errors": report["error_count"],
                                   "warnings": report["warning_count"], "blocking": report["blocking"],
                                   "profile_id": str(batch.profile_id) if batch.profile_id else None})

    # -- accept / discard -------------------------------------------------------------
    def accept(self, batch_id: uuid.UUID, agent_code: str) -> dict:
        batch = self.get_batch(batch_id, agent_code, lock=True)
        if batch.status != "validated":
            raise Conflict(f"Only validated imports can be accepted (this one is {batch.status.replace('_', ' ')})")
        if not batch.report or batch.report.get("blocking"):
            raise ValidationFailed("This import has validation errors or rejected rows and cannot be accepted. "
                                   "Correct the file or mapping and validate again.")
        schema = get_schema(batch.target_schema)
        rows = list(self.db.scalars(select(ImportRow).where(ImportRow.batch_id == batch.id,
                                                             ImportRow.status.in_(("valid", "warning")))
                                    .order_by(ImportRow.row_number)))
        f = self.file_for(batch)
        result = schema.commit(self.db, self.ctx, batch, f, rows) if schema.commit else {}
        batch.status = "accepted"
        batch.accepted_by = self.ctx.actor.user_id
        batch.accepted_at = datetime.now(UTC)
        self.audit.record("import.accepted", actor=self.ctx.actor, organisation_id=self.ctx.organisation_id,
                          entity_type="import_batch", entity_id=batch.id, details={"rows": len(rows), **result})
        self.db.commit()
        return result

    def discard(self, batch_id: uuid.UUID, agent_code: str, reason: str) -> ImportBatch:
        if not reason or len(reason.strip()) < 3:
            raise ValidationFailed("A reason is required to discard an import")
        batch = self.get_batch(batch_id, agent_code, lock=True)
        if batch.status == "accepted":
            raise Conflict("Accepted imports cannot be discarded")
        if batch.status == "discarded":
            raise Conflict("This import is already discarded")
        batch.status = "discarded"
        batch.discarded_by = self.ctx.actor.user_id
        batch.discarded_at = datetime.now(UTC)
        batch.discard_reason = reason.strip()
        self.audit.record("import.discarded", actor=self.ctx.actor, organisation_id=self.ctx.organisation_id,
                          entity_type="import_batch", entity_id=batch.id, reason=reason.strip())
        self.db.commit()
        return batch

    # -- helpers ---------------------------------------------------------------------
    def _read(self, batch: ImportBatch, f: UploadedFile, config: MappingConfig | None) -> RawTable:
        schema = get_schema(batch.target_schema)
        if f.purged_at:
            raise Gone("The original file was deleted after the retention period and cannot be read again.")
        data = get_storage().read(f.storage_key)
        alias_kinds = {a: (schema.field(fn).kind if schema.field(fn) else "text")
                       for a, fn in schema.alias_index.items()}
        cache_key = (f.id, config.sheet_name if config else None, config.header_row if config else None)
        if self._table_cache.get("key") == cache_key:  # PDF/OCR parsing is expensive; reuse within a request
            return self._table_cache["table"]
        table = read_table(data, f.detected_format, known_aliases=set(schema.alias_index),
                           sheet=config.sheet_name if config else None,
                           header_row=config.header_row if config else None,
                           max_rows=get_settings().max_import_rows, alias_kinds=alias_kinds,
                           reader_options=batch.context.get("reader_options"))
        self._table_cache = {"key": cache_key, "table": table}
        return table

    @staticmethod
    def _meta(table: RawTable) -> dict:
        return {"sheet_name": table.sheet_name, "sheet_names": table.sheet_names, "header_row": table.header_row,
                "headers": table.headers, "preamble": table.preamble,
                "data_row_count": max(0, len(table.rows) - table.header_row - 1),
                "statement": {k: v for k, v in table.meta.items() if k != "text_sample"} if table.meta else None}


def _cell(v) -> str:
    from app.platform.ingestion.parsing import to_text

    return to_text(v)
