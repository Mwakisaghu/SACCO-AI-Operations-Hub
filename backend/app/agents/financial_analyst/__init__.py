"""Financial Analyst agent: Claude performs SACCO financial analysis from facts the application supplies (D-113).

Independent of the Financial Reporting agent's code: it reads Financial Reporting's accepted data tables
read-only (by SQL, never through FR services) plus its own uploads, and never writes to them.
"""
