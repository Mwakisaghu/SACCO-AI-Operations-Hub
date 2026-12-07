# Scenario test matrix (v1.0.0-rc.1)

Every scenario in the specification's section 10, and where it is tested. All tests run against
PostgreSQL with synthetic data, in CI on every push. Backend: 314 tests; frontend: 49.

| Specification scenario | Tests (file :: test) |
|---|---|
| Exact matches | `test_matching_engine` :: `test_exact_match_on_reference_and_amount`, `test_exact_amount_same_date_unique_is_exact`, `test_cheque_number_matches_cashbook_reference_by_core`; `test_reconciliation_api` :: `test_run_end_to_end` |
| Deposit in transit | `test_matching_engine` :: `test_deposit_in_transit_and_old_receipt_not_assumed_timing`; `test_calculation_engine` :: `test_proposal_mapping` |
| Unpresented payment | `test_matching_engine` :: `test_unpresented_payment_and_long_outstanding_flag` |
| Bank charges | `test_matching_engine` :: `test_bank_charges_direct_debits_direct_credits_unidentified`; `test_reports` :: `test_business_central_journal` |
| Direct bank credits | same as above |
| Duplicate bank transactions | `test_matching_engine` :: `test_duplicate_bank_and_cashbook_transactions`; `test_ingestion_units` :: `test_duplicate_rows_are_kept_and_flagged` |
| Duplicate cashbook transactions | same as above |
| Same amount with different references | `test_matching_engine` :: `test_same_amount_different_references_not_auto_matched`, `test_ambiguous_same_amount_candidates_are_suggested_not_exact` |
| Amount mismatch | `test_matching_engine` :: `test_amount_mismatch_on_same_reference`, `test_amount_tolerance_with_same_reference` |
| Date mismatch | `test_matching_engine` :: `test_date_mismatch_beyond_window`, `test_exact_amount_within_tolerance_is_only_suggested` |
| Split transactions | `test_matching_engine` :: `test_split_transaction_one_bank_many_book` |
| Consolidated transactions | `test_matching_engine` :: `test_consolidated_transaction_many_bank_one_book` |
| Invalid opening balance | `test_imports_api` :: `test_invalid_opening_balance_against_previous_statement`, `test_declared_opening_disagreeing_with_file` |
| Invalid statement period | `test_imports_api` :: `test_invalid_statement_period`, `test_rows_outside_period_are_rejected_and_preserved` |
| Prior-period outstanding items | `test_matching_engine` :: `test_prior_period_outstanding_items`; `test_reconciliation_api` :: `test_prior_period_items_carry_forward`; `test_reports` :: `test_journal_needs_lines_and_dates_stay_in_period` |
| Incorrect debit/credit direction | `test_ingestion_units` :: `test_direction_problems_are_flagged_not_silently_fixed`; `test_matching_engine` :: `test_debit_columns_are_not_compared_directly`; `test_imports_api` :: `test_cashbook_import_and_direction_convention` |
| Invalid file formats | `test_imports_api` :: `test_invalid_and_malformed_files_rejected`; `test_ingestion_units` :: `test_rejects_unsafe_or_invalid_files`, `test_rejects_xlsx_with_embedded_macros` |
| Malformed files | `test_ingestion_units` :: `test_rejects_corrupt_xlsx`, `test_rejects_zip_bomb_like_workbook`; `test_statement_formats` :: `test_corrupt_pdf`, `test_mt940_incomplete_is_refused`, `test_camt053_rejects_xml_entities` |
| Uncertain PDF extraction | `test_statement_formats` :: `test_uncertain_pdf_extraction_is_blocked`, `test_scanned_pdf_with_ocr_disabled` |
| Reconciliation difference | `test_calculation_engine` :: `test_reconciliation_difference_is_reported_not_hidden`; `test_financial_api` :: `test_difference_blocks_completion_until_explained` |
| AI provider unavailable | `test_ai_layer` :: `test_ai_off_by_default_and_everything_else_works`, `test_provider_failures_are_recorded_not_raised`; `test_ai_assistance` :: `test_unavailable_and_isolation` |
| Unauthorised approval | No approval stage (D-058). `test_restricted_roles` :: `test_unauthorised_completion_and_approval_like_actions_are_refused`; `test_rbac_and_isolation` :: `test_no_approval_permissions_exist` |
| Organisation data isolation | `test_rbac_and_isolation` (7 tests); isolation tests in `test_imports_api`, `test_financial_api`, `test_ai_assistance`, `test_reports` |
| Synthetic fixtures for each bank profile | `test_statement_formats` :: `test_all_kenyan_profiles_are_unverified_and_define_no_columns`, `test_bank_detection_by_bic_and_name` (the profiles are unverified: BANK_PROFILES.md) |
| Calculation engine tested on its own | `test_calculation_engine` (pure unit tests, 12) |
| AI cannot change calculation results | `test_financial_api` :: `test_ai_cannot_change_the_calculation`; `test_ai_assistance` :: `test_no_ai_task_can_change_the_reconciliation`; `test_ai_layer` :: `test_context_builder_runs_read_only` |

## Phase 8 additions

| Area | Tests |
|---|---|
| S3-compatible storage | `test_production_services` :: `test_s3_storage_round_trip`, `test_whole_workflow_on_s3` |
| SMTP email | `test_production_services` :: `test_reset_email_through_api_with_plain_relay`, `test_starttls_with_private_ca_and_login`, `test_unreachable_mail_server_does_not_break_the_reset_request`, `test_reset_message_escapes_html` |
| Retention purge | `test_production_services` :: `test_retention_purge` |
| Configuration guards | `test_production_services` :: `test_configuration_guards`; `test_config` |
| Security review | `test_security` (6 tests) |

## Outside automated tests (release checklist)
- **Docker images and Compose:** built and run in production mode for this release, with S3 and
  SMTP; a full browser walkthrough; backup, wipe and restore; restart persistence. CI builds the
  images from the official base images on every push.
- **Browser walkthroughs:** one per phase, recorded in PROJECT_STATUS.md.
- **Still to do with real data:** NCBA, KCB, Co-op and Equity statements; a Business Central journal
  import; Neon; Windows; live Claude answers.
