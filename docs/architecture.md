# Andaaz Se — Architecture & P3 Integration Spine

## System Overview

Andaaz Se uses an asynchronous, event-driven pipeline with strict separation between:
- **P1 (Experience / React + Vite):** local video validation, browser frame extraction (30–50 JPEGs), presigned S3 upload, progress polling, evidence timeline, human step editor, and private export.
- **P2 (AI & Evidence Logic):** utterance segmentation, `[utterance start - 5s, utterance end + 8s]` visual window retrieval, Bedrock/Strands factual observation synthesis, six-label alignment, and `"thoda sa"` / gesture preservation.
- **P3 (Contracts, Domain Rules & QA):** frozen Pydantic/TypeScript/OpenAPI schemas, processing state machine, deterministic Python validator, concurrency-safe step mutation & worker merge guards, private export renderer, local mock adapters, and the `T-01`–`T-15` regression suite.
- **P4 (AWS Platform & Deployment):** S3, IAM, API Gateway, Lambda, Amazon Transcribe, EventBridge + reconciler, Amazon Bedrock + Strands runtime, DynamoDB, CloudWatch, and Amplify Hosting.

## Boundary Rules Enforced in Code

1. **Auditable AI Boundary:** Raw Amazon Transcribe JSON and raw Bedrock/Strands responses (including failed repair attempts) are persisted as `RawServiceArtifact` objects under `transcripts/{sessionId}/raw/` and never sent straight to the UI.
2. **Deterministic Validation Gate:** `validate_and_repair_model_json` validates JSON syntax, strict Pydantic schemas (`extra="forbid"`), reference integrity, timestamp bounds, evidence-label invariants, and zero ungrounded measurements. At most **one** repair attempt is allowed (`T-10`).
3. **S3 Prefix Isolation:** Keys are restricted by `validate_s3_key` to `incoming/{sessionId}/`, `frames/{sessionId}/`, `transcripts/{sessionId}/`, and `exports/{sessionId}/`.
4. **Concurrency & Deletion Safety:** Human step edits use optimistic locking (`expectedVersion`), bump `draftVersion`, and protect `lastEditedBy="HUMAN"` / `EDITOR_ADDED` / `APPROVED` steps from late worker retries (`merge_worker_results_safely`). Sessions in `DELETING` / `DELETED` / `CLEANUP_RETRY` immediately reject late worker persistence (`T-12`).
5. **Privacy-Safe Logging:** `sanitize_log_context` permits only operational identifiers (`sessionId`, `stage`, `jobId`, `attempt`, `errorCode`, `frameCount`, `stepCount`) and strips raw transcripts, spoken quotes, faces, kitchen details, presigned URLs, and credentials.

## Local P1 / P2 Integration Without AWS

Run the local mock API server (matching `packages/shared/openapi.yaml`) with:

```powershell
$env:PYTHONPATH="packages/shared/python;services/processor;services/api"
.\.venv\Scripts\uvicorn.exe local_mock.app:app --reload --port 8000
```
