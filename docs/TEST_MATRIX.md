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

## Release 2: Financial Reporting (v1.1.0-rc.1)

Expected values are worked out by hand from the synthetic journal in `backend/tests/fr_fixtures.py`, independently of the
engine.

| Scenario | Test |
|---|---|
| Trial balance accuracy (gross and net), imbalance reported not corrected | `test_fr_engine.py::test_trial_balance_totals`, `::test_trial_balance_imbalance_is_reported_not_corrected` |
| Balance sheet equation (current, opening, comparative) | `test_fr_engine.py::test_statement_of_financial_position_matches_hand_calculation` |
| Income statement totals, comparative, budget, year to date | `test_fr_engine.py::test_statement_of_comprehensive_income_matches_hand_calculation` |
| Cash flow (indirect), with and without a register; missing opening balances | `test_fr_engine.py::test_cash_flow_*` |
| Changes in equity | `test_fr_engine.py::test_changes_in_equity` |
| Comparative analysis, zero and sign-change percentages, variance | `test_fr_engine.py::test_variance_and_percentages`, `::test_percentage_rules` |
| Supporting schedules, loan portfolio, provisions, register | `test_fr_engine.py::test_supporting_schedules_portfolio_and_register`, `::test_provision_rates_when_configured`, `::test_portfolio_disagreeing_with_ledger_is_flagged` |
| Indicators, segments, dimension filters | `test_fr_engine.py::test_indicators`, `::test_segments_by_branch_and_filters`, `test_fr_api.py::test_gl_import_gives_the_same_statements` |
| Account mapping: unmapped, unreviewed, inconsistent, invalid, effective dates, suggestions | `test_fr_engine.py` checks tests; `test_fr_api.py::test_mapping_suggestions_review_and_effective_dates` |
| Opening balances vs prior closing; closing entries included; periods | `test_fr_engine.py::test_opening_balances_checked_against_prior_closing`, `::test_closing_entries_detected`, `::test_comparative_and_budget_period_checks` |
| Missing data handling | `::test_cash_flow_needs_opening_balances`, `test_fr_api.py::test_import_validation_blocks_bad_files` |
| Duplicate detection (accounts, files, entries) | `test_fr_api.py::test_import_validation_blocks_bad_files` |
| Decimal precision; determinism | `test_fr_engine.py::test_decimal_precision`, `::test_engine_is_deterministic` |
| TB, G/L (two opening methods) and Excel imports give the same statements | `test_fr_api.py::test_gl_import_gives_the_same_statements`, `::test_excel_trial_balance_and_templates` |
| Drill-down to source rows | `test_fr_api.py::test_drilldown_to_source_rows` |
| Excel and PDF exports, formula injection, preliminary marking, checksums | `test_fr_reports_ai.py::test_excel_pack`, `::test_pdf_reports`, `::test_preliminary_marking_and_out_of_date` |
| Organisation isolation (data, runs, reports, AI) | `test_fr_api.py::test_organisation_isolation`, `test_fr_reports_ai.py::test_reports_isolated_and_immutable`, `::test_ai_isolated_between_organisations` |
| Runs and reports immutable; reproducible | `test_fr_api.py::test_runs_are_immutable`, `::test_run_validation_and_reproducibility` |
| AI cannot change figures; invented references and amounts; unavailable AI | `test_fr_reports_ai.py::test_ai_tasks_explain_without_changing_figures`, `::test_reporting_works_when_ai_is_unavailable` |
| AI commentary reviewed, edited and labelled | `test_fr_reports_ai.py::test_ai_commentary_review_and_edit` |
| Web app: statement table, helpers, run workspace, AI unavailable, two-agent routing | `frontend/src/test/financial-reporting.test.tsx` |

## Release 3: Financial Analyst (v1.2.0-rc.1)

