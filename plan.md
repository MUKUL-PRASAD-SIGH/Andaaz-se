# Andaaz Se — 36-Hour Execution Plan

> **Objective:** Ship one dependable end-to-end path: rights-cleared MP4 upload → timestamped transcript → timestamped frames → speech/visual evidence alignment → editable recipe → approval/export. Deploy on AWS and record a demo under three minutes.
>
> **Source:** Condensed and operationalised from the supplied *Andaaz Se Product Requirements Document v2.0*. The four-person ownership, T+ schedule, gates and execution protocol below are team-planning decisions. Product scope and policies remain aligned to the PRD.

## 1. Outcome and scope lock

### The 36-hour demo must prove

- A user uploads one rights-cleared MP4 (90–120 seconds maximum) with one primary narrator.
- The user selects one supported language: Hindi (`hi-IN`) or Indian English (`en-IN`).
- Browser-side extraction produces no more than 30–50 timestamped JPEG frames.
- Amazon Transcribe produces timestamped speech; the system preserves original word timings and confidence metadata.
- A vision-capable Amazon Bedrock model, orchestrated by Strands Agents, describes selected frames using observable facts only.
- The system aligns speech to a nearby visual context window and assigns one of six evidence labels.
- A user can inspect, edit and approve the generated recipe. Every step links to its evidence or is explicitly marked editor-added.
- The recipe preserves approximate amounts such as “thoda sa”; it does not invent grams, teaspoons, temperatures or times.
- The user can export privately and delete the session and its derived data.

### Hard boundaries

- **Inference only. Do not train or fine-tune a custom model during the hackathon.**
- One clip, one recipe, one selected language, one primary narrator, one reliable alignment path.
- Use an original clip with written creator permission, an appropriately licensed clip, or a clearly labelled synthetic fixture. Do not download arbitrary YouTube/Instagram content.
- No nutrition, allergy, food-safety or health claims.
- No exact quantities inferred from an uncalibrated gesture or a still frame.
- Do not cut rights/consent checks, uncertainty labels, source-to-step traceability, deterministic validation or human approval.

### Cut first if time slips

1. Secondary UI polish and nonessential animation.
2. Languages beyond the selected `hi-IN` or `en-IN` path.
3. Speaker diarisation.
4. PDF export (ship printable HTML or Markdown).
5. Full user accounts if a safe temporary-session approach is sufficient.
6. Automatic ingredient normalisation.

Never cut privacy, rights, evidence provenance, uncertainty handling or validation.

### Product direction beyond the MVP: Live Capture Companion

The live companion is a separate interaction model and is **not part of the PRD-aligned 36-hour MVP**. The MVP remains upload → batch transcription → sampled-frame analysis → evidence alignment → human review. A live prototype is a stretch only after the T+24 deployed-MVP gate passes, all release-critical work remains on track, and P4 confirms the AWS path. The default is to defer it. Full live audio/video understanding, reconnection handling and repeated in-cook questions belong to a later version.

If authorized as a stretch, keep it to one or two ambiguity types and a narrow prototype:

