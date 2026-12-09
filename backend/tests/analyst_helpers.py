"""Helpers for the Financial Analyst tests: a scripted provider standing in for Claude, and result builders.

The scripted provider implements the same `converse` interface as the Anthropic provider. Each script step is
a function (messages, tools, force_tool) -> ToolTurn, so tests can call data tools, submit results computed
from the facts actually sent, and react to check feedback. No network access.
"""

from __future__ import annotations

import json
from decimal import Decimal

from app.platform.ai.provider import AIResponse, AIUnavailable, ToolTurn, ToolUse

BASE = "/api/v1/agents/financial-analyst"


def facts_of(messages: list) -> dict:
    first = messages[0]["content"]
    return json.loads(first.split("closing]; null means not supplied):\n", 1)[1])


def last_tool_results(messages: list) -> list[dict]:
    last = messages[-1]["content"]
    return last if isinstance(last, list) else []


def call(name: str, args: dict, n: int = 1) -> ToolTurn:
    u = ToolUse(f"tu_{name}_{n}", name, args)
    return ToolTurn(content=[{"type": "tool_use", "id": u.id, "name": name, "input": args}], tool_uses=(u,), text="",
                    model="claude-test", input_tokens=1000, output_tokens=200)


class ScriptedProvider:
    name = "scripted"
    model = "claude-test"

    def __init__(self, *steps, fail_with: str | None = None):
        self.steps = list(steps)
        self.calls: list[dict] = []
        self.fail_with = fail_with

    def converse(self, system, messages, tools, max_tokens, force_tool=None):
        self.calls.append({"system": system, "messages": json.loads(json.dumps(messages, default=str)),
                           "tools": [t.name for t in tools], "force_tool": force_tool})
        if self.fail_with:
            raise AIUnavailable(self.fail_with)
        if not self.steps:
            raise AssertionError("The scripted provider ran out of steps")
        return self.steps.pop(0)(messages, tools, force_tool)

    def complete(self, request):
        if self.fail_with:
            raise AIUnavailable(self.fail_with)
        return AIResponse(data={"ok": True}, model=self.model, input_tokens=5, output_tokens=2)


def tb_rows(facts: dict) -> dict[str, list]:
    return {r[0]: r for r in facts["trial_balance"]["rows"]}


def closing(facts: dict, accounts: list[str]) -> float:
    rows = tb_rows(facts)
    return float(sum(Decimal(rows[a][4]) for a in accounts))


def good_result(facts: dict, *, model: bool = False, imbalance: float = 0.0, extra: dict | None = None) -> dict:
    """A result that passes every check, built from the facts sent (cash accounts 1010-1040)."""
    cash_accounts = [a for a in ("1010", "1020", "1030", "1040") if a in tb_rows(facts)]
    cash = closing(facts, cash_accounts)
    r = {
        "title": "Q1 2026 financial performance", "period": facts.get("period", {}).get("label", ""),
        "executive_summary": "The SACCO made a surplus in the quarter. Cash is adequate.",
        "key_metrics": [{"name": "Cash and cash equivalents", "value": cash, "unit": "KES", "basis": "actual",
                         "measure": "closing", "source_accounts": cash_accounts}],
        "sections": [{"key": "performance", "title": "Performance", "narrative": "Income grew.",
                      "tables": [{"title": "Income statement", "basis": "actual", "columns": ["Line", "Q1 2026"],
                                  "rows": [["Interest on loans", 1000.0], ["Net surplus", 400.0]]}],
                      "charts": [{"title": "Income", "type": "bar", "x": ["Q4", "Q1"],
                                  "series": [{"name": "Income", "values": [900.0, 1000.0]}]}]}],
        "ratios": [{"name": "Cost to income", "value": 60.0, "unit": "%", "numerator": 600.0, "denominator": 1000.0,
                    "formula": "operating expenses / operating income"}],
        "recommendations": [{"title": "Keep costs in check", "observation": "Costs rose", "evidence": "Opex 600",
                             "implication": "Lower surplus", "action": "Review admin costs",
                             "uncertainty": "Seasonality", "priority": "medium"}],
        "risks": [{"title": "Liquidity", "description": "Cash fell", "severity": "medium", "evidence": ["Cash 100"]}],
        "limitations": ["Synthetic data."], "data_used": [facts.get("period", {}).get("label", "")],
    }
    if model:
        r["model"] = balanced_model(imbalance)
        r["assumptions"] = [{"key": "loan_growth_pct", "name": "Loan growth", "value": 2.0, "unit": "% per month",
                             "basis": "historical"}]
    if extra:
        r.update(extra)
    return r


def balanced_model(imbalance: float = 0.0) -> dict:
    """Two projected periods, linked: cash flow closing cash = balance sheet cash; assets = liabilities + equity."""
    return {
        "frequency": "monthly", "currency": "KES",
        "periods": [{"label": "Apr 2026", "end": "2026-04-30", "kind": "projected"},
                    {"label": "May 2026", "end": "2026-05-31", "kind": "projected"}],
        "income_statement": [
            {"key": "ii", "label": "Interest income", "values": [100.0, 110.0]},
            {"key": "ie", "label": "Interest expense", "values": [-40.0, -44.0]},
            {"key": "ns", "label": "Net surplus", "kind": "total", "values": [60.0, 66.0]}],
        "financial_position": {
            "assets": [{"key": "cash", "label": "Cash", "values": [560.0, 626.0]},
                       {"key": "loans", "label": "Loans to members", "values": [1000.0, 1000.0]}],
            "liabilities": [{"key": "dep", "label": "Members' deposits", "values": [900.0, 900.0]}],
            "equity": [{"key": "sc", "label": "Share capital", "values": [100.0, 100.0]},
                       {"key": "re", "label": "Retained earnings", "values": [560.0 + imbalance, 626.0]}],
            "total_assets": [1560.0, 1626.0], "total_liabilities": [900.0, 900.0],
            "total_equity": [660.0 + imbalance, 726.0]},
        "cash_flow": {
            "operating": [{"key": "ns", "label": "Net surplus", "values": [60.0, 66.0]}],
            "investing": [], "financing": [],
            "net_operating": [60.0, 66.0], "net_investing": [0.0, 0.0], "net_financing": [0.0, 0.0],
            "net_change": [60.0, 66.0], "opening_cash": [500.0, 560.0], "closing_cash": [560.0, 626.0]},
        "schedules": [{"key": "loans", "title": "Loan portfolio", "lines": [
            {"label": "Closing loans", "values": [1000.0, 1000.0]}]}],
        "links": {"net_surplus": [60.0, 66.0], "cash_balance_sheet": [560.0, 626.0],
                  "retained_earnings": [560.0 + imbalance, 626.0], "dividends": [0.0, 0.0]},
        "scenarios": [{"name": "base", "results": {"closing_cash": 626.0}}],
    }


def submit(builder, n: int = 1):
    """A script step that submits builder(facts)."""
    return lambda messages, tools, force: call("submit_analysis", builder(facts_of(messages)), n)


def tool(name: str, args_builder, n: int = 1):
    return lambda messages, tools, force: call(name, args_builder(facts_of(messages)), n)
