# Andaaz Se

**Every recipe has a story.**

Andaaz Se turns a short, rights-cleared cooking video into a beginner-friendly, evidence-linked recipe. It preserves four things together: what the cook **said**, what the video **shows**, **when** each event happened, and what remains **uncertain**.

> **This is not a generic “video in, recipe out” chatbot.** The core capability is a provenance-preserving timeline that links spoken instructions to nearby visible cooking events—even when narration happens before or after the action—and keeps approximate quantities approximate.

## Why Andaaz Se?

Written recipes often lose the practical knowledge that makes a dish repeatable: what the cook's hands did, how an ingredient looked before the next step, when to continue, and what “thoda sa” meant in the original context. A transcript alone cannot show the action; a video summary alone cannot preserve the exact words.

Andaaz Se connects both evidence streams and makes the result reviewable.

## Product principles

- **HEARD:** preserve the original spoken words and transcript timestamps.
- **SEEN:** describe only observable ingredients, actions, gestures and appearance cues from timestamped frames.
- **INFERRED:** make cautious interpretations only when the speech and video support them.
- **Uncertainty stays visible:** ambiguous or conflicting evidence is labelled, not silently resolved.
- **Human remains in control:** generated steps are drafts that can be edited and approved.
- **No invented measurements:** “thoda sa” stays approximate. An uncalibrated gesture is never converted into grams or teaspoons.

## MVP scope

| Item | MVP boundary |
|---|---|
| Input | One MP4 cooking clip, maximum 90–120 seconds |
| Narration | One primary narrator |
| Language | One selected language: Hindi (`hi-IN`) or Indian English (`en-IN`) |
| Frames | 30–50 timestamped JPEGs maximum; usually one every 2–3 seconds |
| Vision | Selected frames only; denser sampling around candidate actions when useful |
| Output | One evidence-linked recipe with editable steps |
| Review | Human review and approval before final export |
| Processing | Asynchronous, stage-by-stage; no fixed latency SLA |

### Out of scope for this hackathon MVP

- Custom model training or fine-tuning.
- Real-time cooking guidance or continuous live-camera analysis.
- Public recipe social network, meal planner or nutrition tracker.
- Exact grams, teaspoons, temperatures or cooking times inferred from uncalibrated video.
- Food-safety, allergy, nutrition or health advice.
- Languages beyond the selected MVP language unless separately tested.

## Key differentiators

1. **Evidence provenance:** every recipe step stores its transcript quote, timestamps, frame references and evidence label. A step without source evidence is explicitly marked editor-added.
2. **Temporal alignment:** the system inspects context before, during and after an utterance. It does not assume the cook speaks at the exact moment an action occurs.
3. **Six evidence states:** `CORROBORATED`, `PARTIALLY_CORROBORATED`, `SPEECH_ONLY`, `VISUAL_ONLY`, `CONFLICT`, `UNOBSERVABLE`.
4. **Honest quantity handling:** approximate spoken amounts remain approximate; numeric value and unit stay null unless a measured value is spoken or entered by a human.
5. **Gesture-aware, not quantity-guessing:** a clearly visible pinch, spoon, handful, pour, sprinkle or scoop may be recorded as a gesture, but it is not converted to a standard measurement.
6. **Human-in-the-loop editing:** users can edit, merge, split, flag and approve steps. Background retries cannot overwrite reviewed edits.
7. **Auditable AI:** raw Amazon Transcribe and model outputs are stored separately from the derived recipe. Only schema-validated data reaches the UI.
8. **Privacy and rights by design:** private source storage, consent/rights capture, attribution, deletion and retention controls.

## User workflow

1. Create a recipe session and select `hi-IN` or `en-IN`.
2. Upload a short MP4, confirm rights to process it, and confirm required consent.
3. Preview the video. The browser extracts timestamped keyframes locally.
4. Upload the original video and keyframes to private Amazon S3 using short-lived presigned URLs.
5. Amazon Transcribe processes the MP4 and returns timestamped speech data.
6. The analysis stage selects frame windows around speech events and asks a vision-capable model to describe only visible evidence.
7. Alignment logic compares the spoken instruction with the nearby visible observations and assigns an evidence label.
8. Deterministic validation checks timestamps, evidence references, schema and quantity rules.
9. The user reviews, edits and approves the recipe, then exports it privately.
10. The user can delete the session and its source/derived data.

## Architecture

The system uses an **asynchronous, event-driven serverless pipeline**. The API creates a session and returns quickly; long-running transcription and vision work happens in background stages.

