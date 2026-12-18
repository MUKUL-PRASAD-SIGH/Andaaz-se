# Andaaz Se — Three-Minute Demo Script & Verification Flow

| Time | Segment | What to Show | Key Proof Point |
|---|---|---|---|
| **0:00–0:20** | Problem framing | Written recipe vs real cooking frame | Written recipes drop *how* the cook knew something was ready and what "thoda sa" looked like. |
| **0:20–1:05** | Rights gate & Hindi transcript | Create session (`hi-IN`, consent + attribution), upload MP4 + keyframes, inspect `TranscriptSpan` words | Word timings and low-confidence flags (`इलायची` at `0.52`) are preserved verbatim from raw Transcribe JSON. |
| **1:05–1:35** | Temporal evidence timeline | Show `HEARD`, `SEEN`, `MATCH`, `REVIEW` timeline across `[start - 5s, end + 8s]` windows | Speech and action do not have to happen at the exact same second; `VISUAL_ONLY` pouring stays flagged for review. |
| **1:35–2:05** | Source traceability | Click a step card and jump to the exact video timestamp + frame ref | 100% of steps link to `transcriptRefs` / `frameRefs` or carry `EDITOR_ADDED`. |
| **2:05–2:32** | Honest uncertainty | Show `"थोड़ा सा"` + `PINCH` gesture and a `CONFLICT` / `SPEECH_ONLY` step | `normalizedValue: null`, `unit: null`; never invents teaspoons or grams. |
| **2:32–3:00** | Human approval & export | Edit/approve steps (`PATCH /v1/sessions/{id}/steps/{stepId}`), export Markdown/HTML with attribution, show AWS architecture & delete control | Reviewer control survives retries; attribution and immediate deletion stay intact. |

## Pre-Demo Verification Guardrails

- Pre-run one complete session before recording and keep a second clean fallback session ready.
- Never rely on a live external social video player.
- Only show actual AWS services/logs when demonstrating the deployed P4 path; keep synthetic fixtures clearly labelled.
