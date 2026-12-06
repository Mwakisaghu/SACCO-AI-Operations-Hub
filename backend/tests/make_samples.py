"""Write the synthetic sample statements in samples/statements/ (run: python -m tests.make_samples)."""

from decimal import Decimal
from pathlib import Path

from tests import statement_fixtures as fx

OUT = Path(__file__).resolve().parents[2] / "samples" / "statements"
ACCT, OPEN = "1100000002", Decimal("480500.50")
TX = [
    fx.Txn("2026-10-03", "MPS7AB12C", "Paybill collections member deposits", Decimal("86400.00")),
    fx.Txn("2026-10-08", "CHQ000771", "Cheque 000771 stationery", Decimal("-12750.00")),
    fx.Txn("2026-10-15", "RTGS55102", "RTGS transfer to NCBA operations", Decimal("-150000.00")),
    fx.Txn("2026-10-21", "MPS7AC90D", "Paybill collections loan repayments", Decimal("64320.00")),
    fx.Txn("2026-10-31", "CHG3110", "Monthly account maintenance fee", Decimal("-500.00")),
]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    kw = {"account": ACCT, "opening": OPEN, "txns": TX}
    (OUT / "kcb_sample_2026-10.sta").write_bytes(fx.mt940(bic="KCBLKENX", **kw))
    (OUT / "kcb_sample_2026-10_camt053.xml").write_bytes(fx.camt053(bic="KCBLKENX", **kw))
    (OUT / "kcb_sample_2026-10.ofx").write_bytes(fx.ofx(**kw))
    (OUT / "kcb_sample_2026-10_fixed_width.txt").write_bytes(fx.fixed_width_txt(**kw))
    (OUT / "kcb_sample_2026-10.pdf").write_bytes(fx.pdf_statement(bank="KCB Bank", **kw))
    (OUT / "kcb_sample_2026-10_scanned.pdf").write_bytes(fx.scanned_pdf(bank="KCB Bank", **kw))
    print(f"closing balance {fx.closing(OPEN, TX)}; files in {OUT}")


if __name__ == "__main__":
    main()
