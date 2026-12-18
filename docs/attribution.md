# Andaaz Se — Media Rights, Consent & Attribution

## Rights & Privacy Controls

1. **Pre-upload gate:** `POST /v1/sessions` rejects requests unless `consentConfirmed == true`.
2. **Rights classification (`rightsType`):**
   - `own` — Original recording by the team/user with consent from people heard/seen.
   - `creator_permission` — Original file from a creator with written permission for AI processing and recorded hackathon demo use. Requires `attributionText`.
   - `licensed` — Verified CC BY 4.0 or public-domain asset with exact file licence checked. Requires `attributionText` (and supports `sourceUrl`).
3. **Private storage & deletion:** Source MP4s and keyframes stay private (`Block Public Access`), use short-lived scoped presigned `PUT` URLs, expire via `retentionUntil`, and support immediate deletion via `DELETE /v1/sessions/{id}`.
4. **No model training:** Footage is used strictly for inference; never used for fine-tuning or custom model training.

## Synthetic Demo Fixture Attribution

- **Asset directory:** `fixtures/synthetic-demo/`
- **Rights classification:** Clearly labelled synthetic storyboard/transcript fixture (Route C from `plan.md`).
- **Attribution text:** `Synthetic Demo Storyboard Fixture (Andaaz Se Team)`
- **Honesty rule:** Synthetic fixtures must never be presented as authentic family cooking recordings in the UI or demo video.
