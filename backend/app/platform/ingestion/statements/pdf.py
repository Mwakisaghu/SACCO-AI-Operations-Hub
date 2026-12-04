"""PDF statements: selectable text via pdfplumber; scanned pages via the OCR provider."""

import io

import pdfplumber

from app.core.config import get_settings
from app.core.errors import ValidationFailed
from app.platform.ingestion.readers import RawTable
from app.platform.ingestion.statements.layout import build_table
from app.platform.ingestion.statements.model import StatementMeta
from app.platform.ingestion.statements.ocr import Word, get_ocr_provider

MIN_TEXT_CHARS = 25  # fewer selectable characters than this on a page = treat the page as scanned


def parse_pdf(data: bytes, alias_kinds: dict[str, str]) -> RawTable:
    s = get_settings()
    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001 - encrypted or corrupt
        msg = "password-protected" if "password" in str(exc).lower() or "encrypt" in str(exc).lower() else "corrupt"
        raise ValidationFailed(f"The PDF could not be opened (it may be {msg}). Download an unprotected copy "
                               "from the bank and upload it again.") from exc
    pages: list[list[Word]] = []
    ocr_pages: list[int] = []
    text_sample = ""
    provider = None
    try:
        if len(pdf.pages) > s.max_pdf_pages:
            raise ValidationFailed(f"The PDF has {len(pdf.pages)} pages; the limit is {s.max_pdf_pages}")
        for i, page in enumerate(pdf.pages):
            words = page.extract_words(x_tolerance=1.5, y_tolerance=2, keep_blank_chars=False)
            chars = sum(len(w["text"]) for w in words)
            if chars < MIN_TEXT_CHARS:
                provider = provider or get_ocr_provider()
                ocr_words = provider.recognise_page(data, i)
                pages.append(ocr_words)
                ocr_pages.append(i + 1)
                if i == 0:
                    text_sample = " ".join(w.text for w in ocr_words[:400])
            else:
                pages.append([Word(w["text"], float(w["x0"]), float(w["x1"]), float(w["top"]), float(w["bottom"]))
                              for w in words])
                if i == 0:
                    text_sample = page.extract_text() or ""
    finally:
        pdf.close()
    if not any(pages):
        raise ValidationFailed("No text could be read from this PDF")
    table, layout_meta = build_table(pages, alias_kinds)
    meta = StatementMeta(source_format="pdf", text_sample=text_sample[:4000])
    meta.extraction = {"method": "ocr" if ocr_pages and len(ocr_pages) == len(pages) else
                       "pdf_text+ocr" if ocr_pages else "pdf_text",
                       "ocr_pages": ocr_pages, "ocr_provider": provider.name if provider else None, **layout_meta}
    if ocr_pages:
        meta.warnings.append(f"{len(ocr_pages)} page(s) were read by OCR ({provider.name}). OCR can misread "
                             "characters; the balance checks must pass before the statement can be accepted.")
    if layout_meta.get("ignored_lines"):
        n = len(layout_meta["ignored_lines"])
        meta.warnings.append(f"{n} text line(s) outside the transaction table (page headers, footers, notes) were "
                             "not imported; they are listed in the extraction details")
    table.meta = meta.as_dict()
    return table