1. Before recording, explain that audio is streamed and selected frames may be analyzed; obtain explicit rights/processing consent. Record with browser `MediaRecorder`; stream audio to Amazon Transcribe Streaming and sample video frames periodically or around candidate events.
2. Treat partial transcript text as provisional. Do not trigger a question from a changing partial segment; use a completed segment or explicitly stable words. See [Amazon Transcribe streaming and partial results](https://docs.aws.amazon.com/transcribe/latest/dg/streaming-partial-results.html).
3. Send selected timestamped still frames for analysis through an image-capable Bedrock model; this is sampled-frame analysis, not continuous video understanding. See [Amazon Bedrock Converse image input](https://docs.aws.amazon.com/bedrock/latest/userguide/conversation-inference.html).
4. Let deterministic policy decide whether a useful detail remains unresolved. The model may propose a question, but it does not decide alone whether or when to interrupt.
5. Queue questions until a pause; let the cook open the prompt or answer, postpone or skip it. Never treat detected silence as proof the cook is free to respond or infer that a cooking action is safe to interrupt.
6. Store each answer as **cook-provided clarification** with its own answer timestamp and link to the original utterance/event. Preserve the original transcript and visual evidence unchanged; recipe steps must show that the added detail came from the cook. A clarification such as “one pinch” must not be silently converted into grams or teaspoons.

The stretch must not delay, weaken or replace MVP privacy, rights, provenance, uncertainty, validation or human-review gates. If any core gate is at risk, defer the live work.

---

## 2. Team structure and single-owner boundaries

Use the actual names in the team chat/repo, but keep these role IDs stable throughout the build.

| Owner | Accountable workstream | Owns | Explicitly does not own |
|---|---|---|---|
| **P1 — Frontend & media UX** | React app and browser media processing | Upload/rights UI, video preview, input validation, frame extraction, frame manifest, progress, evidence timeline, recipe editor, timestamp seeking, export UI | AWS Console, AWS credentials, infrastructure, AWS SDK setup or deployment |
| **P2 — AI & evidence logic** | Speech-to-event reasoning and prompt design | Transcript segmentation, event/cue extraction, time-window selection, frame ranking, vision/alignment prompts, six-label logic, quantity/gesture policy, gold annotations, model-independent tests | AWS account, IAM, infrastructure or cloud deployment |
| **P3 — Contracts, domain rules & QA** | Shared contracts and correctness | Pydantic/TypeScript schemas, API/OpenAPI contract, state machine, deterministic validator, local mocks/adapters, test suite, integration checklist, README and attribution | AWS Console, credentials, infrastructure or service configuration |
| **P4 — AWS platform & deployment** | **The only AWS owner** | AWS account access, region/quota checks, S3, IAM, API Gateway, Lambda, Transcribe, EventBridge, Bedrock access, Strands runtime integration, DynamoDB, CloudWatch, reconciler, Amplify, cost/security checks and deployment | Product/UI decisions or silently changing P1–P3 contracts |

### AWS access rule — non-negotiable

- P4 alone signs in to the AWS account, creates/modifies resources, manages credentials, configures services and deploys.
- P1–P3 develop locally against frozen contracts, mocks and fixtures.
- Never put AWS keys, account IDs or long-lived credentials in GitHub, frontend code or shared chat.
- Frontend receives only short-lived, object-scoped presigned URLs. It never receives AWS credentials.
- P4 shares endpoint URLs, resource configuration names, service smoke-test evidence and safe setup instructions—not secrets.

### Conditional live-companion ownership (stretch only)

| Owner | Added responsibility if the stretch is authorized |
|---|---|
| P1 | Browser recording, periodic/event-triggered frame capture, and a clarification UI with answer, postpone and skip actions. |
| P2 | Detect a bounded set of unresolved ambiguities and propose concise questions; wait for stable transcript evidence and keep model suggestions subject to deterministic policy. |
| P3 | Define a separate clarification contract with answer text, source, event link and answer timestamp; validate provenance through recipe synthesis and export. |
| P4 | Verify and own any Transcribe Streaming, Bedrock, S3 or other AWS configuration and service integration. P4 remains the sole AWS owner. |

P1–P3 still do not access AWS accounts, credentials, infrastructure or service configuration.

### Shared engineering rules

- P3 publishes the canonical contract by **T+2**. No silent field-name or enum changes after that.
- P1 and P2 work in parallel against typed contracts and local fixtures. P4 builds cloud adapters to those same contracts.
- Use feature branches and pull requests. No direct commits to `main` after T+2.
- Each owner writes unit tests for their module. P3 owns the consolidated regression run; P4 owns AWS service smoke tests.
- Each PR states: contract touched, tests run, screenshots/log evidence if applicable, and any integration impact.
- If a dependency is blocked for 30 minutes, its owner posts: **blocker → evidence → next action → fallback**. Do not hide a blocker until the next sync.

---

## 3. Target architecture and system-design decisions

### Logical architecture

```mermaid
flowchart TD
    U[User / React + TypeScript + Vite] -->|Create session| APIG[Amazon API Gateway]
    APIG --> SESS[Lambda: session API]
    SESS --> DDB[(DynamoDB: sessions / jobs / steps)]
    SESS -->|Short-lived scoped URLs| U
    U -->|MP4 + timestamped JPEG frames| S3[(Private Amazon S3)]
    U -->|Complete upload + frame manifest| APIG
    APIG --> START[Lambda: transcribe-start]
    START --> TR[Amazon Transcribe batch]
    S3 --> TR
    TR -->|Raw transcript JSON| S3
    TR --> EB[EventBridge job state event]
    EB --> WORK[Lambda: analysis worker]
    REC[Scheduled reconciler] -->|Check stuck Transcribe jobs| WORK
    WORK -->|Read transcript + selected frames| S3
    WORK --> STR[Strands Agent]
    STR --> BR[Amazon Bedrock vision model]
    WORK --> VAL[Deterministic Python validator]
    VAL --> DDB
    DDB --> APIG
    APIG --> U
    WORK --> CW[CloudWatch logs / metrics]
    APIG --> CW
    U --> AMP[AWS Amplify Hosting]
```

### Service responsibilities

| Layer | Components | Responsibility |
|---|---|---|
| Experience | React, TypeScript, Vite; Amplify Hosting | Upload, consent, progress, evidence timeline, editing/approval, timestamp playback and export |
| API/control plane | API Gateway + Lambda | Create session, presigned URLs, complete upload, status/recipe read, step edit and deletion |
| Object storage | Private S3 | Original MP4, sampled frames, raw transcript JSON and exports; separate prefixes |
| Metadata | DynamoDB single table | Sessions, transcript spans, frame metadata, observations, recipe steps, processing jobs and versions |
| Speech | Amazon Transcribe batch | Hindi/English transcription with word timestamps and confidence metadata |
| Orchestration | EventBridge + scheduled reconciler | React to Transcribe completion/failure and recover from missed events |
| Vision/reasoning | Amazon Bedrock + Strands Agents | Inspect selected timestamped images and synthesise structured evidence |
| Reliability/ops | Python validator + CloudWatch | Enforce evidence/quantity/timestamp rules; monitor stage failures and retries |

### Design decisions that make this more than a video-summary app

1. **Evidence provenance:** every recipe step carries transcript references, frame references, timestamps and an evidence label. Editor-created content is explicitly marked.
2. **Temporal context, not same-second matching:** inspect a window before, during and after an utterance. Initial heuristic: `[utterance start − 5s, utterance end + 8s]`; tune against the clip.
3. **Six-state evidence model:** `CORROBORATED`, `PARTIALLY_CORROBORATED`, `SPEECH_ONLY`, `VISUAL_ONLY`, `CONFLICT`, `UNOBSERVABLE`.
4. **Honest quantities:** preserve spoken approximations. Store `normalizedValue = null` and `unit = null` unless a measured value is spoken or a human enters it.
5. **Gesture-aware, not quantity-guessing:** record a clearly visible gesture class (pinch, small spoon, large spoon/ladle, handful, pour, sprinkle, scoop, unclear); never convert it into grams or teaspoons.
6. **Human approval:** draft → review → approve. Edits are versioned and protected by conditional writes; late retries cannot overwrite them.
7. **Auditable AI boundary:** retain raw Transcribe and model outputs separately from derived interpretation. Only validated structured JSON reaches the UI.
8. **Privacy by design:** private source media, scoped presigned URLs, least-privilege IAM, explicit consent/rights, attribution, retention expiry and immediate deletion.

### Reliability, scale and cost controls

- **Asynchronous processing:** API returns a session/job ID; never hold the request open for Transcribe or multimodal inference.
- **Idempotency:** derive deterministic job keys from `sessionId + stage + attempt`; conditionally start work only when no active job exists.
- **At-least-once/event resilience:** assume duplicate object/event delivery. Handlers must be idempotent. EventBridge Transcribe events are best-effort; reconciler checks long-running jobs with `GetTranscriptionJob`.
- **Bounded retries:** retry transient errors only, using exponential backoff + jitter. Do not retry invalid media, unsupported language or permission failures without user action.
- **S3 isolation:** use `incoming/`, `frames/`, `transcripts/`, `exports/` prefixes. Derived outputs must not retrigger input processing.
- **Frame/model budget:** 30–50 frames maximum; normal sampling every 2–3 seconds; denser 0.5–1 second sampling only near candidate events; resize/compress JPEGs; send small batches; cache frame descriptions.
- **Selective recomputation:** an edit should recompute only affected evidence windows where practical.
- **Concurrency safety:** version drafts and conditionally write. Human-reviewed edits win over background retries.
- **Observability:** structured CloudWatch logs include `sessionId` and `stage`; never log raw media, full transcripts, faces or private kitchen details.

---

## 4. Shared contracts and integration spine (freeze at T+2)

P3 owns the canonical schemas. P1, P2 and P4 consume them without inventing local variants.

### Core objects

**Session**

`sessionId`, `ownerId` or safe temporary token, `status`, `languageCode`, `sourceVideoKey`, `durationSec`, `rightsType`, `sourceUrl`, `attributionText`, `consentConfirmed`, `createdAt`, `retentionUntil`.

**Frame**

`timestampMs`, `frameKey`, `width`, `height`, `qualityLabel`, `checksum`.

**Transcript span**

`text`, `startMs`, `endMs`, `wordConfidence`, `languageCode`, `rawItemRef`. Preserve raw Transcribe JSON unchanged.

**Observation**

`frameRefs`, `visibleIngredients`, `visibleAction`, `textureCue`, `gestureClass`, `limitations`.

**Recipe step**

`stepId`, `order`, `instruction`, `transcriptRefs`, `frameRefs`, `evidenceLabel`, `quantity { spokenText, normalizedValue, unit, exactness }`, `cue`, `reviewStatus`, `version`.

**Allowed evidence labels**

`CORROBORATED | PARTIALLY_CORROBORATED | SPEECH_ONLY | VISUAL_ONLY | CONFLICT | UNOBSERVABLE`.

### API contract

| Method + path | Purpose | Owner split |
|---|---|---|
| `POST /v1/sessions` | Create session with language, rights and consent metadata | P3 contract; P4 implementation; P1 caller |
| `POST /v1/sessions/{id}/upload-url` | Return short-lived URL for one video/frame object | P3 contract; P4 implementation; P1 caller |
| `POST /v1/sessions/{id}/complete` | Validate video key + frame manifest + duration; begin async work | P3 contract; P4 implementation; P1 caller |
| `GET /v1/sessions/{id}` | Return stage, status, progress and safe retryable error | P3 contract; P4 implementation; P1 caller |
| `GET /v1/sessions/{id}/recipe` | Return recipe steps and evidence references | P3 contract; P4 implementation; P1 caller |
| `PATCH /v1/sessions/{id}/steps/{stepId}` | Edit/approve step using version/conditional write | P3 contract; P4 implementation; P1 caller |
| `DELETE /v1/sessions/{id}` | Mark deleting and remove source + derived data | P3 contract; P4 implementation; P1 caller |

### Processing state machine

`CREATED → UPLOADING → READY_TO_PROCESS → TRANSCRIBING → TRANSCRIBED → ANALYZING → DRAFT_READY → REVIEW_REQUIRED → APPROVED → EXPORTED`

Failure states include `FAILED_TRANSCRIPTION`, `FAILED_ANALYSIS`; deletion uses `DELETING → DELETED` with `CLEANUP_RETRY` if cleanup fails. Every transition must have a user-safe state/error and a retry policy.

### Sync checkpoints

| Time | Required outcome | Attendees |
|---|---|---|
| T+0 | Demo clip route, language, product owner/reviewer, MVP and clock confirmed | All |
| T+2 | Schemas, API paths, state enums, examples and repo ownership frozen | All |
| T+6 | UI upload contract, API and frame manifest agree | P1, P3, P4 |
| T+12 | Real MP4 upload + timestamped Transcribe output works | All |
| T+18 | Real Bedrock image inference + at least one evidence-linked span works | All |
| T+24 | Full recipe generated, persisted, edited and visible on deployed app | All |
| T+30 | Feature freeze; only P0/P1 defects accepted | All |
| T+34 | Demo rehearsal passes; backup session and submission assets ready | All |

If the T+2 contract gate slips, stop feature work and resolve it immediately. Parallel work without a shared contract creates rework.

---

## 5. The 36-hour schedule

Each row is a two-hour window. Parallel columns are independently owned; the gate column is the integration dependency. T+0 is the team's agreed start time.

### T+0 to T+12 — upload + transcription vertical slice

| Window | P1 — Frontend/media | P2 — AI/evidence | P3 — Contracts/QA | P4 — AWS only | Gate / dependency |
|---|---|---|---|---|---|
| **T+0–T+1** | Confirm user flow, screen list and clip format. | Confirm pipeline boundary and evidence labels. | Create repo, branch rules, task board and decisions log. | Verify account/region, Transcribe + Bedrock access/quota and Amplify availability. | All agree: one clip, one language, one narrator. |
| **T+1–T+2** | Create Vite app shell and route skeleton. | Define utterance/evidence JSON and prompt contract. | Freeze Pydantic + TypeScript contracts, API paths, states and enums. | Smoke-test service permissions; start infrastructure skeleton. | **BLOCKER GATE:** all four sign the schema/API contract. |
| **T+2–T+4** | Build upload, language, rights/consent and progress screens against mocks. | Implement deterministic transcript segmenter and time-window selector. | Implement state machine, validators and local fake adapters. | Create private S3, prefixes, encryption, least-privilege roles; implement session/upload-url API. | Parallel build; P1 manifest and P4 routes follow P3 contract. |
| **T+4–T+6** | Validate media metadata; implement browser frame extraction. | Build prompt fixtures and six-label decision logic; mock vision outputs. | Add contract/unit tests; validate frame manifest and completion payload. | Implement Lambda session/upload flow, API Gateway routes and DynamoDB session persistence. | **SYNC:** frame manifest matches contract; endpoints match frozen API. |
| **T+6–T+8** | Wire upload to session + presigned URLs; show progress. | Inspect real Transcribe JSON shape; adapt segmenter to it. | Test state transitions and invalid upload cases. | Wire S3 MP4 upload → Transcribe batch job; persist job name/status. | P4 gets first real Transcribe job; P1 uploads through deployed API. |
| **T+8–T+10** | Show transcript with word timestamps and confidence flags. | Map transcript events to frame windows; prepare agent input payload. | Add raw-output vs derived-output model and idempotency tests. | Configure Transcribe output prefix and EventBridge completion/failure rule. | Sequential: validate raw Transcribe output before visual reasoning. |
| **T+10–T+12** | Add frame rail and timestamp seek controls. | Complete Strands/Bedrock integration spec; test against mock output. | Validate transcript/frame refs and state/error display. | Implement completion handler + reconciler fallback; confirm transcript persistence. | **GATE T+12:** MP4 upload + timestamped transcript works on AWS. |

### T+12 to T+24 — vision, alignment and product integration

| Window | P1 — Frontend/media | P2 — AI/evidence | P3 — Contracts/QA | P4 — AWS only | Gate / dependency |
|---|---|---|---|---|---|
| **T+12–T+14** | Connect real transcript + frame manifest; show progress. | Smoke-test image-capable Bedrock model via P4 adapter; inspect 2–5 frames/window. | Test session/recipe response contracts against real API. | Verify Bedrock model/profile, region, quota and Strands multimodal payload. | **HARD GATE:** at least one real image inference succeeds. |
| **T+14–T+16** | Build HEARD, SEEN, MATCH and REVIEW timeline panels. | Implement evidence-window ranking and six labels; preserve offsets. | Implement deterministic quantity rules and schema validation. | Implement analysis worker: parse transcript, select S3 frames, call Strands/Bedrock, store raw + derived outputs. | P2 logic integrates into P4 worker; P3 validator is final authority. |
| **T+16–T+18** | Render step cards, badges/reasons, transcript quotes and frame links. | Tune factual observation prompts, visibility limits and “appears” language. | Seed gold annotations; run T-01 to T-09 on local/mock path. | Persist observations/steps in DynamoDB; expose GET recipe. | **GATE T+18:** one transcript span aligns to relevant real frame evidence. |
| **T+18–T+20** | Add edit, merge/split, flag and approve controls. | Enforce “thoda sa”/gesture policy; emit ambiguity metadata. | Implement version/conditional-write tests; ensure reviewed edits survive retries. | Implement PATCH step adapter with conditional DynamoDB writes and retry-safe job state. | Contract check: step ID, label, quantity, review status, evidence refs. |
| **T+20–T+22** | Add play-from-timestamp, beginner “what to look for”, amount labels. | Handle speech-only, visual-only, conflict and unobservable cases. | Test T-10 malformed JSON, T-11 duplicate event, T-13 upload retry, T-14 unsupported language. | Add bounded retries/backoff, safe error mapping, structured logs without sensitive data. | **GATE T+22:** core states render safely; raw model text never reaches UI. |
| **T+22–T+24** | Wire happy path and private export/print view. | Tune only the demo clip; cache frame descriptions and inspect misses. | Run integration suite; reconcile state machine and acceptance criteria. | Wire delete cleanup, DynamoDB TTL and S3 deletion; deploy integrated app to Amplify. | **GATE T+24:** one clip creates an editable evidence-linked recipe on deployed app. |

### T+24 to T+36 — test, freeze, polish and submit

| Window | P1 — Frontend/media | P2 — AI/evidence | P3 — Contracts/QA | P4 — AWS only | Gate / dependency |
|---|---|---|---|---|---|
| **T+24–T+26** | Fix walkthrough defects; add visible failure/unsupported states. | Review gold alignment; target ≥80% on preselected easy events. | Run T-01–T-15; track pass/fail and severity. | Inspect CloudWatch failures, throttles, Lambda timeouts and service quotas. | No new features; P0 defects first. |
| **T+26–T+28** | Run one unassisted user journey; improve labels/affordances. | Review quantities, frame claims and uncertainty labels. | Test edit-vs-retry race, delete-mid-job and duplicate-event handling. | Verify IAM scopes, S3 public-access block/encryption, URL expiry and API ownership checks. | **Security/privacy gate:** no public source objects or exposed keys. |
| **T+28–T+30** | Cross-browser smoke test; verify timestamp seeking. | Fix only high-impact prompt/selection issues; then freeze prompts. | Write README, architecture notes, fixture annotations and attribution. | Freeze infrastructure; verify retention, deletion path and cost usage. | **FEATURE FREEZE at T+30.** |
| **T+30–T+32** | Polish screens, loading states and evidence labels. | Prepare a clear partial/conflicting evidence example. | Clean-environment install/smoke test; verify repo and tests. | Deploy final commit; verify public app and backend endpoints. | Deploy from the release commit. |
| **T+32–T+34** | Rehearse exact demo path; capture backup screenshots. | Check every narrated AI claim against source clip. | Run final acceptance; verify consent, attribution and deletion. | Keep pre-run + clean fallback sessions; monitor logs during rehearsal. | **DEMO FREEZE:** no risky code changes. |
| **T+34–T+36** | Record video under 3 minutes; verify playback/audio. | Support narration for temporal alignment + uncertainty. | Final README, diagram, test summary and submission. | Confirm deployed link, truthful AWS service claims and no secrets in repo. | **SUBMISSION READY:** repo + link + write-up + video. |

---

## 6. Test plan and release gates

P3 maintains the test ledger. P1 owns UI/media tests, P2 owns AI/evidence tests, and P4 owns AWS service/infrastructure smoke tests. All four attend the T+12, T+18, T+24, T+30 and T+34 gates.

### PRD test matrix

| ID | Scenario | Expected behaviour | Primary owner |
|---|---|---|---|
| **T-01** | Clear Hindi narration + visible stirring | `hi-IN` transcript with timestamps; corroborated only if frames agree | P2 + P3 |
| **T-02** | “Thoda sa elaichi” + visible pinch | Approximate amount; `PINCH` gesture; no grams/teaspoons | P2 |
| **T-03** | “Thoda sa” + hand off-screen | Approximation preserved; gesture not visible; review required | P2 + P1 |
| **T-04** | Milk addition visible but not spoken | `VISUAL_ONLY`; no silent instruction generation | P2 |
| **T-05** | Milk addition spoken but not visible | `SPEECH_ONLY`; visual-unverified badge | P2 + P1 |
| **T-06** | Speech says spoon; frame shows handful | `CONFLICT`; human review required | P2 + P3 |
| **T-07** | Low-confidence ingredient word | Highlight token and permit correction | P1 + P2 |
| **T-08** | No audio track | Clear no-audio state; visual-only/manual path or ask for another clip | P1 + P3 |
| **T-09** | No usable frames | Speech-only result; visual evidence unavailable | P1 + P2 |
| **T-10** | Bedrock returns malformed JSON | Validator rejects; one repair attempt; no malformed save | P3 + P4 |
| **T-11** | Duplicate Transcribe completion event | One analysis execution/result | P3 + P4 |
| **T-12** | User deletes session during analysis | Worker stops persisting; source + derived files cleaned | P3 + P4 |
| **T-13** | Upload interrupted | Session recoverable; retry available | P1 + P4 |
| **T-14** | Unsupported language | Explain MVP languages; do not fabricate translation | P1 + P3 |
| **T-15** | Creator attribution required | Attribution visible in export/demo and stored with session | P1 + P3 |
| **Race** | User edits while retry/recompute is pending | Human edit persists; late worker result cannot overwrite | P3 + P4 |
| **Security** | Inspect IAM, S3, API ownership, logs and browser bundle | Private bucket, scoped URLs, least privilege, no secrets or sensitive logs | P4 |

### PRD success metrics

| Metric | Target | How to verify |
|---|---|---|
| Step traceability | **100%** of generated steps have transcript refs or explicit `editor-added` label | Automated output JSON check |
| Event alignment precision | **≥80%** on preselected, manually annotated easy demo events | Gold-set manual review; not a general benchmark |
| Quantity hallucination | **0 invented numeric quantities** on the gold set | Validator + manual inspection |
| Conflict/ambiguity flagging | **100%** of seeded conflicts/ambiguous events labelled for review | T-03 and T-06 |
| Reviewer edit persistence | **100%** of edits survive retries/recomputation | Conditional-write/race test |
| Unassisted completion | One person outside the team uploads, reviews one step and exports without developer help | Observed walkthrough |
| Processing time | A few minutes for a short clip, with stage-by-stage progress | Timed run; no fixed SLA promised |

### Definition of done

- [ ] A real MP4 or clearly labelled synthetic fixture uploads to private S3.
- [ ] Selected language is passed to Transcribe.
- [ ] Transcript words retain source timestamps.
- [ ] Frame timestamps match the original media timeline (actual seek time recorded).
- [ ] At least one transcript span aligns to relevant frame evidence.
- [ ] Evidence labels and reasons are visible and understandable.
- [ ] “Thoda sa” remains approximate; no ungrounded numeric conversion.
- [ ] Recipe step seeks to the original video timestamp.
- [ ] Edits persist and are not overwritten by retries.
- [ ] Session deletion removes source and derived data.
- [ ] Licence/permission and attribution are reflected in submission materials.
- [ ] Deployed link, public repo, README, architecture, test summary and under-three-minute demo are ready.

---

## 7. Demo run-of-show (under 3 minutes)

| Time | Show | Message |
|---|---|---|
| **0:00–0:20** | Problem + sample recipe/video frame | A written recipe loses how a cook knew something was ready. |
| **0:20–1:05** | Upload + timestamped Hindi transcript | Transcribe preserves spoken words, timing and confidence metadata. |
| **1:05–1:35** | Frame rail + speech-to-action timeline | The system checks before/after context because speech and action may not happen at the same second. |
| **1:35–2:05** | Click a recipe step and jump to source video | Every step is traceable to the original evidence. |
| **2:05–2:32** | “Thoda sa” + gesture/ambiguous example | We never invent a teaspoon; uncertainty stays visible. |
| **2:32–3:00** | Edit/approve/export + architecture/attribution end card | Human review; show the real AWS path and credit the clip creator/licence. |

### Demo guardrails

- Use one short local test clip already uploaded; do not depend on a live external video player.
- Pre-run analysis once and keep a second clean fallback session ready.
- Show actual AWS services/log evidence; do not fake API responses.
- Clearly label synthetic footage if used. Never present it as an authentic family recording.
- Say “pinch-like gesture observed” only when frames clearly support it; do not claim measurement.
- Include one uncertainty/failure example. Responsible abstention is part of the product.

---

## 8. Owner checklists

### P1 — Frontend & media UX

- [ ] Rights, consent and language are required before processing.
- [ ] MP4 type/duration validation and local video preview work.
- [ ] Frame sampler records actual seek timestamps and stable manifest keys.
- [ ] Portrait/orientation and seek failures are handled.
- [ ] Upload and processing progress, errors and retry actions are clear.
- [ ] Evidence timeline shows transcript, frames, labels and reasons.
- [ ] Clicking a step seeks the original video.
- [ ] Edit/review/approve states are clear.
- [ ] Private export includes required attribution.
- [ ] No AWS SDK, credentials or direct AWS account access in frontend work.
- [ ] Stretch only: live capture and queued clarification controls are built only after authorization; the cook can postpone or skip every question.

### P2 — AI & evidence logic

- [x] Transcript segmenter preserves word timestamps and low-confidence spans in the mock Transcribe batch path.
- [x] Context window retrieves frames before/during/after utterance; no same-second assumption.
- [x] Vision prompt reports visible facts, texture impressions and visibility limits only.
- [x] Six evidence labels are implemented; conflict/unknown is never silently resolved.
- [x] “Thoda sa” remains approximate; gestures never become grams/teaspoons.
- [x] Original-language transcript text and word timings are preserved; no translation is substituted.
- [x] Mock transcript/frame/observation fixtures and unit/system tests are ready.
- [ ] Add rights-cleared clip-specific gold annotations and evaluate alignment; waiting for P1's demo clip/frame manifest and P4's real transcript output.
- [ ] Adapt internal P2 records to P3's frozen shared schema and integrate its validation/repair flow; waiting for P3's contract and P4's worker interface. Malformed mock observations are currently rejected safely.
- [x] No custom training/fine-tuning during the hackathon.
- [ ] Stretch only: ambiguity triggers use completed/stable transcript evidence; deterministic policy controls question eligibility; cook answers remain separate from original speech and model observations.

#### P2 progress and handoffs (2026-12-18)

The independent mock reasoning engine is complete on `feat/ai-evidence-engine`. The current suite passes **34 unit tests and 1 mock system test**. Remaining integration work is waiting on named handoffs:

| Work item | Status | Waiting on / next action |
|---|---|---|
| Mock segmenter, frame selector, vision prompt/parser, six-label classifier and quantity policy | **Complete** | Replace mock hints with actual clip/service data during integration. |
| Canonical schema mapping and validator integration | **Pending** | P3 to publish frozen Pydantic/TypeScript schemas and validator interface; P2 then maps its internal records without changing shared schemas. |
| Real frame-window evaluation and clip-specific gold annotations | **Pending** | P1 to provide the rights-cleared demo clip and frame manifest (`timestampMs`, `frameKey`, dimensions, quality labels and duration). |
| Real Transcribe/Bedrock path and end-to-end alignment | **Pending** | P4 to provide actual Transcribe JSON and a working Bedrock/Strands adapter; only P4 configures AWS. |
| ≥80% selected-event alignment target and full demo-clip evidence-linked steps | **Pending after handoffs** | P2 annotates/evaluates the real clip after P1/P3/P4 inputs are available; mock results do not count toward this target. |
| Live Capture Companion | **Deferred stretch** | Out of the MVP; consider only after the T+24 gate and if release work remains on track. |
| Pull request creation | **Blocked by integration permissions** | GitHub connector returned 403 when creating PRs. Feature branch is pushed; see the compare page in [the P2 progress report](docs/person-b-progress.md). |

See [Person B progress report](docs/person-b-progress.md) for module interfaces, commit history, exact test commands/results and pending handoff details.

### P3 — Contracts, backend domain rules & QA

- [ ] API and data contracts frozen at T+2 in `packages/shared`.
- [ ] State machine covers success, failure, retry, deletion and review.
- [ ] Validator checks timestamps, evidence refs, enums and quantity policy.
- [ ] Tests T-01 through T-15 plus edit-vs-retry regression pass.
- [ ] Raw service outputs are separate from derived interpretation.
- [ ] README, architecture, fixture gold annotations, attribution and test summary are ready.
- [ ] No AWS Console/credentials/infrastructure access.
- [ ] Stretch only: clarification answers have explicit cook-provided provenance, their own timestamps, and links to the source event; tests ensure they do not overwrite transcript or visual evidence.

### P4 — AWS only

- [ ] Private S3 bucket with Block Public Access, encryption and separate prefixes.
- [ ] Least-privilege IAM; no long-lived credentials exposed to frontend; no secrets in GitHub.
- [ ] API Gateway/Lambda session, upload URL, completion, status, recipe, patch and delete paths work.
- [ ] Transcribe batch job, EventBridge completion/failure rule and scheduled reconciler work.
- [ ] Bedrock image call + Strands runtime work in selected region/profile; quota and routing caveat checked.
- [ ] DynamoDB state/steps/jobs, conditional writes, TTL and explicit cleanup work.
- [ ] CloudWatch logs/metrics include session ID + stage but no private media/transcript content.
- [ ] Amplify deployment works; cost, retention and deletion controls reviewed.
- [ ] Only P4 handles AWS sign-in, credentials, resources and deployment.
- [ ] Stretch only: verify streaming language/region/quota and integration feasibility before committing to a live prototype; P4 alone configures and operates AWS services.

### Demo asset + submission

- [ ] One 60–90 second rights-cleared clip or clearly labelled synthetic fixture is ready.
- [ ] Permission/licence and consent cover private processing and recorded public demo.
- [ ] Attribution appears in UI/demo/README where required.
- [ ] No unauthorised social-video download.
- [ ] One pre-run session and one clean fallback session are ready.
- [ ] Demo does not depend on a live external video player.
- [ ] Three-minute video, deployed link, public repository, README, architecture and write-up are submitted.

---

## 9. Decisions to close by T+2

- [ ] Select demo route: **A)** creator permission, **B)** exact CC BY 4.0/public-domain asset with rights checked, or **C)** clearly labelled synthetic fixture.
- [ ] Select one MVP language: `hi-IN` or `en-IN`.
- [ ] Confirm temporary session token vs user accounts.
- [ ] P4 confirms Bedrock image-model access, quota, region and inference routing.
- [ ] Choose printable HTML or Markdown export.
- [ ] Set retention period (PRD suggests 30 days as a default example) and verify deletion.
- [ ] Name product owner and final recipe reviewer.
- [ ] Live companion is out of MVP by default; decide only at the T+24 gate whether a one- or two-ambiguity prototype is feasible without delaying release-critical work.

