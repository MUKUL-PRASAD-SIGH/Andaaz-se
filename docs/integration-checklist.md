# Andaaz Se — Integration Checklist & Gate Tracker

## Gate Readiness (P3 Contracts, Rules & QA)

- [x] **T+2 Contract Freeze:** Canonical schemas (`packages/shared/python`, `packages/shared/ts`, `packages/shared/openapi.yaml`), 7 API paths, 15 processing states, 6 evidence labels, and frozen JSON examples (`fixtures/synthetic-demo/api_examples.json`).
- [x] **T+6 Upload & Frame Manifest Contract:** `UploadUrlRequest`/`Response`, `CompleteUploadRequest` (`<= 50` frames, `1–120s` duration, `incoming/` & `frames/` prefix isolation), and recoverable `409 INVALID_MEDIA` on interrupted uploads (`T-13`).
- [x] **T+12 Transcribe Ingestion & Idempotency:** `parse_aws_transcribe_json` preserving word timings and `LOW_CONFIDENCE_THRESHOLD < 0.70`, raw artifact separation under `transcripts/{sessionId}/raw/`, idempotent job tracking (`T-11`), and `reconcile_transcription_job` fallback.
- [x] **T+18 Evidence & Quantity Validation:** Deterministic validation for all 6 evidence labels, 100% step traceability, zero ungrounded metric measurements (`"thoda sa"`, `"do chammach"`, `PINCH`), and `T-10` single-repair-attempt guard.
- [x] **T+22–T+24 Concurrency, Deletion & Export:** Optimistic locking (`expectedVersion`), human-edit preservation during background retries/recomputes (`Race`), mid-job deletion abort (`T-12`), cleanup retry state (`CLEANUP_RETRY`), and private Markdown/HTML export with attribution (`T-15`).

## Handoff Commands for Teammates

- **P1 (Frontend):** Import types from `packages/shared/ts/` (`npm run typecheck`) and run against local mock server on `http://127.0.0.1:8000`.
- **P2 (AI & Evidence):** Import models from `andaaz_shared` and plug your vision/alignment callable into `PipelineProcessor(vision_fn=...)`, normalize internal `services/processor/types.py` outputs using `map_p2_gesture`, `map_p2_quantity`, and `map_p2_evidence_refs` (`services/processor/andaaz_processor/p2_bridge.py`), and validate JSON outputs via `validate_and_repair_model_json`.
- **P4 (AWS Platform):** Implement `ObjectStoragePort`, `SessionRepositoryPort`, and `AuditLogPort` from `services/api/local_mock/ports.py` against S3, DynamoDB, and CloudWatch, keeping `packages/shared/openapi.yaml` unchanged.
