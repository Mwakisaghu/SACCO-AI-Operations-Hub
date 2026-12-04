"""Statement readers for structured and document formats (MT940, CAMT.053, OFX/QFX, XML, PDF, OCR).

Every reader returns the platform's RawTable, so the same mapping, validation and
balance-proof pipeline applies to every format. Structured formats use canonical
column headings (see model.STD_HEADERS) that map automatically; statement-level
facts (account, currency, opening/closing balances, period) go into RawTable.meta.
"""
