# Bank statement formats and bank profiles

_Status as of v0.3.0 (December 2026)_

## 1. Validation status (read this first)

| Profile | Version | Status | Formats expected (from the product specification) | Recognised by |
|---|---|---|---|---|
| NCBA Bank Kenya (`ncba`) | 1 | **Unverified** | Excel, CSV, PDF, XML (camt.053 or record-based), MT940 | "NCBA", "NIC Bank" or "Commercial Bank of Africa" in the header; BIC `CBAFKENX` (unconfirmed) |
| KCB Bank Kenya (`kcb`) | 1 | **Unverified** | MT940, CSV, TXT, PDF, Excel | "KCB" or "Kenya Commercial Bank"; BIC `KCBLKENX` (unconfirmed) |
| Co-operative Bank of Kenya (`coop`) | 1 | **Unverified** | PDF, Excel, CSV | "Co-operative Bank" or "Co-op Bank"; BIC `KCOOKENA` (unconfirmed) |
| Equity Bank Kenya (`equity`) | 1 | **Unverified** | Excel, CSV, PDF | "Equity Bank"; BIC `EQBLKENA` (unconfirmed) |
| Other bank (`generic`) | 1 | Generic | All supported formats | — |

**Why unverified:**
- No real or anonymised statement samples from these banks were available.
- Web research was not possible in the build environment (web search is not enabled for the account).

Following the engineering rule *"do not invent bank-specific statement columns or claim support for layouts that have not been tested"*, the profiles therefore:

- **define no bank-specific column names, column order or page layout;**
- list formats as *expected per the specification*, not as tested;
- recognise the bank only from its name in the statement header and from its BIC in structured files. The BIC codes come from general knowledge and must be confirmed against a real file.

**What makes it safe to use today:** a statement is accepted only when the deterministic checks pass:
- the running balance on every row;
- opening balance consistency;
- the closing balance proof.

For PDF and OCR, the extraction itself must be proven by those balances (see §4). So an unverified profile can never let a misread statement through silently. It only means the first upload of each layout needs a manual column mapping, which is then saved and reused.

## 2. What a profile contains

`backend/app/agents/bank_reconciliation/bank_profiles.py` (synced to the `bank_profiles` table on deployment):

| Element | Purpose |
|---|---|
| `code`, `version`, `bank_code` | Identity. Imports record the exact profile version they used (`bank_statements.bank_profile_code/version`) |
| `validation_status` | `unverified`, `verified` or `generic`. Shown in the UI and in every validation report |
| `formats` | Formats expected from the bank. Any other format produces a warning |
| `name_patterns`, `bic_codes` | Bank detection. A BIC mismatch with the selected account's bank is an **error**; a name mismatch is a **warning** |
| `mapping_defaults` | Parsing rules applied to the suggested mapping (all Kenyan profiles: day-first dates) |
| `reader_options` | Format-specific options, e.g. `mt940_field86_reference_regex` to pull a reference out of the MT940 narrative once a bank's field-86 structure is known |
| `notes`, `verified_on`, `verified_with` | Documentation and evidence of verification |

The profile is chosen automatically from the bank account's bank, and can be overridden at upload. Adding a bank means adding one `BankProfileDef`. The reconciliation engine is untouched.

## 3. Supported formats (all banks)

| Format | Reader | Mapping | Completeness proof |
|---|---|---|---|
| XLSX / XLS / CSV | Platform tabular readers (header detection, preamble capture) | Mapping Studio. Saved profiles are reused automatically | Running balance, opening and closing balance |
| TXT (delimited or **fixed-width**) | Delimiter sniffing. Fixed-width columns inferred from aligned blank positions | Mapping Studio | As above |
| **MT940** (`.sta`, `.mt940`, `.940`, `.fin`, `.txt`) | Deterministic parser: `:20: :25: :28C: :60F/M: :61: :86: :62F/M:`, SWIFT envelope, multiple messages with continuity check, RC/RD reversals, structured `?NN` field 86 | Automatic (no mapping) | Opening and closing balances from the file must agree with the transactions |
| **ISO 20022 camt.053** | Namespace-agnostic parser (defusedxml): OPBD/PRCD, CLBD, BOOK entries. Pending entries reported, not imported | Automatic | As MT940 |
| **OFX / QFX** (SGML v1 and XML v2) | Tolerant tag parser: STMTTRN, LEDGERBAL, BANKTRANLIST | Automatic | Closing balance from the file. **Enter the opening balance** (OFX has none) |
| Other XML | Finds the repeating record element; leaf names become columns | Mapping Studio (camelCase names such as `TransactionDate` map automatically) | Running balance, opening and closing balance |
| **PDF with text** | pdfplumber words → layout engine: heading line, column positions (amounts aligned right, text and dates left), wrapped narration merged, repeated headings removed, other text kept as "not imported" lines | Mapping Studio | **Must be proven** (see §4) |
| **Scanned PDF** | Local **Tesseract** OCR (default; `OCR_PROVIDER=tesseract`), pages rendered with pypdfium2, OCR noise cleaned, then the same layout engine | Mapping Studio | **Must be proven**, plus low-confidence rows flagged |

## 4. Uncertain extraction is never accepted silently

For PDF and OCR imports, the **Extraction verified** check is:

- **passed** only when every running balance and the closing balance agree with the extracted rows;
- **warning** when the totals agree with the closing balance but there is no running balance to verify each row;
- **error** (blocks acceptance) in every other case.

OCR imports also report which rows contain characters read with low confidence (below 75%). Amounts are proven by the balances; references and descriptions on those rows should be compared with the PDF.

## 5. How to verify a profile with real samples

1. Obtain a statement legitimately: your own SACCO's account, anonymised (mask names and member numbers, keep the layout and amounts).
2. Import it with the profile. Save the column mapping in the Mapping Studio.
3. Confirm every balance check passes, and compare a sample of rows with the PDF.
4. Record the confirmed facts in a new profile version: file formats seen, BIC in MT940/camt files, MT940 field-86 structure (add `mt940_field86_reference_regex` if references sit in field 86), and any extra skip patterns.
5. Set `validation_status = "verified"` with `verified_on` and `verified_with` (e.g. "NCBA PDF statement, Oct 2026, current account, anonymised").
6. Add the anonymised file (or a synthetic copy with the same layout) as a test fixture.

## 6. Known limitations

- Each bank's real Excel, CSV and PDF column headings are unknown. The first file of each layout needs manual mapping (once).
- PDF layouts with merged cells, multi-column pages or rotated text may extract with low confidence. The balance proofs will block them; map manually or ask the bank for Excel, CSV or MT940.
- OCR accuracy depends on scan quality. At 300 dpi, clean scans read well in tests on synthetic files.
- MT940 field-86 conventions are bank-specific and unknown for these banks, so the whole narrative is kept as the description.
- BIC codes are unconfirmed. If a bank's files carry a different BIC, detection falls back to the bank name in the header.
- The NCBA XML layout is unknown. Record-based XML is read generically.
