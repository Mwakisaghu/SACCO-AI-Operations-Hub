"""Downloadable import templates (Excel and CSV), built from a target schema's template columns and notes."""

import csv
import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from app.platform.ingestion.parsing import neutralise_for_spreadsheet
from app.platform.ingestion.schemas import get_schema


def xlsx_template(schema_code: str) -> bytes:
    schema = get_schema(schema_code)
    wb = Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.append(list(schema.template_columns))
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="0F5132")
    for i, col in enumerate(schema.template_columns, start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = max(14, len(col) + 4)
    ws.freeze_panes = "A2"
    info = wb.create_sheet("Instructions")
    info.column_dimensions["A"].width = 110
    info.append([f"{schema.name} import template - SACCO AI Operations Hub"])
    info["A1"].font = Font(bold=True, size=13)
    info.append([""])
    for note in schema.template_notes:
        info.append([neutralise_for_spreadsheet(note)])
    info.append([""])
    info.append(["Enter one record per row on the 'Data' sheet. Do not add totals or blank rows between data."])
    info.append(["This template contains no formulas or macros."])
    for row in info.iter_rows():
        for c in row:
            c.alignment = Alignment(wrap_text=True)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def csv_template(schema_code: str) -> bytes:
    schema = get_schema(schema_code)
    out = io.StringIO()
    csv.writer(out).writerow(schema.template_columns)
    return out.getvalue().encode("utf-8-sig")
