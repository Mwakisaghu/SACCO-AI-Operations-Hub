# Security review (Phase 8, v1.0.0-rc.1)

Scope: backend API, web container, Docker images and Compose, storage, email, AI layer, and the
specification's security requirements (section 7). Method: code review, dependency audits, automated
tests (`tests/test_security.py` and the rest of the suite), and a production-mode Compose run.

## Findings fixed in this phase

| # | Finding | Risk | Fix | Test |
|---|---|---|---|---|
| S1 | Password-reset tokens were in the link's query string (`?token=`), so web-server access logs recorded them | Medium: anyone with log access could reset a password within 30 minutes | Token moved after `#` (never sent to servers); old links still work; nginx access logs omit query strings | `test_reset_link_keeps_the_token_out_of_server_logs`, `test_nginx_headers_apply_to_every_location` |
| S2 | No per-address limit on sign-in and reset requests (only the per-account lockout) | Medium: password spraying across many accounts; reset-email flooding; token guessing | Sliding-window limit per address and endpoint group (`AUTH_RATE_LIMIT_PER_MINUTE`, default 20), HTTP 429 with Retry-After | `test_login_is_rate_limited_per_address`, `test_reset_requests_and_token_guesses_are_rate_limited`; checked through nginx in Compose |
| S3 | The backend image trusted `X-Forwarded-For` from any address | Low to medium where the API is reachable directly: spoofed client addresses in logs and rate limits | `FORWARDED_ALLOW_IPS` environment variable (default `*` for Compose, documented) | `test_images_run_as_non_root_and_trust_configurable_proxies` |
| S4 | nginx security headers were missing on `/assets/` (nginx drops inherited `add_header` in a location that sets its own) | Low | Headers in one snippet included in every location; added HSTS, Permissions-Policy, `base-uri` and `form-action` | Verified with curl against the running container |
| S5 | API responses had no Content-Security-Policy or Permissions-Policy | Low | `default-src 'none'; frame-ancestors 'none'` on API responses; HSTS in production | `test_api_security_headers` |
| S6 | Containers could gain privileges | Low | `no-new-privileges` on every service; `cap_drop: ALL` on the backend, maintenance and web containers; the API port is not published | `test_images_run_as_non_root_and_trust_configurable_proxies`; stack ran healthy this way |
| S7 | "Period end in the future" was checked against the server's date (UTC) | Low (correctness) | Compared with the latest date anywhere in the world (UTC+14) | Existing period tests |

## Controls reviewed and in place

| Requirement (spec section 7) | Control |
|---|---|
| Secure authentication | Short-lived JWT (HS256, algorithm pinned) in memory, plus a rotating httpOnly, SameSite=Strict, Secure refresh cookie scoped to `/api/v1/auth`; server-side session revocation; identical messages for unknown users and wrong passwords |
| Password hashing | bcrypt (12 rounds); minimum length; reset tokens stored only as hashes, single use, 30 minutes |
| Role-based permissions | A named permission is checked on every endpoint; tested with a reduced role (`tests/test_restricted_roles.py`) |
| Organisation isolation | `organisation_id` on every tenant row; cross-tenant access returns 404; tested per feature |
| Upload validation, size and type | Content-based detection (magic bytes, structure), extension agreement, `MAX_UPLOAD_MB`, page and row limits, zip-bomb and XML entity protection |
| Spreadsheet formula injection | Text flagged on import; text starting with `= + - @` (or tab or CR) written as plain text in every workbook and CSV (`platform/exports.py`) |
| No macro execution | Workbooks with VBA projects refused; files are never executed |
| Encryption in transit | HTTPS required in production (`COOKIE_SECURE`, HSTS); SMTP STARTTLS or TLS with certificate checks; Neon and managed databases with `sslmode=require` |
| Encryption at rest | S3 server-side encryption (AES256 or KMS); local files mode 0600; database and volume encryption is the host's or provider's responsibility |
| Secret management | Environment variables only; production refuses the development secret key; `.env` is git-ignored; secrets and tokens redacted in logs |
| Audit logging | Append-only `audit_logs` (database trigger); report generation, downloads and retention purges audited |
| Backup and restore | Commands in DEPLOYMENT.md §6, tested end to end on this release |
| Retention | Source-file purge with dry run and audit (DEPLOYMENT.md §5) |
| No banking credentials | No field collects them; the reset email warns users never to share PINs or one-time codes |
| AI | Off by default; minimised and masked context; read-only context transaction; cited ids checked; amounts checked; prompt-injection rule; no write path |

