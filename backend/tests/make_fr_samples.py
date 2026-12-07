"""Write the synthetic Financial Reporting sample files to samples/financial_reporting/
(run from backend/: python -m tests.make_fr_samples)."""

from pathlib import Path

from tests import fr_fixtures as fx

OUT = Path(__file__).resolve().parents[2] / "samples" / "financial_reporting"
FILES = {
    "01_chart_of_accounts.csv": fx.chart_csv,
    "02_trial_balance_2025-Q4_comparative.csv": fx.q4_tb_csv,
    "03_trial_balance_2026-Q1.csv": fx.q1_tb_csv,
    "03_trial_balance_2026-Q1.xlsx": fx.q1_tb_xlsx,
    "04_budget_2026-Q1.csv": fx.budget_csv,
    "05_gl_entries_2026-Q1_with_opening_entries.csv": lambda: fx.gl_csv(include_history=True),
    "06_fixed_asset_register_2026-Q1.csv": fx.assets_csv,
    "07_loan_portfolio_2026-03-31.csv": fx.loans_csv,
    "08_account_mappings.csv": fx.mapping_csv,
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in FILES.items():
        (OUT / name).write_bytes(fn())
    print(f"{len(FILES)} files written to {OUT}")


if __name__ == "__main__":
    main()