```mermaid
flowchart TD
    USER[User] --> WEB[React + TypeScript + Vite]
    WEB -->|Session / status / recipe APIs| APIG[Amazon API Gateway]
    APIG --> API[Lambda: session API]
    API --> DB[(Amazon DynamoDB)]
    API -->|Short-lived scoped URLs| WEB
    WEB -->|MP4 + timestamped JPEGs| S3[(Private Amazon S3)]
    WEB -->|Complete upload + manifest| APIG
    APIG --> START[Lambda: transcribe-start]
    START --> TRANS[Amazon Transcribe batch]
    S3 --> TRANS
    TRANS -->|Raw transcript JSON| S3
    TRANS --> EB[Amazon EventBridge]
    EB --> WORK[Lambda: analysis worker]
    TIMER[Scheduled reconciler] -->|Recover missed / stuck jobs| WORK
    WORK -->|Read raw transcript + selected frames| S3
    WORK --> STRANDS[Strands Agent]
    STRANDS --> BEDROCK[Amazon Bedrock vision-capable model]
    WORK --> VALIDATE[Deterministic Python validator]
    VALIDATE --> DB
    DB --> APIG
    APIG --> WEB
    WEB --> HOST[AWS Amplify Hosting]
    API --> CW[Amazon CloudWatch]
    WORK --> CW
```

### AWS service responsibilities

| AWS component | Responsibility | Why it is used |
|---|---|---|
| **AWS Amplify Hosting** | Hosts the React web application | Public demo URL and straightforward frontend deployment |
| **Amazon API Gateway** | Exposes session and recipe APIs | One controlled API entry point |
| **AWS Lambda** | Session API, upload signing, Transcribe start, completion handling, analysis and deletion | Serverless, event-triggered processing without managing servers |
| **Amazon S3** | Stores MP4, keyframes, raw transcript JSON and exports | Durable object storage; private-by-default media handling |
| **Amazon Transcribe** | Batch audio transcription | Original speech with word timestamps and confidence metadata |
| **Amazon EventBridge** | Receives Transcribe job completion/failure events | Event-driven progression instead of long polling |
| **Amazon Bedrock** | Vision-capable model inference on selected frames | Visual observations of ingredients, actions, texture and visibility limits |
| **Strands Agents** | Coordinates evidence analysis and synthesis | Structured multimodal agent workflow with explicit tools |
| **Amazon DynamoDB** | Stores sessions, transcript spans, frame metadata, observations, steps and jobs | Fast key-based lookups and conditional updates |
| **Amazon CloudWatch** | Structured logs, metrics and alarms | Operational visibility and debugging |

> **Region/model note:** the source PRD proposes `ap-south-1` for storage and Transcribe, subject to actual account/service availability. The model identifier and inference profile must be configuration, not hard-coded assumptions. APAC cross-Region inference may route outside Mumbai; verify model access, quota and data-residency expectations before using private footage.

### Reliability and system-design choices

- **Async API:** API requests create jobs and return IDs; the UI polls session status rather than waiting for long model calls.
- **Idempotent workers:** deterministic job identity from session/stage/attempt prevents duplicate work when events are delivered more than once.
- **Event recovery:** EventBridge delivery is best-effort; a scheduled reconciler checks long-running Transcribe jobs with `GetTranscriptionJob`.
- **Bounded retry:** exponential backoff with jitter for transient failures; no retry loop for invalid files, unsupported languages or permission failures.
- **S3 prefix isolation:** `incoming/`, `frames/`, `transcripts/`, `exports/` keep derived writes from re-triggering input processing.
- **Conditional writes:** draft versions and conditional DynamoDB updates protect reviewer edits from late worker results.
- **Cost control:** 30–50 frames maximum, compressed JPEGs, small vision batches, cached frame descriptions and selective recomputation.
- **Observability:** log `sessionId` and processing `stage`; never log raw video, full transcript text, faces or private kitchen details.

## Evidence labels

| Label | Meaning | User-facing treatment |
|---|---|---|
| `CORROBORATED` | Spoken instruction and visible action/cue agree in the context window | Speech + video match |
| `PARTIALLY_CORROBORATED` | Some cue is visible but transition/action/timing is uncertain | Partial match; review suggested |
| `SPEECH_ONLY` | Instruction is spoken but not visually shown | Heard, not visually verified |
| `VISUAL_ONLY` | Action is visible but not spoken | Seen, not spoken; do not turn into an instruction without review |
| `CONFLICT` | Transcript and frames appear inconsistent | Review conflict; never silently choose one |
| `UNOBSERVABLE` | No usable frame, low quality, occlusion or off-screen action | Not enough visual evidence |