## 10. Blocker / fallback policy

| Blocker | Immediate action | Safe fallback |
|---|---|---|
| Creator clip unavailable | Request original source + written permission immediately | Use a clearly labelled synthetic fixture or a verified licensed/public-domain file |
| Transcribe Hindi path unavailable | P4 verifies service/region support; P1/P2 check English clip | Switch the single demo clip to `en-IN`; do not silently translate |
| Bedrock image access/quota fails | P4 smoke-tests model/profile and checks quota/region | Use another accessible image-capable Bedrock model if available; if no real visual inference works, do not claim visual alignment is complete |
| EventBridge event missed | P4 checks job state with scheduled reconciler | Reconcile via `GetTranscriptionJob`; keep handler idempotent |
| Vision output malformed | P3 validator rejects and allows one repair attempt | Mark analysis failed/needs review; preserve raw output |
| Time is running out | Freeze features at T+30 | Ship one reliable clip/language path; retain consent, provenance, uncertainty and human approval |
| Live companion service, latency or interruption flow is not ready | P4 checks AWS feasibility; P1–P3 keep the core release on track | Defer the stretch; do not simulate live inference or present it as shipped |

---

## 11. Live Capture Companion — optional stretch specification

This section records the future-facing interaction and acceptance checks. It does not change the current MVP definition of done, release gates or demo claims. The prototype is considered only after the T+24 gate and is abandoned if it threatens core acceptance, security review or rehearsal.

