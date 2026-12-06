"""Generic XML statement reader for bank-specific XML layouts that are not camt.053.

The reader finds the repeated "record" element (the element name that repeats most
under one parent and has several leaf children) and turns each record into a row whose
columns are the leaf element (and attribute) names. Columns are then mapped in the
Mapping Studio like any spreadsheet. Nothing about a specific bank's XML schema is
assumed.
"""

from collections import Counter

from defusedxml import ElementTree as ET

from app.core.errors import ValidationFailed
from app.platform.ingestion.readers import RawTable
from app.platform.ingestion.statements.model import StatementMeta


def _ln(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _leaves(el) -> dict[str, str]:
    out = {f"@{_ln(k)}": v for k, v in el.attrib.items()}
    for ch in el:
        if len(ch) == 0:
            out[_ln(ch.tag)] = (ch.text or "").strip()
            for k, v in ch.attrib.items():
                out[f"{_ln(ch.tag)}@{_ln(k)}"] = v
        else:  # one level of nesting, e.g. <Amount><Value>..</Value><Sign>..</Sign></Amount>
            for g in ch:
                if len(g) == 0:
                    out[f"{_ln(ch.tag)} {_ln(g.tag)}"] = (g.text or "").strip()
    return out


def parse_generic_xml(data: bytes) -> RawTable:
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ValidationFailed(f"The XML file is malformed: {exc}") from exc
    except Exception as exc:  # noqa: BLE001 - defusedxml refuses DTDs and entity expansion
        raise ValidationFailed(f"The XML file was rejected for safety reasons: {exc.__class__.__name__}") from exc
    best, best_score = None, 0
    for parent in root.iter():
        counts = Counter(_ln(ch.tag) for ch in parent)
        for name, n in counts.items():
            if n < 2:
                continue
            sample = next(ch for ch in parent if _ln(ch.tag) == name)
            leaf_count = len(_leaves(sample))
            if leaf_count >= 3 and n * leaf_count > best_score:
                best, best_score = (parent, name), n * leaf_count
    if best is None:
        raise ValidationFailed("No repeating transaction records were found in this XML file. If it is an ISO 20022 "
                               "statement it must be camt.053 (BkToCstmrStmt).")
    parent, name = best
    records = [_leaves(ch) for ch in parent if _ln(ch.tag) == name]
    headers: list[str] = []
    for r in records:
        for k in r:
            if k not in headers:
                headers.append(k)
    # Leaf values outside the records (e.g. AccountNumber, OpeningBalance) become preamble lines.
    in_records: set[int] = set()
    for ch in parent:
        if _ln(ch.tag) == name:
            in_records.update(id(x) for x in ch.iter())
    preamble = [f"{_ln(e.tag)}: {e.text.strip()}" for e in root.iter()
                if len(e) == 0 and (e.text or "").strip() and id(e) not in in_records][:25]
    rows = [[p] for p in preamble] + [headers] + [[r.get(h) for h in headers] for r in records]
    meta = StatementMeta(source_format="xml", text_sample="\n".join(preamble)[:4000])
    meta.extraction = {"method": "xml_records", "record_element": name, "records": len(records),
                       "confidence": "medium"}
    return RawTable(sheet_name=None, rows=rows, header_row=len(preamble), headers=headers, meta=meta.as_dict())
