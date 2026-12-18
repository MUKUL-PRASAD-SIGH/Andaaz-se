# Person B (P2) Progress Report

- **Status date:** 2026-12-18
- **Branch:** `feat/ai-evidence-engine` (pushed; working tree clean at report time)
- **Scope:** Independent mock-first AI/evidence work from the P2 roadmap. This report does not claim real AWS or deployed-app integration.

## Progress summary

The independent mock-engine deliverable is complete. P2 implemented the five roadmap capabilities in Python, added mock service data, and connected them in a fixture-based system test. The full test run passes **34 unit tests and 1 system test**.

The engine is still internal P2 code. P3's shared schema is not present in the repository, so no shared contract was invented or changed. Real clip/service evaluation is pending the handoffs listed below.

## Completed modules

| Capability | Implementation | Current behavior and limits |
|---|---|---|
| Transcript segmentation | [`transcript/segmenter.py`](../services/processor/transcript/segmenter.py) | Reads Amazon Transcribe batch-shaped JSON, groups words on sentence punctuation or a configurable pause, and retains each word's millisecond timing, confidence and raw item reference. The initial low-confidence cutoff is `0.8`; tune it against the gold set. |
| Frame selection | [`alignment/frame_selector.py`](../services/processor/alignment/frame_selector.py) | Uses `[utterance start − 5s, utterance end + 8s]`, ranks up to five frames by temporal proximity and optional semantic hints. With no cached/mock semantic descriptions, it ranks by time only. Current score weights (70% temporal, 30% semantic) are initial heuristics for evaluation, not calibrated model metrics. |
| Vision prompt | [`vision/prompts.py`](../services/processor/vision/prompts.py) | Requests one frame's visible ingredients/containers, action, texture cues, gesture class and limitations. It instructs the model not to infer measurements, unseen events, food safety, nutrition, allergies or health guidance. No transcript is supplied to the image-only prompt. |
| Observation parser | [`vision/observation_parser.py`](../services/processor/vision/observation_parser.py) | Strictly validates the mock JSON fields and gesture enum. Frame key and timestamp come from trusted caller metadata; model-supplied timestamps or unrecognized fields are rejected. It validates structure, not whether a visual claim is true. |
| Evidence classifier | [`alignment/evidence_classifier.py`](../services/processor/alignment/evidence_classifier.py) | Deterministically returns all six labels and a reason while retaining transcript/frame references. It consumes explicit match/partial/conflict signals; it does not itself infer semantic equivalence between arbitrary Hindi/English phrases. |
| Quantity policy | [`quantity/quantity_policy.py`](../services/processor/quantity/quantity_policy.py) | Preserves `thoda sa`; retains explicit counts such as `ek chutki`, `do chammach`, and `ek mutthi` in their spoken units; accepts explicitly spoken standard measures; never converts a gesture to grams, millilitres or teaspoons. Unknown phrases remain unnormalized. |

Mock inputs live in [`services/processor/fixtures`](../services/processor/fixtures): `mock_transcript.json`, `mock_frames.json` and `mock_observations.json`.

## Test coverage and results

Run the unit suite:

```powershell
python -m unittest discover -s services/processor/tests/unit -v
```

Result: **34 tests passed.** Coverage includes timestamp conversion and order, punctuation/pause grouping, confidence preservation, malformed Transcribe data, context-window boundaries, temporal/semantic ranking, frame limits and duplicate keys, prompt constraints, strict observation parsing, all six evidence labels, contradictory signals, provenance references, vague quantities, spoken informal units, explicit measures, and gesture-only inputs.

Run the mock system test:

```powershell
python -m unittest discover -s services/processor/tests/system -v
```

Result: **1 test passed.** It loads the mock Transcribe JSON and frame manifest, segments the transcript, selects a relevant frame, builds the frame prompt, parses a mock observation, classifies the evidence with source references, and applies the quantity policy to `Thoda sa` without numeric normalization.

Run both suites together:

```powershell
python -m unittest discover -s services/processor/tests -v
```

Result: **35 tests passed.** `git diff --check` also passed on the final code changes.

The tests use mock JSON. They do not measure real-model accuracy and do not count toward the plan's ≥80% clip-specific alignment target.

## Pending work and dependencies

| Pending P2 work | Dependency | Why it is pending / next action |
|---|---|---|
| Map P2 records to canonical Pydantic/TypeScript models; integrate validator and repair behavior | **P3 / Person C** | No frozen shared schema or validator interface is present in the repository. P2 will map to the published contract and send C expected examples; it will not modify shared schemas independently. |
| Verify frame selection against the actual cooking video and annotate clip-specific events | **P1 / Person A** | Only mock frame records exist. P2 needs the rights-cleared demo clip and real frame manifest with timestamps, stable keys, dimensions, quality labels and duration. |
| Validate the parser against the actual service result and wire image calls | **P4 / Person D** | P2 has a service-shaped Transcribe fixture, but no output from the team's real job and no Bedrock/Strands adapter. P4 alone owns AWS access and integration. |
| Score the gold set, tune thresholds/ranking, and show evidence-linked steps for the full demo clip | **P1 + P3 + P4 handoffs** | This work depends on the actual clip/frames, canonical schema and real service path. The ≥80% target applies only after events are manually annotated; current mock tests are not a substitute. |

These are integration dependencies, not blockers to the completed mock-first work. P2 has not paused the independent modules while waiting for A, C or D.

The Live Capture Companion remains a deferred stretch after the T+24 MVP gate, as recorded in `plan.md`.

## Commit history

Each implementation change was committed with a one-word nature tag and pushed:

| Commit | Change |
|---|---|
| `381d37c` | `[feat] Preserve timing in transcript segments` |
| `c319e6a` | `[refactor] Align processor layout with P2 roadmap` |
| `2b55ed3` | `[feat] Select frames by time and semantic cues` |
| `74a4ab8` | `[feat] Add observable vision prompts` |
| `e529142` | `[feat] Parse grounded frame observations` |
| `511423e` | `[feat] Classify evidence with six labels` |
| `c2cce88` | `[feat] Preserve spoken quantity and gesture uncertainty` |
| `af82624` | `[chore] Ignore local coding guidelines` |

The earlier transcript-segmenter commit is on `p2/transcript-segmenter`; subsequent P2 modules and this report are on `feat/ai-evidence-engine`.

## Pull request status

Pushes succeeded, but the GitHub integration refused PR creation with `403: Resource not accessible by integration`. The local `gh` command is not a usable GitHub CLI in this environment. No PR has been opened by the agent.

[Open the compare page for `feat/ai-evidence-engine` against `p2/transcript-segmenter`](https://github.com/MUKUL-PRASAD-SIGH/Andaaz-se/compare/p2/transcript-segmenter...feat/ai-evidence-engine?expand=1).