### Example interaction

1. The cook records a clip while speech is transcribed and a small set of timestamped frames is sampled.
2. A stable utterance such as “thoda sa elaichi” is linked to the relevant visual context.
3. If the MVP policy identifies an actionable ambiguity, the system queues one short question (for example, “What amount did you add?”).
4. At a pause, the cook can answer, postpone or skip. The response is stored as cook-provided evidence with its own capture time and a link to the utterance.
5. Recipe synthesis can use that answer while retaining the original wording and visibly marking the clarification source.

### Stretch checks (not MVP release gates)

- [ ] Explicit live-processing consent is recorded before streaming; stopping/deleting a session removes its source, transcript, sampled frames and clarification answers under the session's retention/deletion policy.
- [ ] Provisional transcript revisions cannot create duplicate or premature questions; finalized segments are deduplicated.
- [ ] A seeded quantity ambiguity can produce at most one useful clarification question, with no numeric amount inferred from a gesture or frame.
- [ ] The cook can answer, postpone or skip; queued questions are not presented as a safety judgment about the cooking activity.
- [ ] The original utterance, sampled-frame observations and cook answer remain separately identifiable and timestamped in the reviewed recipe/export.
- [ ] If streaming or selected-frame inference fails, recording can finish and the clip can fall back to the existing asynchronous MVP workflow.

---

**Product principle:** Preserve, do not pretend. Every instruction should show its source; every uncertain quantity should stay uncertain; and every public demo should respect the people and creators behind the footage.
