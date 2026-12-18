"""Core domain rules for Andaaz Se: privacy-safe logging, step editing with
optimistic versioning, race-safe worker persistence, deletion guards, and private exports.
"""

from __future__ import annotations

import html
import re
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from andaaz_shared import (
    TERMINAL_OR_DELETING_STATUSES,
    ErrorCode,
    EvidenceLabel,
    ExportFormat,
    PatchStepRequest,
    ProcessingStatus,
    Quantity,
    RecipeDocument,
    RecipeStep,
    ReviewStatus,
    Session,
    StepOrigin,
    StepPatchAction,
    assert_transition,
    utc_now,
)

from .validator import validate_quantity_and_text

FORBIDDEN_LOG_KEYS: frozenset[str] = frozenset(
    {
        "rawtranscript",
        "transcript",
        "transcripttext",
        "text",
        "instruction",
        "sourcelanguagequote",
        "ownertoken",
        "authorization",
        "x-session-token",
        "awsaccesskey",
        "aws_secret_access_key",
        "secret",
        "password",
        "face",
        "facedescription",
        "kitchen",
        "kitchendetails",
        "framebytes",
        "videobytes",
        "presignedurl",
        "uploadurl",
        "rawpayload",
    }
)

ALLOWED_LOG_KEYS: frozenset[str] = frozenset(
    {
        "sessionId",
        "stage",
        "status",
        "jobId",
        "attempt",
        "errorCode",
        "durationMs",
        "frameCount",
        "stepCount",
        "event",
        "timestamp",
        "retryable",
    }
)

SECRET_VALUE_REGEX = re.compile(
    r"(?:AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|Bearer\s+[A-Za-z0-9\-._~+/]+=*)",
    re.IGNORECASE,
)


