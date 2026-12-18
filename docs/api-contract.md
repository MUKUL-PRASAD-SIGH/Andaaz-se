# Andaaz Se — Frozen API & Shared Contract Reference (P3)

**Contract Freeze Gate:** `T+2`
**Source of Truth:**
- OpenAPI 3.1: `packages/shared/openapi.yaml`
- Python Schemas (P2/P3/P4): `packages/shared/python/andaaz_shared/`
- TypeScript Schemas (P1): `packages/shared/ts/`
- Frozen Payload Examples: `fixtures/synthetic-demo/api_examples.json`

## Authentication & Privacy Header
- `POST /v1/sessions` creates a session and returns a short-lived `ownerToken`.
- All session-scoped endpoints require `X-Session-Token: <ownerToken>` (or `Authorization: Bearer <ownerToken>`).
- Missing or mismatched tokens return `403 Forbidden` with `ErrorCode.PERMISSION_DENIED`.

## Frozen Endpoints

| Method | Path | Success | Key Error Codes |
|---|---|---|---|
| `POST` | `/v1/sessions` | `201` `CreateSessionResponse` | `400` `UNSUPPORTED_LANGUAGE`, `RIGHTS_OR_CONSENT_MISSING`, `422` `VALIDATION_ERROR` |
| `POST` | `/v1/sessions/{id}/upload-url` | `200` `UploadUrlResponse` | `400` `VALIDATION_ERROR`, `403` `PERMISSION_DENIED`, `404` `NOT_FOUND`, `409` `INVALID_STATE_TRANSITION` |
| `POST` | `/v1/sessions/{id}/complete` | `202` `CompleteUploadResponse` | `400` `INVALID_MEDIA` / `VALIDATION_ERROR`, `409` `INVALID_MEDIA` (retryable incomplete upload) |
| `GET` | `/v1/sessions/{id}` | `200` `SessionStatusResponse` | `403` `PERMISSION_DENIED`, `404` `NOT_FOUND` |
| `GET` | `/v1/sessions/{id}/recipe` | `200` `RecipeDocument` (or `?exportFormat=markdown\|html`) | `409` `INVALID_STATE_TRANSITION`, `422` `VALIDATION_ERROR` (unresolved conflict/visual-only export) |
| `PATCH` | `/v1/sessions/{id}/steps/{stepId}` | `200` `PatchStepResponse` | `404` `NOT_FOUND`, `409` `VERSION_CONFLICT`, `422` `VALIDATION_ERROR` |
| `DELETE` | `/v1/sessions/{id}` | `200` `DeleteSessionResponse` (`202` if `CLEANUP_RETRY`) | `403` `PERMISSION_DENIED`, `404` `NOT_FOUND` |

## Step Patch Actions (`PATCH /v1/sessions/{id}/steps/{stepId}`)
- `EDIT`: updates `instruction`, `quantity`, `cue`, or `evidenceLabel`; increments step `version` and session `draftVersion`; marks `lastEditedBy = "HUMAN"`.
- `APPROVE`: marks step `APPROVED`; blocks unedited `CONFLICT` steps unless resolved; moves session to `APPROVED` once all steps are `APPROVED`.
- `FLAG`: marks step `FLAGGED` with `flagReason`; moves session to `REVIEW_REQUIRED`.
- `MERGE`: combines `stepId` + `mergeTargetStepIds`; unions `transcriptRefs`, `frameRefs`, and `observationRefs`; preserves `mergedFromStepIds` and `NEEDS_REVIEW` if an unresolved `CONFLICT`/`VISUAL_ONLY` step was merged.
- `SPLIT`: splits `stepId` into `splitInstructions` (`>= 2`); preserves `splitFromStepId` and `NEEDS_REVIEW` if unresolved.
- `ADD_EDITOR_STEP`: use `stepId="new"` (checks session `draftVersion`) or an existing `stepId` (inserts after it); creates a step with `origin = "EDITOR_ADDED"`.
