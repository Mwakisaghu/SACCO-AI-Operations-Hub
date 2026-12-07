"""Checks applied to every AI answer before anyone sees it (D-065)."""

from __future__ import annotations

import copy

from pydantic import BaseModel

COMMON_RULES = """You assist finance staff at a SACCO (a savings and credit co-operative) in Kenya.
Rules that always apply:
- Use only the data in CONTEXT. Never invent transactions, amounts, dates, references or balances.
- When you mention a transaction, cite its id exactly as given in CONTEXT, in transaction_ids.
- Facts must be directly visible in CONTEXT. Anything else is a hypothesis: say so and give a likelihood.
- Do not calculate new balances or totals that are not in CONTEXT.
- You cannot change data, confirm matches, approve anything or post journals. You may suggest actions
  for a person to take, including preparing a journal line for import into Microsoft Dynamics 365
  Business Central.
- If evidence is missing, say what is missing rather than guessing.
- Be brief and concrete. Use the currency given in CONTEXT.
Answer only by calling the provided tool."""


def inline_schema(model: type[BaseModel]) -> dict:
    """JSON Schema with $defs inlined (simplest shape for tool input schemas)."""
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})

    def resolve(node):
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].split("/")[-1]
                return resolve(copy.deepcopy(defs[name]))
            return {k: resolve(v) for k, v in node.items()}
        if isinstance(node, list):
            return [resolve(v) for v in node]
        return node

    return resolve(schema)


def scrub_ids(answer, allowed: frozenset[str], id_fields: tuple[str, ...]) -> tuple[object, list[str]]:
    """Remove any cited id that was not supplied in the context. Returns (answer, warnings)."""
    dropped: list[str] = []

    def walk(node):
        if isinstance(node, dict):
            out = {}
            for k, v in node.items():
                if k in id_fields and isinstance(v, list):
                    keep = [i for i in v if isinstance(i, str) and i in allowed]
                    dropped.extend(str(i) for i in v if not (isinstance(i, str) and i in allowed))
                    out[k] = keep
                else:
                    out[k] = walk(v)
            return out
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    cleaned = walk(answer)
    warnings = []
    if dropped:
        warnings.append(f"The answer cited {len(dropped)} transaction id(s) that were not in the data supplied; "
                        "they were removed. Treat the related statements with extra care.")
    return cleaned, warnings
