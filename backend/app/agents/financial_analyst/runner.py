"""The Claude agent loop (D-114).

Claude receives the global instructions, the selected skills and the output contract as the system prompt, the
request and the facts as the first message, and these tools:

- read-only data tools (list_available_data, get_dataset_balances, get_account_history, get_gl_entries,
  get_loan_portfolio, get_upload_rows), executed by the Financial Data Provider; each call is recorded;
- `submit_analysis`, whose input is the structured result.

When a result is submitted it is validated (schema) and checked (checks.py). If errors are found, they are
returned to Claude once as the tool result, and Claude resubmits the complete result. The number of data tool
calls is capped (FINANCIAL_ANALYST_MAX_TOOL_CALLS); once reached, Claude is required to submit.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field

from pydantic import ValidationError

from app.agents.financial_analyst.checks import check_result
from app.agents.financial_analyst.data_provider import FinancialDataProvider
from app.agents.financial_analyst.schema import AnalysisResult
from app.core.errors import DomainError
from app.platform.ai.guardrails import inline_schema
from app.platform.ai.provider import AIUnavailable, ToolDef

SUBMIT = "submit_analysis"
MAX_TOOL_RESULT_CHARS = 60_000


def tool_defs() -> list[ToolDef]:
    s = {"type": "string"}
    return [
        ToolDef("list_available_data", "List the imported datasets (actuals and budgets with periods), loan portfolios, "
                                       "fixed asset registers and uploaded files.", {"type": "object", "properties": {}}),
        ToolDef("get_dataset_balances", "Account balances (opening, debit, credit, closing; debit-positive) of one "
                                        "dataset, optionally only accounts starting with a prefix.",
                {"type": "object", "properties": {"dataset_id": s, "account_prefix": s}, "required": ["dataset_id"]}),
        ToolDef("get_account_history", "Closing balance and movement of up to 30 accounts across the imported actual "
                                       "periods (oldest first).",
                {"type": "object", "properties": {"account_nos": {"type": "array", "items": s, "maxItems": 30},
                                                  "periods": {"type": "integer", "minimum": 1, "maximum": 24}},
                 "required": ["account_nos"]}),
        ToolDef("get_gl_entries", "General ledger entries of a dataset imported from G/L entries (in-period), filtered "
                                  "by account, account prefix or description text; at most 500 rows, with totals.",
                {"type": "object", "properties": {"dataset_id": s, "account_no": s, "account_prefix": s, "search": s,
                                                  "limit": {"type": "integer", "minimum": 1, "maximum": 500}},
                 "required": ["dataset_id"]}),
        ToolDef("get_loan_portfolio", "Aggregated loan portfolio (by classification, arrears band, product, branch). "
                                      "Without portfolio_id: the latest.",
                {"type": "object", "properties": {"portfolio_id": s}}),
        ToolDef("get_upload_rows", "Rows of an uploaded file (offset, up to 500 rows).",
                {"type": "object", "properties": {"upload_id": s, "offset": {"type": "integer", "minimum": 0},
                                                  "limit": {"type": "integer", "minimum": 1, "maximum": 500}},
                 "required": ["upload_id"]}),
        ToolDef(SUBMIT, "Submit the complete analysis result. Call once, at the end (again only if checks are returned).",
                inline_schema(AnalysisResult)),
    ]


TOOL_LABELS = {
    "list_available_data": "Listing the available data",
    "get_dataset_balances": "Reading dataset balances",
    "get_account_history": "Reading account history",
    "get_gl_entries": "Reading general ledger entries",
    "get_loan_portfolio": "Reading the loan portfolio",
    "get_upload_rows": "Reading an uploaded file",
}


@dataclass
class Outcome:
    result: dict
    checks: list[dict]
    revised: bool
    tool_calls: list[dict] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    model: str | None = None


class AnalysisFailed(Exception):
    def __init__(self, message: str, usage: tuple[int, int] = (0, 0), tool_calls: list | None = None):
        super().__init__(message)
        self.message, self.usage, self.tool_calls = message, usage, tool_calls or []


def _dump(obj) -> str:
    text = json.dumps(obj, default=str, ensure_ascii=False, separators=(",", ":"))
    if len(text) > MAX_TOOL_RESULT_CHARS:
        text = text[:MAX_TOOL_RESULT_CHARS] + ' ..."(truncated: narrow the request)"'
    return text


class ClaudeAnalyst:
    def __init__(self, provider, data: FinancialDataProvider, *, max_tool_calls: int, max_tokens: int,
                 on_event: Callable[[str, str], None] | None = None):
        self.provider, self.data = provider, data
        self.max_tool_calls, self.max_tokens = max_tool_calls, max_tokens
        self.on_event = on_event or (lambda stage, message: None)

    def _execute(self, name: str, args: dict):
        d = self.data
        if name == "list_available_data":
            return d.tool_list_data()
        if name == "get_dataset_balances":
            return d.tool_dataset_balances(args.get("dataset_id"), args.get("account_prefix"))
        if name == "get_account_history":
            return d.tool_account_history(list(args.get("account_nos") or []), args.get("periods") or 12)
        if name == "get_gl_entries":
            return d.tool_gl_entries(args.get("dataset_id"), args.get("account_no"), args.get("account_prefix"),
                                     args.get("search"), args.get("limit") or 200)
        if name == "get_loan_portfolio":
            return d.tool_loan_portfolio(args.get("portfolio_id"))
        if name == "get_upload_rows":
            return d.tool_upload_rows(args.get("upload_id"), args.get("offset") or 0, args.get("limit") or 200)
        raise DomainError(f"Unknown tool {name}")

    def run(self, *, system: str, user_message: str, facts: dict, required_outputs: set[str]) -> Outcome:
        if not hasattr(self.provider, "converse"):
            raise AIUnavailable("The configured AI provider does not support tool use.")
        tools = tool_defs()
        messages: list = [{"role": "user", "content": user_message}]
        calls: list[dict] = []
        tin = tout = 0
        model = None
        revised = False
        nudges = invalid = 0
        for _ in range(self.max_tool_calls + 8):
            force = SUBMIT if len(calls) >= self.max_tool_calls else None
            turn = self.provider.converse(system, messages, tools, self.max_tokens, force_tool=force)
            tin += turn.input_tokens or 0
            tout += turn.output_tokens or 0
            model = turn.model or model
            messages.append({"role": "assistant", "content": turn.content})
            if not turn.tool_uses:
                nudges += 1
                if nudges > 2:
                    raise AnalysisFailed("Claude did not submit a result.", (tin, tout), calls)
                messages.append({"role": "user", "content": "Submit the complete result with submit_analysis now."})
                continue
            results, submitted = [], None
            for use in turn.tool_uses:
                if use.name == SUBMIT:
                    try:
                        submitted = (use, AnalysisResult.model_validate(use.input).model_dump(mode="json"))
                    except ValidationError as exc:
                        invalid += 1
                        if invalid > 2:
                            raise AnalysisFailed("Claude's result did not have the expected structure.", (tin, tout),
                                                 calls) from exc
                        problems = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}"
                                             for e in exc.errors()[:15])
                        results.append({"type": "tool_result", "tool_use_id": use.id, "is_error": True,
                                        "content": f"The result does not match the schema: {problems}. "
                                                   "Correct it and call submit_analysis again."})
                    continue
                if len(calls) >= self.max_tool_calls:
                    results.append({"type": "tool_result", "tool_use_id": use.id, "is_error": True,
                                    "content": "The data tool limit for this analysis is reached. Submit the result "
                                               "with the data you have and state the limitation."})
                    continue
                self.on_event("analyse", TOOL_LABELS.get(use.name, use.name))
                record = {"name": use.name, "input": use.input}
                try:
                    out = self._execute(use.name, use.input or {})
                    record["ok"] = True
                    record["rows"] = len(out.get("rows", [])) if isinstance(out, dict) else None
                    results.append({"type": "tool_result", "tool_use_id": use.id, "content": _dump(out)})
                except DomainError as exc:
                    record["ok"], record["error"] = False, exc.message
                    results.append({"type": "tool_result", "tool_use_id": use.id, "is_error": True,
                                    "content": exc.message})
                calls.append(record)
            if submitted:
                use, result = submitted
                self.on_event("check", "Checking arithmetic, statement links and completeness")
                findings = check_result(result, facts, required_outputs)
                errors = [f for f in findings if f["severity"] == "error"]
                if errors and not revised:
                    revised = True
                    self.on_event("revise", f"Claude is correcting {len(errors)} issue(s) found by the checks")
                    listing = "\n".join(f"- [{f['code']}] {f['where']}: {f['message']}" for f in errors[:40])
                    results.append({"type": "tool_result", "tool_use_id": use.id, "is_error": True,
                                    "content": "The integrity checks found these problems:\n" + listing +
                                               "\nCorrect the analysis and call submit_analysis again with the "
                                               "complete result. If a figure cannot be made consistent, explain why "
                                               "in limitations."})
                    messages.append({"role": "user", "content": results})
                    continue
                return Outcome(result=result, checks=findings, revised=revised, tool_calls=calls, input_tokens=tin,
                               output_tokens=tout, model=model)
            messages.append({"role": "user", "content": results})
        raise AnalysisFailed("Claude did not finish within the allowed number of steps.", (tin, tout), calls)
