"""Bank Reconciliation domain engines: pure Python, Decimal-only, no I/O, no AI.

Nothing in this package may import the database, HTTP, settings, bank profiles or the
Claude integration: the engines are deterministic functions of their inputs and are
tested independently (tests/test_matching_engine.py).
"""
