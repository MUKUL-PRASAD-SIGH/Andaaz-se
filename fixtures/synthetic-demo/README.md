# Synthetic Demo Fixtures (Andaaz Se)

All files in `fixtures/synthetic-demo/` are **explicitly synthetic test fixtures** authored for contract verification, P1/P2 mock development, and the PRD T-01–T-15 regression matrix. They are **not** real family recordings or scraped third-party media.

## Files
- `sample_hi_transcribe.json` — Synthetic Amazon Transcribe `hi-IN` raw response including Hinglish/Devanagari words, word-level timings, punctuation, and a low-confidence ingredient word (`elaichi`, confidence `0.52`).
- `sample_en_transcribe.json` — Synthetic Amazon Transcribe `en-IN` raw response.
- `frame_manifest.json` — Timestamped JPEG manifest matching `CompleteUploadRequest.frames` (including normal frames, a pinch frame, a conflict frame, and an off-screen/unusable frame test case).
- `gold_annotations.json` — Gold-standard reference spans, observations, and recipe steps covering `CORROBORATED`, `PARTIALLY_CORROBORATED`, `SPEECH_ONLY`, `VISUAL_ONLY`, `CONFLICT`, `UNOBSERVABLE`, `"thoda sa"` approximate policy, and `PINCH` gesture handling.
- `api_examples.json` — Frozen request/response payload examples for all 7 endpoints (T+2 contract freeze reference).
