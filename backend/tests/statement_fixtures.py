"""Synthetic statement builders for tests and samples. SAMPLE DATA ONLY.

These generate files in standard formats (MT940, camt.053, OFX) and generic layouts
(record XML, text PDF, scanned PDF, fixed-width TXT). They do not reproduce any real
bank's layout; bank identity is signalled only through the bank name in the header
and the BIC field, which is exactly what the unverified profiles detect.
"""

from dataclasses import dataclass
from decimal import Decimal

D = Decimal


@dataclass
class Txn:
    date: str          # YYYY-MM-DD
    ref: str
    desc: str
    amount: Decimal    # + money in, - money out


OCT = [
    Txn("2026-10-02", "DEP001", "Cash deposit Westlands", D("50000.00")),
    Txn("2026-10-05", "CHQ1001", "Cheque 1001 supplier", D("-20000.00")),
    Txn("2026-10-10", "FEE", "Ledger fees", D("-150.00")),
]
OPENING = D("100000.00")


def closing(opening=OPENING, txns=OCT) -> Decimal:
    return opening + sum((t.amount for t in txns), D("0"))


def _mt_amt(d: Decimal) -> str:
    return f"{abs(d):.2f}".replace(".", ",")


def mt940(*, bic="CBAFKENX", account="1000000001", opening=OPENING, txns=OCT, currency="KES",
          messages: int = 1, break_continuity=False, omit_closing=False) -> bytes:
    chunks = []
    per = max(1, len(txns) // messages)
    groups = [txns[i:i + per] for i in range(0, len(txns), per)][:messages]
    if len(groups) < messages:
        groups += [[]] * (messages - len(groups))
    bal = opening
    for gi, g in enumerate(groups):
        if break_continuity and gi > 0:
            bal += D("10.00")
        start = bal
        lines = [f"{{1:F01{bic}AXXX0000000000}}{{2:O9400000261001{bic}XXXX00000000002610010000N}}{{4:",
                 ":20:STMT2610SAMPLE", f":25:{bic}/{account}", f":28C:{gi + 1}/1",
                 f":60{'F' if gi == 0 else 'M'}:{'C' if start >= 0 else 'D'}261001{currency}{_mt_amt(start)}"]
        for t in g:
            y, m, d = t.date[2:4], t.date[5:7], t.date[8:10]
            mark = "C" if t.amount >= 0 else "D"
            lines.append(f":61:{y}{m}{d}{m}{d}{mark}{_mt_amt(t.amount)}NTRF{t.ref}//BNK{t.ref}")
            lines.append(f":86:{t.desc} SAMPLE")
            bal += t.amount
        last = gi == len(groups) - 1
        if not omit_closing:
            lines.append(f":62{'F' if last else 'M'}:{'C' if bal >= 0 else 'D'}261031{currency}{_mt_amt(bal)}")
        lines.append("-}")
        chunks.append("\n".join(lines))
    return "\n".join(chunks).encode()


def camt053(*, bic="KCBLKENX", account="1000000001", opening=OPENING, txns=OCT, currency="KES",
            pending: int = 0) -> bytes:
    def bal(code, amt):
        ind = "CRDT" if amt >= 0 else "DBIT"
        return (f"<Bal><Tp><CdOrPrtry><Cd>{code}</Cd></CdOrPrtry></Tp><Amt Ccy=\"{currency}\">{abs(amt):.2f}</Amt>"
                f"<CdtDbtInd>{ind}</CdtDbtInd><Dt><Dt>2026-10-31</Dt></Dt></Bal>")
    entries = []
    for t in txns:
        ind = "CRDT" if t.amount >= 0 else "DBIT"
        entries.append(
            f"<Ntry><Amt Ccy=\"{currency}\">{abs(t.amount):.2f}</Amt><CdtDbtInd>{ind}</CdtDbtInd>"
            f"<Sts><Cd>BOOK</Cd></Sts><BookgDt><Dt>{t.date}</Dt></BookgDt><ValDt><Dt>{t.date}</Dt></ValDt>"
            f"<AcctSvcrRef>BNK{t.ref}</AcctSvcrRef><NtryDtls><TxDtls><Refs><EndToEndId>{t.ref}</EndToEndId></Refs>"
            f"<RmtInf><Ustrd>{t.desc} SAMPLE</Ustrd></RmtInf></TxDtls></NtryDtls></Ntry>")
    for i in range(pending):
        entries.append(f"<Ntry><Amt Ccy=\"{currency}\">5.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts><Cd>PDNG</Cd></Sts>"
                       f"<BookgDt><Dt>2026-10-31</Dt></BookgDt></Ntry>")
    xml = (f"<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
           f"<Document xmlns=\"urn:iso:std:iso:20022:tech:xsd:camt.053.001.08\"><BkToCstmrStmt>"
           f"<GrpHdr><MsgId>SAMPLE-1</MsgId><CreDtTm>2026-11-01T08:00:00</CreDtTm></GrpHdr>"
           f"<Stmt><Id>STMT-2610-SAMPLE</Id><FrToDt><FrDtTm>2026-10-01T00:00:00</FrDtTm>"
           f"<ToDtTm>2026-10-31T23:59:59</ToDtTm></FrToDt>"
           f"<Acct><Id><Othr><Id>{account}</Id></Othr></Id><Ccy>{currency}</Ccy>"
           f"<Svcr><FinInstnId><BICFI>{bic}</BICFI></FinInstnId></Svcr></Acct>"
           f"{bal('OPBD', opening)}{bal('CLBD', closing(opening, txns))}{''.join(entries)}</Stmt>"
           f"</BkToCstmrStmt></Document>")
    return xml.encode()


def ofx(*, account="1000000001", opening=OPENING, txns=OCT, sgml=True) -> bytes:
    trns = "".join(
        f"<STMTTRN><TRNTYPE>{'CREDIT' if t.amount >= 0 else 'DEBIT'}<DTPOSTED>{t.date.replace('-', '')}"
        f"<TRNAMT>{t.amount:.2f}<FITID>F{t.ref}<REFNUM>{t.ref}<NAME>{t.desc}<MEMO>SAMPLE</STMTTRN>"
        for t in txns)
    body = (f"<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><CURDEF>KES<BANKACCTFROM><BANKID>SAMPLE<ACCTID>{account}"
            f"<ACCTTYPE>CHECKING</BANKACCTFROM><BANKTRANLIST><DTSTART>20261001<DTEND>20261031{trns}</BANKTRANLIST>"
            f"<LEDGERBAL><BALAMT>{closing(opening, txns):.2f}<DTASOF>20261031</LEDGERBAL></STMTRS></STMTTRNRS>"
            f"</BANKMSGSRSV1></OFX>")
    header = "OFXHEADER:100\nDATA:OFXSGML\nVERSION:102\nENCODING:USASCII\n\n"
    return (header + body).encode()


def record_xml(*, account="1000000001", opening=OPENING, txns=OCT) -> bytes:
    bal = opening
    recs = []
    for t in txns:
        bal += t.amount
        recs.append(f"<Transaction><TransactionDate>{t.date}</TransactionDate><Reference>{t.ref}</Reference>"
                    f"<Narration>{t.desc}</Narration><Debit>{'' if t.amount >= 0 else f'{-t.amount:.2f}'}</Debit>"
                    f"<Credit>{f'{t.amount:.2f}' if t.amount >= 0 else ''}</Credit><Balance>{bal:.2f}</Balance>"
                    f"</Transaction>")
    return (f"<?xml version=\"1.0\"?><Statement><BankName>NCBA Bank (SAMPLE)</BankName>"
            f"<AccountNumber>{account}</AccountNumber><Transactions>{''.join(recs)}</Transactions></Statement>").encode()


def pdf_statement(*, bank="NCBA Bank", account="1000000001", opening=OPENING, txns=OCT, with_balance=True,
                  wrong_amount_row: int | None = None) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    fs = 9

    def left(x, y, text):
        page.insert_text((x, y), text, fontsize=fs, fontname="helv")

    def right(x, y, text):
        page.insert_text((x - pymupdf.get_text_length(text, fontname="helv", fontsize=fs), y), text, fontsize=fs,
                         fontname="helv")

    left(40, 50, f"{bank} - Customer Account Statement (SAMPLE DATA)")
    left(40, 64, f"Account Number: {account}")
    left(40, 78, "Statement Period: 01/10/2026 to 31/10/2026")
    y = 110
    for x, h in ((40, "Date"), (100, "Value Date"), (165, "Reference"), (235, "Description")):
        left(x, y, h)
    right(430, y, "Debit")
    right(505, y, "Credit")
    if with_balance:
        right(580, y, "Balance")
    y += 16
    left(235, y, "Opening Balance")
    if with_balance:
        right(580, y, f"{opening:,.2f}")
    bal = opening
    for i, t in enumerate(txns):
        y += 16
        bal += t.amount
        d = f"{t.date[8:10]}/{t.date[5:7]}/{t.date[:4]}"
        left(40, y, d)
        left(100, y, d)
        left(165, y, t.ref)
        left(235, y, t.desc)
        amt = abs(t.amount) + (D("1.00") if wrong_amount_row == i else 0)
        right(430 if t.amount < 0 else 505, y, f"{amt:,.2f}")
        if with_balance:
            right(580, y, f"{bal:,.2f}")
    y += 16
    left(235, y, "Closing Balance")
    if with_balance:
        right(580, y, f"{bal:,.2f}")
    left(40, 760, "Page 1 of 1")
    left(250, 760, "This is a computer generated statement. SAMPLE.")
    out = doc.tobytes()
    doc.close()
    return out


def scanned_pdf(**kw) -> bytes:
    """Render the text PDF to an image and wrap it in a new PDF: no selectable text, so OCR is required."""
    import pymupdf

    src = pymupdf.open(stream=pdf_statement(**kw), filetype="pdf")
    pix = src[0].get_pixmap(dpi=200, colorspace=pymupdf.csGRAY)
    out = pymupdf.open()
    page = out.new_page(width=612, height=792)
    page.insert_image(page.rect, stream=pix.tobytes("jpeg", jpg_quality=75))
    data = out.tobytes()
    src.close()
    out.close()
    return data


def fixed_width_txt(*, account="1000000001", opening=OPENING, txns=OCT) -> bytes:
    lines = ["KCB BANK - STATEMENT EXPORT (SAMPLE DATA)", f"ACCOUNT NUMBER {account}", "",
             f"{'Trans Date':<12}{'Reference':<12}{'Narration':<30}{'Debit':>14}{'Credit':>14}{'Balance':>16}"]
    bal = opening
    for t in txns:
        bal += t.amount
        d = f"{t.date[8:10]}/{t.date[5:7]}/{t.date[:4]}"
        deb = f"{-t.amount:,.2f}" if t.amount < 0 else ""
        cre = f"{t.amount:,.2f}" if t.amount >= 0 else ""
        lines.append(f"{d:<12}{t.ref:<12}{t.desc:<30}{deb:>14}{cre:>14}{bal:>16,.2f}")
    return ("\n".join(lines) + "\n").encode()
