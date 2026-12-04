"""Validation report assembly.

A report lists every check that ran with its outcome: error, warning or passed.
Row-level issues are aggregated per check; whole-file checks come from the
agent. A batch is *blocking* (cannot be accepted) when any check is an error or
any row was rejected, so an incomplete or incorrectly extracted file is never
accepted silently.
"""

from collections import defaultdict

from app.platform.ingestion.mapping import ParsedRow

GENERIC_CHECKS: tuple[tuple[str, str], ...] = (
    ("required_fields", "Required fields present"),
    ("dates", "Dates valid"),
    ("amounts", "Amount formats valid"),
    ("direction", "Debit/credit direction consistent"),
    ("incomplete_rows", "No incomplete transaction rows"),
    ("duplicates", "No duplicate source rows"),
    ("formula_text", "No formula-like text"),
)

MAX_ROWS_LISTED = 50


def check(check: str, title: str, level: str, message: str, rows: list[int] | None = None) -> dict:
    rows = rows or []
    return {"check": check, "title": title, "level": level, "message": message,
            "count": len(rows), "rows": rows[:MAX_ROWS_LISTED]}


def build_report(rows: list[ParsedRow], row_checks: tuple[tuple[str, str], ...], batch_checks: list[dict]) -> dict:
    by_check: dict[str, list[tuple[ParsedRow, dict]]] = defaultdict(list)
    for r in rows:
        for issue in r.issues:
            by_check[issue["check"]].append((r, issue))

    checks: list[dict] = []
    titles = dict(GENERIC_CHECKS + row_checks)
    for code, title in titles.items():
        hits = by_check.pop(code, [])
        checks.append(_row_check(code, title, hits))
    for code, hits in by_check.items():  # issues raised under checks not declared up front
        checks.append(_row_check(code, code.replace("_", " ").capitalize(), hits))
    checks.extend(batch_checks)

    statuses = [r.status for r in rows]
    summary = {
        "total_rows": len(rows),
        "valid": statuses.count("valid"),
        "warning": statuses.count("warning"),
        "rejected": statuses.count("rejected"),
        "skipped": statuses.count("skipped"),
    }
    errors = [c for c in checks if c["level"] == "error"]
    warnings = [c for c in checks if c["level"] == "warning"]
    return {
        "checks": sorted(checks, key=lambda c: {"error": 0, "warning": 1, "info": 2, "passed": 3}[c["level"]]),
        "summary": summary,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "blocking": bool(errors) or summary["rejected"] > 0,
    }


def _row_check(code: str, title: str, hits: list[tuple[ParsedRow, dict]]) -> dict:
    if not hits:
        return check(code, title, "passed", "No issues found")
    level = "error" if any(i["level"] == "error" for _, i in hits) else "warning"
    rows = sorted({r.row_number for r, _ in hits})
    first = hits[0][1]["message"]
    msg = f"{len(rows)} row(s) affected. First: row {hits[0][0].row_number}: {first}"
    return check(code, title, level, msg, rows)