class DomainError(Exception):
    """Base domain rule failure mapped to a SafeError at the API boundary."""

    def __init__(
        self, code: ErrorCode, message: str, *, status_code: int = 400, retryable: bool = False
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        self.retryable = retryable
        super().__init__(message)


class VersionConflictError(DomainError):
    """Raised when optimistic lock / conditional write version mismatches."""

    def __init__(self, message: str) -> None:
        super().__init__(ErrorCode.VERSION_CONFLICT, message, status_code=409, retryable=False)


class SessionDeletedError(DomainError):
    """Raised when mutating or persisting into a deleting/deleted session."""

    def __init__(self, session_id: str, status: ProcessingStatus) -> None:
        super().__init__(
            ErrorCode.INVALID_STATE_TRANSITION,
            f"Session '{session_id}' is in '{status.value}' and cannot accept mutations.",
            status_code=409,
            retryable=False,
        )


def sanitize_log_context(payload: dict[str, Any]) -> dict[str, Any]:
    """Strip sensitive media/transcript/face/secret fields from structured CloudWatch logs."""
    cleaned: dict[str, Any] = {}
    for key, value in payload.items():
        normalized_key = key.lower().replace("_", "")
        if normalized_key in FORBIDDEN_LOG_KEYS or key not in ALLOWED_LOG_KEYS:
            continue
        if isinstance(value, str):
            cleaned[key] = SECRET_VALUE_REGEX.sub("[REDACTED]", value)
        elif isinstance(value, (int, float, bool)) or value is None:
            cleaned[key] = value
        else:
            cleaned[key] = str(value)
    cleaned.setdefault("timestamp", datetime.now(UTC).isoformat())
    return cleaned


def compute_session_review_status(
    steps: list[RecipeStep],
    current_status: ProcessingStatus,
) -> ProcessingStatus:
    """Derive target review/approval session status from current step states."""
    if current_status in TERMINAL_OR_DELETING_STATUSES:
        return current_status

    needs_review = any(
        step.review_status in (ReviewStatus.NEEDS_REVIEW, ReviewStatus.FLAGGED)
        or (
            step.last_edited_by != "HUMAN"
            and step.evidence_label
            in (EvidenceLabel.CONFLICT, EvidenceLabel.VISUAL_ONLY, EvidenceLabel.UNOBSERVABLE)
        )
        for step in steps
    )
    if needs_review:
        return ProcessingStatus.REVIEW_REQUIRED

    if steps and all(step.review_status == ReviewStatus.APPROVED for step in steps):
        return ProcessingStatus.APPROVED

    if any(step.review_status != ReviewStatus.APPROVED for step in steps) and current_status in (
        ProcessingStatus.APPROVED,
        ProcessingStatus.EXPORTED,
    ):
        return ProcessingStatus.REVIEW_REQUIRED

    return ProcessingStatus.DRAFT_READY


def _renumber_steps(steps: list[RecipeStep]) -> list[RecipeStep]:
    renumbered: list[RecipeStep] = []
    for idx, step in enumerate(steps, start=1):
        if step.order != idx:
            renumbered.append(step.model_copy(update={"order": idx}))
        else:
            renumbered.append(step)
    return renumbered


def _ensure_valid_quantity(step: RecipeStep) -> None:
    issues = validate_quantity_and_text(step, f"step[{step.step_id}]")
    errors = [issue for issue in issues if issue.severity == "ERROR"]
    if errors:
        raise DomainError(ErrorCode.VALIDATION_ERROR, errors[0].message, status_code=422)


def apply_step_patch(
    session: Session,
    steps: list[RecipeStep],
    step_id: str,
    req: PatchStepRequest,
) -> tuple[Session, list[RecipeStep]]:
    """Apply a version-checked human edit/approve/flag/merge/split/add operation."""
    if session.status in TERMINAL_OR_DELETING_STATUSES:
        raise SessionDeletedError(session.session_id, session.status)

    editable_statuses = {
        ProcessingStatus.DRAFT_READY,
        ProcessingStatus.REVIEW_REQUIRED,
        ProcessingStatus.APPROVED,
        ProcessingStatus.EXPORTED,
    }
    can_edit_during_recompute = (
        session.status == ProcessingStatus.ANALYZING and session.draft_version >= 1
    )
    if session.status not in editable_statuses and not can_edit_during_recompute:
        raise DomainError(
            ErrorCode.INVALID_STATE_TRANSITION,
            f"Cannot edit steps while session is in status '{session.status.value}'.",
            status_code=409,
        )

    now = utc_now()
    working = [step.model_copy(deep=True) for step in sorted(steps, key=lambda s: s.order)]

    if req.action == StepPatchAction.ADD_EDITOR_STEP:
        if step_id == "new":
            if req.expected_version != session.draft_version:
                raise VersionConflictError(
                    f"Expected draftVersion {req.expected_version}, "
                    f"actual is {session.draft_version}."
                )
            insert_idx = len(working)
        else:
            anchor_idx = next((i for i, s in enumerate(working) if s.step_id == step_id), None)
            if anchor_idx is None:
                raise DomainError(
                    ErrorCode.NOT_FOUND, f"Step '{step_id}' not found.", status_code=404
                )
            anchor = working[anchor_idx]
            if req.expected_version != anchor.version:
                raise VersionConflictError(
                    f"Expected step version {req.expected_version}, actual is {anchor.version}."
                )
            insert_idx = anchor_idx + 1

        new_step = RecipeStep(
            step_id=f"step-ed-{uuid4().hex[:8]}",
            order=insert_idx + 1,
            instruction=req.instruction or "",
            source_language_quote=None,
            transcript_refs=[],
            frame_refs=[],
            observation_refs=[],
            evidence_label=req.evidence_label or EvidenceLabel.UNOBSERVABLE,
            evidence_reason="Editor-added step without linked source evidence.",
            quantity=req.quantity or Quantity(),
            cue=req.cue,
            review_status=ReviewStatus.DRAFT,
            origin=StepOrigin.EDITOR_ADDED,
            version=1,
            last_edited_by="HUMAN",
            updated_at=now,
        )
        _ensure_valid_quantity(new_step)
        working.insert(insert_idx, new_step)
    else:
        target_idx = next((i for i, s in enumerate(working) if s.step_id == step_id), None)
        if target_idx is None:
            raise DomainError(ErrorCode.NOT_FOUND, f"Step '{step_id}' not found.", status_code=404)
        target = working[target_idx]

        if req.expected_version != target.version:
            raise VersionConflictError(
                f"Expected step '{step_id}' version {req.expected_version}, "
                f"actual is {target.version}."
            )

        if req.action == StepPatchAction.EDIT:
            updates: dict[str, Any] = {
                "version": target.version + 1,
                "last_edited_by": "HUMAN",
                "updated_at": now,
            }
            if req.instruction is not None:
                updates["instruction"] = req.instruction
            if req.quantity is not None:
                updates["quantity"] = req.quantity
            if req.cue is not None:
                updates["cue"] = req.cue
            if req.evidence_label is not None:
                updates["evidence_label"] = req.evidence_label
            keep_conflict_review = (
                target.evidence_label == EvidenceLabel.CONFLICT
                and req.evidence_label is None
                and req.instruction is None
            )
            if target.review_status in (ReviewStatus.FLAGGED, ReviewStatus.NEEDS_REVIEW):
                updates["review_status"] = (
                    ReviewStatus.NEEDS_REVIEW if keep_conflict_review else ReviewStatus.DRAFT
                )
                updates["is_flagged"] = False
                updates["flag_reason"] = None
            updated_step = target.model_copy(update=updates)
            _ensure_valid_quantity(updated_step)
            working[target_idx] = updated_step

        elif req.action == StepPatchAction.APPROVE:
            if (
                target.evidence_label == EvidenceLabel.CONFLICT
                and req.evidence_label is None
                and req.instruction is None
                and target.last_edited_by != "HUMAN"
            ):
                raise DomainError(
                    ErrorCode.VALIDATION_ERROR,
                    "A CONFLICT step must be edited or given a resolved "
                    "evidenceLabel before approval.",
                    status_code=422,
                )
            updates = {
                "review_status": ReviewStatus.APPROVED,
                "is_flagged": False,
                "flag_reason": None,
                "version": target.version + 1,
                "last_edited_by": "HUMAN",
                "updated_at": now,
            }
            if req.instruction is not None:
                updates["instruction"] = req.instruction
            if req.quantity is not None:
                updates["quantity"] = req.quantity
            if req.cue is not None:
                updates["cue"] = req.cue
            if req.evidence_label is not None:
                updates["evidence_label"] = req.evidence_label
            updated_step = target.model_copy(update=updates)
            _ensure_valid_quantity(updated_step)
            working[target_idx] = updated_step

        elif req.action == StepPatchAction.FLAG:
            working[target_idx] = target.model_copy(
                update={
                    "review_status": ReviewStatus.FLAGGED,
                    "is_flagged": True,
                    "flag_reason": req.flag_reason,
                    "version": target.version + 1,
                    "last_edited_by": "HUMAN",
                    "updated_at": now,
                }
            )

        elif req.action == StepPatchAction.MERGE:
            merge_ids = list(dict.fromkeys(req.merge_target_step_ids))
            if step_id in merge_ids:
                raise DomainError(
                    ErrorCode.VALIDATION_ERROR,
                    "mergeTargetStepIds must not include the primary stepId.",
                    status_code=422,
                )
            target_map = {s.step_id: s for s in working}
            missing = [mid for mid in merge_ids if mid not in target_map]
            if missing:
                raise DomainError(
                    ErrorCode.NOT_FOUND,
                    f"Merge target step(s) not found: {', '.join(missing)}",
                    status_code=404,
                )
            to_merge = [target, *(target_map[mid] for mid in merge_ids)]
            merged_transcript_refs = list(
                dict.fromkeys(ref for s in to_merge for ref in s.transcript_refs)
            )
            merged_frame_refs = list(dict.fromkeys(ref for s in to_merge for ref in s.frame_refs))
            merged_obs_refs = list(
                dict.fromkeys(ref for s in to_merge for ref in s.observation_refs)
            )
            starts = [s.start_ms for s in to_merge if s.start_ms is not None]
            ends = [s.end_ms for s in to_merge if s.end_ms is not None]
            merged_instruction = req.instruction or " ".join(s.instruction for s in to_merge)
            merged_origin = (
                StepOrigin.EDITOR_ADDED
                if all(s.origin == StepOrigin.EDITOR_ADDED for s in to_merge)
                else target.origin
            )
            resolved_label = req.evidence_label or target.evidence_label
            merged_review_status = (
                ReviewStatus.NEEDS_REVIEW
                if req.evidence_label is None
                and any(
                    s.evidence_label in (EvidenceLabel.CONFLICT, EvidenceLabel.VISUAL_ONLY)
                    for s in to_merge
                )
                else ReviewStatus.DRAFT
            )
            merged_step = target.model_copy(
                update={
                    "instruction": merged_instruction,
                    "transcript_refs": merged_transcript_refs,
                    "frame_refs": merged_frame_refs,
                    "observation_refs": merged_obs_refs,
                    "quantity": req.quantity or target.quantity,
                    "cue": req.cue if req.cue is not None else target.cue,
                    "evidence_label": resolved_label,
                    "start_ms": min(starts) if starts else None,
                    "end_ms": max(ends) if ends else None,
                    "origin": merged_origin,
                    "review_status": merged_review_status,
                    "is_flagged": False,
                    "flag_reason": None,
                    "merged_from_step_ids": [s.step_id for s in to_merge],
                    "split_from_step_id": None,
                    "version": target.version + 1,
                    "last_edited_by": "HUMAN",
                    "updated_at": now,
                }
            )
            _ensure_valid_quantity(merged_step)
            merge_id_set = set(merge_ids)
            working[target_idx] = merged_step
            working = [s for s in working if s.step_id not in merge_id_set]

        elif req.action == StepPatchAction.SPLIT:
            split_review_status = (
                ReviewStatus.NEEDS_REVIEW
                if target.evidence_label in (EvidenceLabel.CONFLICT, EvidenceLabel.VISUAL_ONLY)
                else ReviewStatus.DRAFT
            )
            split_steps: list[RecipeStep] = []
            for idx, text in enumerate(req.split_instructions):
                clean_text = text.strip()
                if not clean_text:
                    raise DomainError(
                        ErrorCode.VALIDATION_ERROR,
                        "splitInstructions cannot contain blank items.",
                        status_code=422,
                    )
                split_steps.append(
                    target.model_copy(
                        update={
                            "step_id": f"{target.step_id}-s{idx + 1}-{uuid4().hex[:4]}",
                            "instruction": clean_text,
                            "review_status": split_review_status,
                            "is_flagged": False,
                            "flag_reason": None,
                            "merged_from_step_ids": [],
                            "split_from_step_id": target.step_id,
                            "version": 1,
                            "last_edited_by": "HUMAN",
                            "updated_at": now,
                        }
                    )
                )
            working = [*working[:target_idx], *split_steps, *working[target_idx + 1 :]]

    renumbered = _renumber_steps(working)
    next_status = compute_session_review_status(renumbered, session.status)
    if next_status != session.status:
        assert_transition(session.status, next_status)

    updated_session = session.model_copy(
        update={
            "status": next_status,
            "draft_version": session.draft_version + 1,
            "updated_at": now,
        }
    )
    return updated_session, renumbered


def is_step_human_protected(step: RecipeStep) -> bool:
    """Return True if a step carries human edits, approval, flags, or manual creation."""
    return (
        step.last_edited_by == "HUMAN"
        or step.origin == StepOrigin.EDITOR_ADDED
        or step.review_status in (ReviewStatus.APPROVED, ReviewStatus.FLAGGED)
        or bool(step.merged_from_step_ids)
        or step.split_from_step_id is not None
    )


def merge_worker_results_safely(
    *,
    session: Session,
    existing_steps: list[RecipeStep],
    worker_steps: list[RecipeStep],
    expected_draft_version: int,
) -> list[RecipeStep]:
    """Guard late worker retries against overwriting deleted sessions or human edits."""
    if session.status in TERMINAL_OR_DELETING_STATUSES:
        raise SessionDeletedError(session.session_id, session.status)

    if session.draft_version != expected_draft_version:
        raise VersionConflictError(
            f"Stale worker write rejected: expected draftVersion={expected_draft_version}, "
            f"current draftVersion={session.draft_version}."
        )

    if any(is_step_human_protected(step) for step in existing_steps):
        # Preserve all human-reviewed/edited/added steps verbatim; never overwrite human work.
        protected = [step for step in existing_steps if is_step_human_protected(step)]
        protected_ids = {step.step_id for step in protected}
        protected_sources = {
            src
            for step in protected
            for src in (
                *step.merged_from_step_ids,
                *([step.split_from_step_id] if step.split_from_step_id else []),
            )
        }
        preserved_plus_new = list(protected)
        for candidate in worker_steps:
            if candidate.step_id in protected_ids or candidate.step_id in protected_sources:
                continue
            preserved_plus_new.append(candidate)
        return _renumber_steps(sorted(preserved_plus_new, key=lambda s: (s.order, s.step_id)))

    return _renumber_steps(worker_steps)


def render_private_export(
    doc: RecipeDocument,
    fmt: ExportFormat,
    *,
    allow_unapproved_preview: bool = False,
) -> str:
    """Render private Markdown or HTML export with attribution and evidence citations."""
    if not allow_unapproved_preview and doc.status not in (
        ProcessingStatus.APPROVED,
        ProcessingStatus.EXPORTED,
    ):
        raise DomainError(
            ErrorCode.INVALID_STATE_TRANSITION,
            "Recipe must be APPROVED before final private export.",
            status_code=409,
        )

    unreviewed_blockers = [
        s.step_id
        for s in doc.steps
        if s.evidence_label in (EvidenceLabel.CONFLICT, EvidenceLabel.VISUAL_ONLY)
        and s.review_status != ReviewStatus.APPROVED
        and s.last_edited_by != "HUMAN"
    ]
    if not allow_unapproved_preview and unreviewed_blockers:
        raise DomainError(
            ErrorCode.VALIDATION_ERROR,
            "Unresolved conflict/visual-only steps block final export: "
            + ", ".join(unreviewed_blockers),
            status_code=422,
        )

    attribution = doc.attribution_text or "Original creator clip (own recording)"
    if fmt == ExportFormat.MARKDOWN:
        lines = [
            f"# Andaaz Se Recipe Export — {doc.session_id}",
            "",
            f"- **Status:** `{doc.status.value}`",
            f"- **Language:** `{doc.language_code.value}`",
            f"- **Rights:** `{doc.rights_type.value}`",
            f"- **Attribution:** {attribution}",
            f"- **Notice:** {doc.unverified_notice}",
            "",
            "## Steps",
            "",
        ]
        for step in sorted(doc.steps, key=lambda s: s.order):
            qty_text = step.quantity.spoken_text or "Unspecified"
            if step.quantity.normalized_value is not None and step.quantity.unit:
                qty_desc = (
                    f"{qty_text} ({step.quantity.normalized_value} {step.quantity.unit}, "
                    f"{step.quantity.exactness.value})"
                )
            else:
                qty_desc = f"{qty_text} ({step.quantity.exactness.value}; no numeric assumption)"
            if step.start_ms is None and step.end_ms is None:
                ts_desc = "Editor-added (no video timestamp)"
            else:
                ts_desc = f"{step.start_ms}ms – {step.end_ms}ms"
            lines.extend(
                [
                    f"### Step {step.order}: {step.instruction}",
                    f"- **Origin / Review:** `{step.origin.value}` / `{step.review_status.value}`",
                    f"- **Evidence:** `{step.evidence_label.value}` — {step.evidence_reason}",
                    f"- **Quantity:** {qty_desc}",
                    f"- **Spoken quote:** {step.source_language_quote or 'None'}",
                    f"- **Timestamps:** {ts_desc}",
                    f"- **Transcript refs:** {', '.join(step.transcript_refs) or 'None'}",
                    f"- **Frame refs:** {', '.join(step.frame_refs) or 'None'}",
                    f"- **Cue:** {step.cue or 'None'}",
                    "",
                ]
            )
        return "\n".join(lines)

    # HTML export with strict escaping
    items_html: list[str] = []
    for step in sorted(doc.steps, key=lambda s: s.order):
        qty_text = html.escape(step.quantity.spoken_text or "Unspecified")
        if step.quantity.normalized_value is not None and step.quantity.unit:
            qty_desc = (
                f"{qty_text} ({step.quantity.normalized_value} {html.escape(step.quantity.unit)}, "
                f"{html.escape(step.quantity.exactness.value)})"
            )
        else:
            qty_desc = (
                f"{qty_text} ({html.escape(step.quantity.exactness.value)}; no numeric assumption)"
            )
        quote_esc = html.escape(step.source_language_quote or "None")
        t_refs_esc = html.escape(", ".join(step.transcript_refs) or "None")
        f_refs_esc = html.escape(", ".join(step.frame_refs) or "None")
        ts_esc = (
            "Editor-added (no video timestamp)"
            if (step.start_ms is None and step.end_ms is None)
            else f"{step.start_ms}ms – {step.end_ms}ms"
        )
        items_html.append(
            '<section class="step">'
            f"<h2>Step {step.order}: {html.escape(step.instruction)}</h2>"
            f"<p><strong>Evidence:</strong> {html.escape(step.evidence_label.value)} — "
            f"{html.escape(step.evidence_reason)}</p>"
            f"<p><strong>Origin / Review:</strong> {html.escape(step.origin.value)} / "
            f"{html.escape(step.review_status.value)}</p>"
            f"<p><strong>Quantity:</strong> {qty_desc}</p>"
            f"<p><strong>Spoken quote:</strong> {quote_esc}</p>"
            f"<p><strong>Timestamps:</strong> {ts_esc}</p>"
            f"<p><strong>Transcript refs:</strong> {t_refs_esc}</p>"
            f"<p><strong>Frame refs:</strong> {f_refs_esc}</p>"
            f"<p><strong>Cue:</strong> {html.escape(step.cue or 'None')}</p>"
            "</section>"
        )

    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f"<title>Andaaz Se Recipe — {html.escape(doc.session_id)}</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:860px;"
        "margin:2rem auto;padding:0 1rem;}"
        ".meta{background:#f7f5f2;padding:1rem;border-radius:8px;margin-bottom:1.5rem;}"
        ".step{border-bottom:1px solid #e4e0da;padding:1rem 0;}</style></head><body>"
        f"<h1>Andaaz Se Recipe Export — {html.escape(doc.session_id)}</h1>"
        '<div class="meta">'
        f"<p><strong>Status:</strong> {html.escape(doc.status.value)}</p>"
        f"<p><strong>Language:</strong> {html.escape(doc.language_code.value)}</p>"
        f"<p><strong>Rights:</strong> {html.escape(doc.rights_type.value)}</p>"
        f"<p><strong>Attribution:</strong> {html.escape(attribution)}</p>"
        f"<p><strong>Notice:</strong> {html.escape(doc.unverified_notice)}</p>"
        "</div>" + "".join(items_html) + "</body></html>"
    )