## Quantity and uncertainty policy

Examples:

| Evidence | Allowed output | Not allowed |
|---|---|---|
| “Do chammach ghee” | Preserve “2 spoons” as spoken | Assume a standard spoon volume |
| “Thoda sa elaichi” | “A little cardamom”; approximate | Convert to 1 tsp or a number of grams |
| Pinch clearly visible, no spoken amount | Record `PINCH` gesture | Infer grams or teaspoons |
| Hand obscured/off-screen | Mark gesture unclear/not visible | Guess the gesture |
| Speech says spoon, frame suggests handful | `CONFLICT`; require review | Silently choose one evidence stream |

## API overview

The exact schemas and OpenAPI contract are owned by P3 and must be frozen before parallel integration.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/v1/sessions` | Create a session with language, rights and consent metadata |
| `POST` | `/v1/sessions/{id}/upload-url` | Get a short-lived upload URL for one video or frame object |
| `POST` | `/v1/sessions/{id}/complete` | Finalise upload and start asynchronous processing |
| `GET` | `/v1/sessions/{id}` | Read processing stage, status, progress and safe error state |
| `GET` | `/v1/sessions/{id}/recipe` | Read validated recipe steps and evidence references |
| `PATCH` | `/v1/sessions/{id}/steps/{stepId}` | Edit or approve a step using version/conditional-write protection |
| `DELETE` | `/v1/sessions/{id}` | Delete source media, derived objects and metadata |

### Processing states

`CREATED → UPLOADING → READY_TO_PROCESS → TRANSCRIBING → TRANSCRIBED → ANALYZING → DRAFT_READY → REVIEW_REQUIRED → APPROVED → EXPORTED`

Failure states include `FAILED_TRANSCRIPTION` and `FAILED_ANALYSIS`. Deletion uses `DELETING → DELETED`, with `CLEANUP_RETRY` if cleanup fails.

## Repository structure

The planned structure follows the PRD. Adjust only through an agreed team change:

```text
andaaz-se/
├── apps/
│   └── web/                 # React + TypeScript + Vite frontend
├── services/
│   ├── api/                 # API Gateway Lambda handlers (AWS-owned by P4)
│   └── processor/           # Strands agent + alignment/validation integration
├── packages/
│   └── shared/              # Shared TypeScript/Pydantic contracts
├── infra/
│   └── template.yaml        # AWS SAM or CDK infrastructure (P4 only)
├── fixtures/
│   └── synthetic-demo/      # Labelled demo media + gold annotations
├── docs/
│   ├── architecture.md
│   ├── attribution.md
│   └── demo-script.md
├── plan.md                  # 36-hour team execution plan
└── README.md
```

## Development and ownership model

Four people work in parallel, but **only P4 owns the AWS account and cloud resources**.

| Person | Ownership | Deliverables |
|---|---|---|
| **P1 — Frontend & media UX** | React UI + browser media sampling | Upload/rights flow, preview, frame manifest, progress, timeline, editor, playback and export |
| **P2 — AI & evidence** | Speech-to-event alignment and prompt logic | Transcript segmenter, time-window selection, vision/alignment prompts, six labels, quantity policy, gold annotations |
| **P3 — Contracts & QA** | Contracts, state machine and correctness | Shared schemas, API contract, deterministic validator, local mocks, test suite, integration checklist, docs/attribution |
| **P4 — AWS only** | AWS account, services and deployment | S3, IAM, API Gateway, Lambda, Transcribe, EventBridge, Bedrock/Strands runtime, DynamoDB, CloudWatch, reconciler and Amplify |

Rules:

- Freeze the shared schema/API contract at T+2.
- P1 and P2 build in parallel against contracts and local mocks; P4 adapts AWS services to the same contract.
- P3 owns the consolidated regression run; P4 owns cloud service smoke tests.
- Only P4 signs in to AWS, manages credentials, modifies resources or deploys.
- Never commit secrets, AWS keys or account IDs. Never expose long-lived credentials to the browser.

See [`plan.md`](plan.md) for the two-hour work windows, dependencies, sync gates, detailed owner checklists and the complete test matrix.

## Testing and acceptance targets

The demo regression suite should cover:

- Clear Hindi narration with visible action.
- “Thoda sa” with a visible pinch and with the hand off-screen.
- Visual-only and speech-only events.
- Transcript/video conflicts.
- Low-confidence transcript words.
- No audio and no usable frames.
- Malformed model JSON, duplicate completion event and interrupted upload.
- Unsupported language.
- Deletion during analysis and required attribution.
- Reviewer edit racing with retry/recomputation.

Target metrics for the small, preselected demo gold set:

| Metric | Target |
|---|---:|
| Step traceability | 100% |
| Event alignment precision | ≥80% |
| Invented numeric quantities | 0 |
| Seeded conflict/ambiguity flagging | 100% |
| Reviewer edits surviving retries | 100% |

The ≥80% alignment target applies only to preselected, manually annotated demo events; it is not a claim of general model accuracy.

## Demo content, rights and privacy

Use one of these input routes:

1. An original creator clip with written permission for AI processing and recorded hackathon demo use.
2. An exact CC BY 4.0/public-domain file whose file-specific licence, attribution and third-party rights have been checked.
3. A clearly labelled synthetic storyboard/voice fixture if a real permitted clip is unavailable.

Do not assume a publicly viewable YouTube or Instagram video can be downloaded or reused. Prefer obtaining the original file from the creator. Do not claim synthetic footage is an authentic family recording.

Required controls:

- Record rights type (`own`, `creator_permission`, `licensed`), source URL and attribution where applicable.
- Confirm consent before processing; ownership of a file does not automatically establish consent from people shown/heard.
- Keep source footage private by default; S3 Block Public Access stays enabled.
- Use short-lived, object-scoped presigned URLs, TLS and encryption at rest.
- Validate owner/session access on every request.
- Keep raw service output separate from derived output.
- Do not log raw media, full transcripts, face descriptions or private kitchen details.
- Support immediate session deletion and a retention TTL safety net.
- Do not use uploaded footage to train or fine-tune models.

## Three-minute demo sequence

| Time | What to show | What to explain |
|---|---|---|
| 0:00–0:20 | Problem + recipe/video frame | A recipe often loses how the cook knew something was ready. |
| 0:20–1:05 | Upload + timestamped Hindi transcript | Transcribe preserves words, timings and confidence metadata. |
| 1:05–1:35 | Frame rail + evidence timeline | The system checks nearby context because speech can lead or follow the action. |
| 1:35–2:05 | Click a step and jump to the original video | Every step is traceable to source evidence. |
| 2:05–2:32 | “Thoda sa” + gesture/ambiguity state | The app does not invent a teaspoon; uncertain evidence stays explicit. |
| 2:32–3:00 | Edit/approve/export + architecture/attribution | A human approves the result; show the actual AWS services and credit the source. |

Before recording, pre-run one session and keep a clean fallback session ready. Do not depend on a live external video player. Show actual AWS execution; never fake service responses.

## Build plan

The 36-hour schedule is maintained in [`plan.md`](plan.md). Key integration gates:

| Gate | Required proof |
|---|---|
| T+2 | Shared schemas, API paths, states and response examples frozen |
| T+12 | Real MP4 upload + timestamped Transcribe output works end-to-end |
| T+18 | Real Bedrock image inference + at least one evidence-linked span works |
| T+24 | Deployed app produces an editable, persisted evidence-linked recipe |
| T+30 | Feature freeze; only critical fixes |
| T+34 | Demo rehearsal and fallback session ready |
| T+36 | Submission-ready repo, deployed link, write-up and demo video |

## Local Contracts, Mock API & QA Verification (P3)

Frozen integration contracts and deterministic validation live on branch `person3`:

- **Shared contracts:** [`packages/shared/openapi.yaml`](packages/shared/openapi.yaml), [`packages/shared/python/andaaz_shared/`](packages/shared/python/andaaz_shared/), and [`packages/shared/ts/`](packages/shared/ts/).
- **Validator & domain engine:** [`services/processor/andaaz_processor/`](services/processor/andaaz_processor/).
- **Local mock API & fake AWS adapters:** [`services/api/local_mock/`](services/api/local_mock/).
- **Synthetic fixtures & P3 docs:** [`fixtures/synthetic-demo/`](fixtures/synthetic-demo/) and [`docs/`](docs/).

Run the full local QA check suite (`ruff`, `mypy --strict`, `pytest`, `tsc --noEmit`):

```powershell
.\scripts\verify_p3.ps1
```

Start the local contract-compliant mock API server for P1/P2 integration:

```powershell
$env:PYTHONPATH="packages/shared/python;services/processor;services/api"
.\.venv\Scripts\uvicorn.exe local_mock.app:app --reload --port 8000
```

## License and source note

This README describes the product and implementation plan derived from the team-provided *Andaaz Se PRD v2.0*. Add the project’s chosen software licence, creator attribution and any third-party asset licences before making the repository public. Do not imply that demo media is openly licensed unless its exact terms establish that.
