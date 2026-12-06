"""Versioned bank import profiles for Kenyan banks.

IMPORTANT — validation status
-----------------------------
No real statement samples from NCBA, KCB, Co-operative Bank or Equity Bank have been
available while building these profiles, and online research was not possible in the
build environment. Every bank profile is therefore marked ``unverified``:

* The profiles do NOT define bank-specific column names or page layouts. Column
  mapping uses the generic aliases plus the Mapping Studio, and a saved mapping is
  reused automatically for files with the same layout.
* Formats listed per bank come from the product specification ("formats the bank is
  expected to provide"), not from tested files.
* Detection uses the bank's name as it would appear in a statement header and the
  bank's SWIFT/BIC code (structured formats). BIC codes are public identifiers listed
  here from general knowledge and must be confirmed against a real file.
* Date parsing defaults to day-first (DD/MM/YYYY), the convention used in Kenya.

When a real (anonymised) sample is tested, bump the profile ``version``, record the
layout facts that were confirmed, and set ``validation_status`` to ``verified`` with
the date and the sample description. See docs/BANK_PROFILES.md.
"""

from dataclasses import dataclass, field

UNVERIFIED = "unverified"
VERIFIED = "verified"
GENERIC = "generic"


@dataclass(frozen=True)
class BankProfileDef:
    code: str
    bank_code: str
    name: str
    version: int
    validation_status: str
    formats: tuple[str, ...]
    name_patterns: tuple[str, ...] = ()       # regexes matched against statement header text
    bic_codes: tuple[str, ...] = ()           # 8-character BIC prefixes (unconfirmed unless verified)
    mapping_defaults: dict = field(default_factory=dict)
    reader_options: dict = field(default_factory=dict)
    notes: str = ""
    verified_on: str | None = None
    verified_with: str | None = None

    def as_dict(self) -> dict:
        return {"code": self.code, "bank_code": self.bank_code, "name": self.name, "version": self.version,
                "validation_status": self.validation_status, "formats": list(self.formats),
                "name_patterns": list(self.name_patterns), "bic_codes": list(self.bic_codes),
                "mapping_defaults": self.mapping_defaults, "reader_options": self.reader_options,
                "notes": self.notes, "verified_on": self.verified_on, "verified_with": self.verified_with}


KENYA_DATES = {"day_first": True}

PROFILES: tuple[BankProfileDef, ...] = (
    BankProfileDef(
        code="ncba", bank_code="NCBA", name="NCBA Bank Kenya", version=1, validation_status=UNVERIFIED,
        formats=("xlsx", "xls", "csv", "pdf", "xml", "camt053", "mt940"),
        name_patterns=(r"\bNCBA\b", r"\bNIC\s+Bank\b", r"Commercial\s+Bank\s+of\s+Africa"),
        bic_codes=("CBAFKENX",),
        mapping_defaults=KENYA_DATES,
        notes="Specification: Excel, PDF and XML statements, MT940 where supplied. NCBA was formed from the merger "
              "of NIC Bank and Commercial Bank of Africa, so older documents may carry either name. The BIC listed "
              "is unconfirmed. The XML layout is not known: record-based XML is read generically and mapped in the "
              "Mapping Studio; ISO 20022 camt.053 is read natively."),
    BankProfileDef(
        code="kcb", bank_code="KCB", name="KCB Bank Kenya", version=1, validation_status=UNVERIFIED,
        formats=("mt940", "csv", "txt", "pdf", "xlsx"),
        name_patterns=(r"\bKCB\b", r"Kenya\s+Commercial\s+Bank"),
        bic_codes=("KCBLKENX",),
        mapping_defaults=KENYA_DATES,
        notes="Specification: MT940 and CSV/TXT statement or processing exports, PDF where supplied. TXT exports "
              "without delimiters are split as fixed-width columns. Field 86 (narrative) structure in KCB MT940 is "
              "unknown, so the whole narrative is kept as the description. The BIC listed is unconfirmed."),
    BankProfileDef(
        code="coop", bank_code="COOP", name="Co-operative Bank of Kenya", version=1, validation_status=UNVERIFIED,
        formats=("pdf", "xlsx", "xls", "csv"),
        name_patterns=(r"Co-?operative\s+Bank", r"\bCo-?op\s+Bank\b"),
        bic_codes=("KCOOKENA",),
        mapping_defaults=KENYA_DATES,
        notes="Specification: PDF statements and configurable spreadsheet mappings. Spreadsheet layouts are mapped "
              "in the Mapping Studio and saved as reusable profiles. The BIC listed is unconfirmed."),
    BankProfileDef(
        code="equity", bank_code="EQUITY", name="Equity Bank Kenya", version=1, validation_status=UNVERIFIED,
        formats=("xlsx", "xls", "csv", "pdf"),
        name_patterns=(r"\bEquity\s+Bank\b",),
        bic_codes=("EQBLKENA",),
        mapping_defaults=KENYA_DATES,
        notes="Specification: a configurable import profile to be validated with representative samples. Until "
              "then, files are mapped in the Mapping Studio. The BIC listed is unconfirmed."),
    BankProfileDef(
        code="generic", bank_code="OTHER", name="Other bank (generic)", version=1, validation_status=GENERIC,
        formats=("xlsx", "xls", "csv", "txt", "pdf", "xml", "camt053", "mt940", "ofx"),
        mapping_defaults=KENYA_DATES,
        notes="Generic profile for any bank: standard formats (MT940, camt.053, OFX) are read natively, other "
              "layouts are mapped in the Mapping Studio."),
)


def by_code(code: str) -> BankProfileDef | None:
    return next((p for p in PROFILES if p.code == code), None)


def for_bank_code(bank_code: str | None) -> BankProfileDef:
    return next((p for p in PROFILES if p.bank_code == (bank_code or "OTHER")), by_code("generic"))


def detect(text: str, bank_identifier: str | None, filename: str = "") -> tuple[BankProfileDef | None, str, str]:
    """Return (profile, evidence_kind, evidence) from statement content.

    evidence_kind: 'bic' (strong: structured identifier) | 'name' (bank name in the header) | 'none'.
    """
    import re

    bic = (bank_identifier or "").upper()[:8]
    if bic:
        for p in PROFILES:
            if bic in p.bic_codes:
                return p, "bic", f"BIC {bic}"
    hits = []
    for p in PROFILES:
        for pat in p.name_patterns:
            m = re.search(pat, text or "", re.IGNORECASE)
            if m:
                hits.append((p, m.group(0)))
                break
    if len({p.code for p, _ in hits}) == 1:
        p, found = hits[0]
        return p, "name", f"'{found}' in the statement header"
    if len(hits) > 1:
        return None, "ambiguous", ", ".join(f"'{h}'" for _, h in hits)
    return None, "none", ""