| Requirement | Tests |
|---|---|
| Instruction loading, edits take effect, missing/duplicate files | `test_analyst_content_checks.py::test_instructions_and_seven_skills_load`, `test_edited_skill_is_used_on_next_load`, `test_missing_instructions_file_is_reported`, `test_duplicate_skill_names_are_rejected` |
| Skill selection (quick actions, keywords, includes, default, explicit) | `test_quick_actions_select_skills`, `test_keywords_select_skills`, `test_default_and_explicit_selection`, `test_analyst_api.py::test_skill_selection_from_free_text` |
| Claude workflow, facts, tools, stages, usage | `test_analyst_api.py::test_performance_run_end_to_end`, `test_tool_limit_forces_submission` |
| Output validation and revision | `test_traceability`, `test_ratio_and_variance_arithmetic`, `test_cash_forecast_rollforward_and_continuity`, `test_model_links_and_balancing`, `test_actual_model_lines_trace_to_trial_balance`, `test_completeness`, `test_checks_trigger_one_revision`, `test_errors_remaining_after_revision_are_shown`, `test_untraceable_metric_is_caught` |
| Three-statement model integrity | `test_model_links_and_balancing`, frontend `shows results and the three-statement workspace…` |
| Schedules: timing, duplicates, failures, unchanged data, missed runs | `test_analyst_schedules.py` (13 tests) |
| History, compare, re-run, immutability | `test_rerun_with_edited_assumptions_and_compare`, `test_finished_runs_are_immutable`, `test_runs_table_records_run_numbers_per_organisation` |
| Exports | `test_excel_and_pdf_reports`, `test_failed_run_cannot_be_exported` |
| API key never exposed; admin-only configuration | `test_api_key_is_encrypted_and_never_returned`, frontend `never shows the API key…` |
| AI unavailable; app continues | `test_unavailable_without_key_and_nothing_queued`, `test_provider_failure_is_recorded_and_app_continues`, `test_connection_test_and_switch_off` |
| Read-only data access; isolation | `test_data_provider_is_read_only`, `test_organisation_isolation`, `test_agent_can_be_disabled_by_administrator` |
| Uploads | `test_uploads_are_sent_as_facts` |

Outside automated tests: a live run with a real Anthropic key (release checklist).
| Instructions and skills editable in the app (validation, versions, restore, reset, new skill, isolation, fallback) | `test_analyst_instructions.py` (11 tests), frontend `instructions` tests (5) |

## Release 2.1: Financial Reporting analyst (v1.2.0-rc.1)

| Requirement | Tests |
|---|---|
| Financial performance analysis, key figures, observations with evidence | `test_fa_domain.py::test_observations_rest_on_evidence`, `test_fa_api.py::test_monitoring_tracks_observations_and_never_invents_movements` |
| Financial ratios (hand-calculated) and configurable definitions | `test_fa_domain.py::test_indicators_match_hand_calculation`, `::test_indicator_definitions_are_validated`, `test_fa_api.py::test_indicator_definitions_are_configurable` |
| Three-statement integration (surplus to equity, depreciation added back, capex in investing, closing cash agrees) | `test_fa_domain.py::test_one_month_projection_matches_hand_calculation`, `::test_statements_stay_integrated_over_many_periods` |
| Cash flow analysis and forecasting; projected shortfall | `::test_projected_cash_can_go_negative_and_is_reported`, `test_fa_api.py::test_forecasts_are_saved_versioned_and_immutable` |
| Budget comparisons, year to date, year-end projection | `test_fa_domain.py::test_budget_analysis_and_full_year`, `::test_budget_basis_uses_budget_run_rate` |
| Scenario modelling; assumptions explicitly recorded | `::test_scenarios_change_outcomes_in_the_expected_direction`, `::test_derived_assumptions_state_their_basis` |
| Actuals and projections distinguished | `::test_actuals_and_projections_are_kept_apart`, `test_fa_api.py::test_reports_are_complete_traceable_and_reproducible` (model workbook) |
| Automated monitoring, schedules on the job runner, new data | `test_fa_api.py::test_scheduled_monitoring_uses_the_job_runner`, `::test_new_data_is_analysed_automatically_once_reporting_is_set_up`, `::test_automatic_analysis_can_be_switched_off`, `test_fa_domain.py::test_next_run_times` |
| Repeated analysis without new data creates no false movements | `test_fa_api.py::test_monitoring_tracks_observations_and_never_invents_movements`, `::test_cli_runs_an_analysis` |
| Historical analysis preserved (immutable) | same, and `::test_forecasts_are_saved_versioned_and_immutable` |
| Missing information identified | `test_fa_domain.py::test_indicators_report_missing_data_instead_of_guessing`, `::test_forecast_needs_balanced_base_and_valid_assumptions`, `test_fa_api.py::test_missing_data_is_reported_not_invented` |
| Claude tool integration; references and amounts checked | `test_fa_ai.py::test_analyst_fetches_figures_through_tools_and_answers_are_checked`, `::test_tool_limit_forces_an_answer_and_tool_errors_are_returned` |
| Claude cannot invent or alter calculated figures | `test_fa_ai.py::test_ai_cannot_change_figures_or_save_anything` (read-only tool write refused), `::test_commentary_is_drafted_after_an_analysis_and_labelled` |
| AI unavailable | `test_fa_ai.py::test_application_works_without_ai` |
| Report generation; reproducible from source data | `test_fa_api.py::test_reports_are_complete_traceable_and_reproducible` |
| Organisation separation | `test_fa_api.py::test_organisations_are_isolated` |
| Regression: Bank Reconciliation and Financial Reporting | the full suite (400 tests) |
