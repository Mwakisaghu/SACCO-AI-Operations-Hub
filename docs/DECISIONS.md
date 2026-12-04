# Technical decisions

| ID | Decision | Why |
|---|---|---|
| D-001 | Monorepo with `backend/` (FastAPI) and `frontend/` (Vite SPA) | One version and one release for both; matches the specified stack |
| D-002 | PostgreSQL for development **and** tests (no SQLite) | JSONB, partial unique indexes, triggers and NUMERIC behaviour must match production; tests run real migrations |
| D-003 | Money as `NUMERIC(20,2)` ↔ `Decimal` ↔ JSON **string** | No binary floats anywhere. The frontend formats amounts by string manipulation |
| D-004 | Dependencies pinned to exact versions (requirements.txt, `--save-exact`) | Reproducible builds; upgrades are deliberate |
| D-005 | Short-lived JWT access token in memory + rotating opaque refresh token in an httpOnly SameSite=Strict cookie + server-side sessions | XSS cannot steal a long-lived token; logout and password changes revoke immediately |
| D-006 | Tenant chosen per request via `X-Organisation-ID`, verified against membership | Users can belong to several SACCOs; one role per organisation |
| D-007 | shadcn/ui components written in-repo (Radix + CVA + Tailwind) instead of the shadcn CLI | The CLI downloads from a remote registry that this environment cannot reach; same API and conventions, so CLI components can replace them later |
| D-008 | Audit log is append-only via a PostgreSQL trigger, not just application convention | Integrity of audit evidence even against application bugs or direct SQL |
| D-009 | Administrators cannot run or approve reconciliations; only Finance Supervisors approve; auditors are read-only | Segregation of duties expected by internal audit and SASRA |
| D-010 | Cross-tenant access returns 404 | Doesn't confirm that another tenant's record exists |
| D-011 | Settings = global defaults + organisation overrides in `system_settings`; every run will snapshot its configuration | Reproducibility of historical reconciliations |
| D-012 | Python 3.12 in the Docker image; development here ran on 3.13 | 3.12 is the specified minimum; code avoids 3.13-only features. Tests pass on 3.13 |
| D-013 | TypeScript 7 (native compiler) | Current maintained release when pinned; `baseUrl` removed per TS 7 rules |
| D-014 | Synthetic emails use `example.org` domains | `.test` is rejected by the email validator as a special-use domain |
| D-015 | Reconciliation KPIs show "—" rather than 0 until the engine exists | A zero difference would wrongly suggest a balanced reconciliation |
| D-016 | Bank-account deletion is a soft delete via `POST …/delete` with a mandatory reason | The reason travels in the body and is recorded in the audit trail |
