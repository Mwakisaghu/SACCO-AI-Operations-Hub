"""Pluggable OCR providers. Default: local Tesseract (data never leaves the server).

A provider turns one PDF page into positioned words. The same layout engine used for
text PDFs then rebuilds the transaction table, and the same balance proofs verify it.
"""

from dataclasses import dataclass
from typing import Protocol

from app.core.config import get_settings
from app.core.errors import ValidationFailed


@dataclass
class Word:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float
    conf: float | None = None  # 0-100 for OCR words; None for embedded PDF text


class OcrProvider(Protocol):
    name: str

    def recognise_page(self, pdf_bytes: bytes, page_index: int) -> list[Word]: ...


class TesseractProvider:
    name = "tesseract"

    def __init__(self, language: str = "eng", dpi: int = 300, timeout: int = 120):
        self.language, self.dpi, self.timeout = language, dpi, timeout

    def recognise_page(self, pdf_bytes: bytes, page_index: int) -> list[Word]:
        import pypdfium2 as pdfium  # Apache-2.0/BSD (PyMuPDF is AGPL, so it is used only in tests)
        import pytesseract

        doc = pdfium.PdfDocument(pdf_bytes)
        try:
            img = doc[page_index].render(scale=self.dpi / 72.0, grayscale=True).to_pil()
        finally:
            doc.close()
        try:
            d = pytesseract.image_to_data(img, lang=self.language, config="--psm 6",
                                          output_type=pytesseract.Output.DICT, timeout=self.timeout)
        except pytesseract.TesseractNotFoundError as exc:
            raise ValidationFailed("OCR is not available on this server (Tesseract is not installed)") from exc
        except RuntimeError as exc:
            raise ValidationFailed(f"OCR timed out on page {page_index + 1}") from exc
        scale = 72.0 / self.dpi  # pixels -> PDF points, same space as text PDFs
        words = []
        for i, text in enumerate(d["text"]):
            t = (text or "").strip()
            if not t:
                continue
            conf = float(d["conf"][i])
            if conf < 0:
                continue
            x, y, w, h = d["left"][i], d["top"][i], d["width"][i], d["height"][i]
            words.append(Word(t, x * scale, (x + w) * scale, y * scale, (y + h) * scale, conf))
        return words


class DisabledProvider:
    name = "disabled"

    def recognise_page(self, pdf_bytes: bytes, page_index: int) -> list[Word]:
        raise ValidationFailed("This PDF is scanned (no selectable text) and OCR is disabled on this server")


def get_ocr_provider() -> OcrProvider:
    s = get_settings()
    if s.ocr_provider == "tesseract":
        return TesseractProvider(s.ocr_language, s.ocr_dpi, s.ocr_page_timeout_seconds)
    return DisabledProvider()