## Dependency audit (7 December 2026)
- `pip-audit -r requirements.txt`: **no known vulnerabilities**.
- `npm audit` (all packages and runtime only): **0 vulnerabilities**.
- Both audits run in CI on every push.

## Residual risks and recommendations
1. **Database administrators can bypass application controls.** For example, `TRUNCATE` skips the
   row-level immutability triggers on `audit_logs` and `generated_reports`. Restrict database access,
   use a separate migration role in production, and keep off-site backups.
2. **The per-address rate limit lives in each process.** With several API replicas, also limit
   sign-in at the load balancer.
3. **Not yet done:** a penetration test by an independent party, and a review of real bank and
   Business Central files. Both are on the release checklist.
4. **Data protection (Kenya DPA 2019).** Before enabling AI on real member data, confirm the lawful
   basis and the cross-border transfer position, and tell staff not to type personal details into
   notes.
5. **TLS termination is outside the images.** Use TLS 1.2 or later with modern ciphers at the proxy.

## Addendum: Financial Reporting agent (v1.1.0-rc.1)

- Every endpoint checks a `financial_reporting.*` permission and filters by organisation; cross-organisation requests
  return 404 (tested for datasets, drill-down, runs, exceptions, commentary, imports, reports and AI).
- Uploads go through the platform pipeline (size limit, format detection, no macros or formulas executed); text that
  looks like a formula is neutralised in every Excel export (tested).
- Loan portfolio imports never store member names; AI context contains no organisation details, people, member numbers,
  individual loans or file contents.
- Runs and generated reports cannot be changed or deleted (database triggers); every import, mapping change, template
  version, run, review note and commentary edit is in the audit trail.
- No new dependencies; no new environment variables or secrets.

## Addendum: Financial Analyst agent (v1.2.0-rc.1)

| Area | Control |
|---|---|
| API key | Organisation key encrypted at rest (Fernet, key derived from `SECRET_KEY`); write-only endpoint; responses carry only source and last four characters; never logged or audited; validation errors do not echo input; administrators only |
| Data access | No SQL from the model; fixed parameterised queries filtered by organisation inside `SET TRANSACTION READ ONLY` (a write is refused, tested); tool results capped in size |
| Personal data | Loan portfolio aggregated (no loan or member numbers); uploads warned against member personal data; facts stored on the run for audit (same retention as other records) |
| Integrity | Finished runs immutable (trigger); checks on every result; reports labelled AI and marked REVIEW unless all checks pass; downloads checksum-verified |
| Uploads | Platform file detection (bytes decide the format), macro workbooks refused, size limit, formulas not evaluated, values neutralised in exports |
| Cost and availability | Organisation AI switch and monthly token limit apply; tool-call and output-token caps; schedules skip unchanged data by default; retries bounded (two) |
| Isolation | Every query and endpoint scoped to the organisation (tested) |

Residual: Claude's judgement is not independently recalculated (only mechanically checked); review before use.
Rotating `SECRET_KEY` makes the stored key unreadable by design (re-enter it).
| Instructions editing | Administrators only; every save validated and test-loaded; append-only versions with notes, authors and SHA-256; audit entries; per-organisation; shipped files never written; unusable edits fall back to built-in |

## Addendum: Financial Reporting analyst (v1.2.0-rc.1)

- **AI tools are read-only by construction**: each tool call runs in its own `SET TRANSACTION READ ONLY` session; a write attempt fails and is returned to the model as an error (tested). Tool inputs are validated by Pydantic models; organisation scoping is enforced in every tool.
- **No raw records to the model**: tools return validated, aggregated figures; no member numbers, names, individual loans, assets or files. Tool outputs are capped (60,000 characters per call) and calls are limited (`AI_MAX_TOOL_CALLS`).
- **Prompt injection**: tool results and stored text are declared data in the system prompt; answers are post-validated (references and amounts against context and tool results); suggested actions are filtered to known report kinds and assumption codes and are only executed by a person.
- **Background analyses** run as the member who saved the schedule (or who accepted the data); if that member is no longer active the analysis is not run and the reason is logged.
- **Immutability**: `fa_analyses` and `fa_forecasts` refuse updates and deletes (triggers); every analysis, forecast, schedule change, KPI change, commentary edit, alert and AI call is audited.
- **Spreadsheet injection**: workbook text goes through the shared safe-text writer (tested with a formula in commentary).
- Email alerts contain only observation titles and texts (figures), sent to the organisation's administrators.
