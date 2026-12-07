"""Downloadable import templates (Excel and CSV). Moved to the platform (shared by every agent)."""

from app.platform.ingestion.templates import csv_template, xlsx_template

__all__ = ["csv_template", "xlsx_template"]
