# Andaaz Se — P3 Test Ledger

Owner: **P3 — Contracts, Domain Rules & QA**
Last verified run: **69 passed** (`pytest`), `ruff check` & `ruff format --check` passed, `mypy --strict` (15 source files) passed, TypeScript `tsc --noEmit` passed, plus live `uvicorn` HTTP smoke & `hi-IN`/`en-IN` sample export runs.

| Matrix ID | Scenario | Automated Test Coverage |
|---|---|---|
| **T-01** | Clear Hindi narration + visible stirring | `tests/test_prd_matrix.py::test_t01_to_t07_gold_fixture_and_prd_success_metrics` |
| **T-02** | "Thoda sa" + visible pinch (no grams/tsp) | `tests/test_prd_matrix.py::test_t01_to_t07_gold_fixture_and_prd_success_metrics`, `tests/test_validator.py::test_validator_catches_ai_sneaking_numeric_unit_into_instruction_or_approximate_claim`, `tests/test_extra_fuzz_edge.py` |
| **T-03** | "Thoda sa" + hand off-screen (`UNOBSERVABLE`) | `tests/test_prd_matrix.py::test_t01_to_t07_gold_fixture_and_prd_success_metrics`, `tests/test_validator.py::test_evidence_label_invariants_across_all_six_labels` |
| **T-04** | Visible pouring without speech (`VISUAL_ONLY`) | `tests/test_prd_matrix.py::test_t01_to_t07_gold_fixture_and_prd_success_metrics`, `tests/test_validator.py::test_evidence_label_invariants_across_all_six_labels` |
| **T-05** | Spoken instruction without visible frame (`SPEECH_ONLY`) | `tests/test_prd_matrix.py::test_t01_to_t07_gold_fixture_and_prd_success_metrics`, `tests/test_validator.py::test_evidence_label_invariants_across_all_six_labels` |
| **T-06** | Speech says spoon vs frame shows handful (`CONFLICT`) | `tests/test_prd_matrix.py::test_t01_to_t07_gold_fixture_and_prd_success_metrics`, `tests/test_domain_and_races.py::test_edit_approve_flag_merge_split_and_add_editor_step` |
| **T-07** | Low-confidence ingredient word (`< 0.70`) | `tests/test_prd_matrix.py::test_t01_to_t07_gold_fixture_and_prd_success_metrics`, `tests/test_extra_fuzz_edge.py::test_transcribe_parser_handles_gaps_devanagari_danda_and_confidence_boundary` |
| **T-08** | No audio track | `tests/test_prd_matrix.py::test_t08_no_audio_track_avoids_fabricating_speech` |
| **T-09** | No usable frames | `tests/test_prd_matrix.py::test_t09_no_usable_frames_forces_speech_only_path`, `tests/test_validator.py::test_frame_manifest_and_s3_prefix_validation` |
| **T-10** | Malformed Bedrock JSON + 1 repair attempt | `tests/test_validator.py::test_t10_malformed_json_allows_single_repair_then_succeeds`, `tests/test_validator.py::test_t10_malformed_json_fails_safely_after_one_repair_attempt`, `tests/test_prd_matrix.py::test_t10_t11_t12_pipeline_malformed_duplicate_and_mid_job_delete` |
| **T-11** | Duplicate Transcribe completion event | `tests/test_prd_matrix.py::test_t10_t11_t12_pipeline_malformed_duplicate_and_mid_job_delete`, `tests/test_prd_matrix.py::test_reconciler_fallback_recovers_missed_eventbridge_and_handles_failures` |
| **T-12** | User deletes session during analysis | `tests/test_prd_matrix.py::test_t10_t11_t12_pipeline_malformed_duplicate_and_mid_job_delete`, `tests/test_domain_and_races.py::test_late_worker_retry_cannot_overwrite_human_edit_or_deleted_session` |
| **T-13** | Upload interrupted + recoverable retry | `tests/test_local_api_e2e.py::test_full_http_e2e_journey_including_t13_upload_retry_and_export_delete` |
| **T-14** | Unsupported language | `tests/test_prd_matrix.py::test_t13_t14_t15_and_edit_retry_race_in_pipeline`, `tests/test_local_api_e2e.py::test_full_http_e2e_journey_including_t13_upload_retry_and_export_delete` |
| **T-15** | Creator attribution required + in export | `tests/test_prd_matrix.py::test_t13_t14_t15_and_edit_retry_race_in_pipeline`, `tests/test_domain_and_races.py::test_private_export_requires_approval_and_escapes_html_attribution`, `tests/test_local_api_e2e.py` |
| **Race** | Concurrent edits & human edit vs worker retry | `tests/test_domain_and_races.py::test_multithreaded_concurrent_patch_race_allows_only_one_winner`, `tests/test_prd_matrix.py::test_t13_t14_t15_and_edit_retry_race_in_pipeline` |
| **Security** | Auth tokens, S3 prefixes, log PII scrub, no secrets | `tests/test_privacy_and_security.py` (all 4 tests), `tests/test_local_api_e2e.py::test_expired_presigned_url_and_cleanup_retry_paths` |
| **Parity** | Python ↔ TS ↔ OpenAPI 3.1 ↔ HTTP JSON Schema | `tests/test_contracts_parity.py` (all 6 tests, including full TS/Python interface field parity) + `tsc --noEmit` |
| **P2 Bridge** | P2 internal `types.py` / `QuantityEvidence` / `EvidenceDecision` → P3 contract | `tests/test_p2_bridge.py` (`LARGE_SPOON_OR_LADLE`, `"do chammach"`, unrelated frame stripping) |
