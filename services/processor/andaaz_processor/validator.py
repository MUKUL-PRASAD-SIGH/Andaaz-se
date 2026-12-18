"""Deterministic Python validator for Andaaz Se contracts, evidence, timestamps, and quantities.

No AI model output reaches the UI without passing these deterministic invariants.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from pydantic import ValidationError

from andaaz_shared import (
    APPROXIMATE_QUANTIFIER_PATTERNS,
    MAX_CLIP_DURATION_SEC,
    MAX_FRAMES_PER_SESSION,
    MIN_CLIP_DURATION_SEC,
    NONSTANDARD_VESSEL_PATTERNS,
    CreateSessionRequest,
    ErrorCode,
    EvidenceLabel,
    Frame,
    FrameOrientation,
    FrameQualityLabel,
    FrameSeekStatus,
    GestureClass,
    QuantityExactness,
    RecipeDocument,
    RecipeStep,
    ReviewStatus,
    RightsType,
    S3Prefix,
    StepOrigin,
    SupportedLanguage,
)

DURATION_TOLERANCE_MS = 500

# Matches standardized measurements or ungrounded times (e.g. "5g", "200 ml", "5 minutes").
STANDARD_MEASUREMENT_REGEX = re.compile(
    r"(?:"
    r"(?:\b\d+(?:[./]\d+)?|[¼½¾⅓⅔])\s*"
    r"(?:g|gm|gms|gram|grams|kg|ml|l|litre|litres|liter|liters|"
    r"tsp|tbsp|teaspoon|teaspoons|tablespoon|tablespoons|oz|ounce|ounces|lb|lbs|"
    r"min|mins|minute|minutes|sec|secs|second|seconds|hr|hrs|hour|hours|"
    r"°\s*[cf]|deg(?:rees?)?\s*[cf]|celsius|fahrenheit)"
    r"|"
    r"\b(?:one|two|three|four|five|half|quarter|ek|do|teen|aadha)\s+"
    r"(?:g|gm|gram|grams|kg|kilogram|kilograms|ml|litre|litres|liter|liters|"
    r"tsp|tbsp|teaspoon|teaspoons|tablespoon|tablespoons|ounce|ounces|"
    r"min|mins|minute|minutes|sec|secs|second|seconds|hr|hrs|hour|hours)"
    r")\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ValidationIssue:
    """Single deterministic rule violation or warning."""

    severity: Literal["ERROR", "WARNING"]
    code: ErrorCode
    path: str
    message: str


@dataclass
class ValidationResult:
    """Outcome of validating a recipe document or payload."""

    valid: bool
    issues: list[ValidationIssue] = field(default_factory=list)
    parsed_document: RecipeDocument | None = None
    used_repair_attempt: bool = False

    @property
    def error_messages(self) -> list[str]:
        return [f"{item.path}: {item.message}" for item in self.issues if item.severity == "ERROR"]


def validate_session_creation(
    req: CreateSessionRequest,
) -> tuple[SupportedLanguage | None, list[ValidationIssue]]:
    """Validate language, rights, consent, and attribution rules before creating a session."""
    issues: list[ValidationIssue] = []

    resolved_lang: SupportedLanguage | None = None
    try:
        resolved_lang = SupportedLanguage(req.language_code)
    except ValueError:
        issues.append(
            ValidationIssue(
                severity="ERROR",
                code=ErrorCode.UNSUPPORTED_LANGUAGE,
                path="languageCode",
                message=(
                    f"Unsupported language '{req.language_code}'. "
                    "MVP supports only Hindi (hi-IN) or Indian English (en-IN); "
                    "translation will not be fabricated."
                ),
            )
        )

    if not req.consent_confirmed:
        issues.append(
            ValidationIssue(
                severity="ERROR",
                code=ErrorCode.RIGHTS_OR_CONSENT_MISSING,
                path="consentConfirmed",
                message="Explicit consent confirmation is required before uploading or processing.",
            )
        )

    if req.rights_type in (RightsType.CREATOR_PERMISSION, RightsType.LICENSED) and not (
        req.attribution_text and req.attribution_text.strip()
    ):
        issues.append(
            ValidationIssue(
                severity="ERROR",
                code=ErrorCode.RIGHTS_OR_CONSENT_MISSING,
                path="attributionText",
                message=(
                    f"rightsType '{req.rights_type.value}' requires attributionText "
                    "crediting the creator or licence."
                ),
            )
        )

    if req.source_url is not None and not (
        req.source_url.startswith("https://") or req.source_url.startswith("http://")
    ):
        issues.append(
            ValidationIssue(
                severity="ERROR",
                code=ErrorCode.VALIDATION_ERROR,
                path="sourceUrl",
                message="sourceUrl must be a valid http(s) URL when provided.",
            )
        )

    return resolved_lang, issues


def validate_s3_key(key: str, expected_prefix: S3Prefix, session_id: str) -> None:
    """Enforce isolated S3 prefixes and prevent path traversal or cross-session access."""
    if not key or ".." in key or "\\" in key or key.startswith("/"):
        raise ValueError(f"Unsafe object key '{key}'")
    required_root = f"{expected_prefix.value}{session_id}/"
    if not key.startswith(required_root):
        raise ValueError(f"Object key '{key}' must stay inside '{required_root}'")


def validate_frame_manifest(
    session_id: str,
    frames: list[Frame],
    duration_sec: float,
) -> tuple[list[Frame], list[ValidationIssue]]:
    """Validate browser-extracted frame manifest metadata, orientation, bounds, and usability."""
    issues: list[ValidationIssue] = []

    if duration_sec < MIN_CLIP_DURATION_SEC or duration_sec > MAX_CLIP_DURATION_SEC:
        issues.append(
            ValidationIssue(
                severity="ERROR",
                code=ErrorCode.INVALID_MEDIA,
                path="durationSec",
                message=(
                    f"Clip duration {duration_sec:.2f}s must be between "
                    f"{MIN_CLIP_DURATION_SEC}s and {MAX_CLIP_DURATION_SEC}s."
                ),
            )
        )

    if len(frames) > MAX_FRAMES_PER_SESSION:
        issues.append(
            ValidationIssue(
                severity="ERROR",
                code=ErrorCode.VALIDATION_ERROR,
                path="frames",
                message=f"Frame count {len(frames)} exceeds maximum {MAX_FRAMES_PER_SESSION}.",
            )
        )

    max_ms = int(round(duration_sec * 1000)) + DURATION_TOLERANCE_MS
    seen_keys: set[str] = set()
    usable_frames: list[Frame] = []
    prev_ts = -1

    for idx, frame in enumerate(frames):
        prefix = f"frames[{idx}]"
        try:
            validate_s3_key(frame.frame_key, S3Prefix.FRAMES, session_id)
        except ValueError as exc:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{prefix}.frameKey",
                    message=str(exc),
                )
            )

        if frame.frame_key in seen_keys:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{prefix}.frameKey",
                    message=f"Duplicate frameKey '{frame.frame_key}'.",
                )
            )
        seen_keys.add(frame.frame_key)

        if frame.timestamp_ms > max_ms:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{prefix}.timestampMs",
                    message=(
                        f"timestampMs {frame.timestamp_ms} exceeds clip duration bound {max_ms}ms."
                    ),
                )
            )

        if frame.timestamp_ms < prev_ts:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{prefix}.timestampMs",
                    message="Frame manifest timestamps must be non-decreasing.",
                )
            )
        prev_ts = frame.timestamp_ms

        if frame.orientation == FrameOrientation.PORTRAIT and frame.width > frame.height:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{prefix}.orientation",
                    message="Portrait frame cannot have width > height.",
                )
            )
        elif frame.orientation == FrameOrientation.LANDSCAPE and frame.height > frame.width:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{prefix}.orientation",
                    message="Landscape frame cannot have height > width.",
                )
            )

        is_usable = (
            frame.quality_label != FrameQualityLabel.UNUSABLE
            and frame.seek_status != FrameSeekStatus.FAILED
        )
        if is_usable:
            usable_frames.append(frame)

    if not usable_frames:
        issues.append(
            ValidationIssue(
                severity="WARNING",
                code=ErrorCode.NO_USABLE_FRAMES,
                path="frames",
                message=(
                    "No usable frames available; visual evidence is unavailable and only "
                    "speech-only / unobservable output may proceed."
                ),
            )
        )

    return usable_frames, issues


def _contains_any_pattern(text: str | None, patterns: tuple[str, ...]) -> bool:
    if not text:
        return False
    lowered = f" {text.lower()} "
    return any(pattern in lowered for pattern in patterns)


def validate_quantity_and_text(step: RecipeStep, path_prefix: str) -> list[ValidationIssue]:
    """Enforce zero invented measurements and preserve spoken approximations."""
    issues: list[ValidationIssue] = []
    qty = step.quantity

    is_approx_text = _contains_any_pattern(qty.spoken_text, APPROXIMATE_QUANTIFIER_PATTERNS)
    is_nonstandard_vessel = _contains_any_pattern(qty.spoken_text, NONSTANDARD_VESSEL_PATTERNS)

    if (
        is_approx_text or is_nonstandard_vessel
    ) and qty.exactness == QuantityExactness.MEASURED_SPOKEN:
        issues.append(
            ValidationIssue(
                severity="ERROR",
                code=ErrorCode.VALIDATION_ERROR,
                path=f"{path_prefix}.quantity.exactness",
                message=(
                    f"Spoken amount '{qty.spoken_text}' is approximate or a non-standard vessel "
                    "and cannot be classified as MEASURED_SPOKEN."
                ),
            )
        )

    if (
        step.gesture_class is not None
        and step.gesture_class != GestureClass.NONE
        and qty.exactness == QuantityExactness.GESTURE_ONLY
        and (qty.normalized_value is not None or qty.unit is not None)
    ):
        issues.append(
            ValidationIssue(
                severity="ERROR",
                code=ErrorCode.VALIDATION_ERROR,
                path=f"{path_prefix}.quantity",
                message="Gesture observations must never populate normalizedValue or unit.",
            )
        )

    if step.origin == StepOrigin.AI_GENERATED and qty.exactness not in (
        QuantityExactness.MEASURED_SPOKEN,
        QuantityExactness.HUMAN_ENTERED,
    ):
        source_basis = " ".join(
            part for part in (step.source_language_quote, qty.spoken_text) if part
        )
        source_matches = {
            m.group(0).lower() for m in STANDARD_MEASUREMENT_REGEX.finditer(source_basis)
        }
        for match in STANDARD_MEASUREMENT_REGEX.finditer(step.instruction):
            found = match.group(0).lower()
            if found not in source_matches:
                issues.append(
                    ValidationIssue(
                        severity="ERROR",
                        code=ErrorCode.VALIDATION_ERROR,
                        path=f"{path_prefix}.instruction",
                        message=(
                            "AI-generated instruction introduced ungrounded measurement "
                            f"'{match.group(0)}' not present in spoken transcript or human input."
                        ),
                    )
                )
                break

    return issues


def validate_evidence_invariants(
    step: RecipeStep,
    path_prefix: str,
    *,
    valid_span_ids: set[str] | None = None,
    valid_frame_keys: set[str] | None = None,
    valid_observation_ids: set[str] | None = None,
    duration_ms: int | None = None,
) -> list[ValidationIssue]:
    """Verify six-label invariants, step traceability, timestamp bounds, and reference integrity."""
    issues: list[ValidationIssue] = []

    # 1. Step traceability (speech, flagged visual-only, or editor-added)
    if step.origin != StepOrigin.EDITOR_ADDED:
        has_speech = len(step.transcript_refs) > 0
        is_review_visual_only = (
            step.evidence_label == EvidenceLabel.VISUAL_ONLY
            and len(step.frame_refs) > 0
            and step.review_status in (ReviewStatus.NEEDS_REVIEW, ReviewStatus.FLAGGED)
        )
        if not has_speech and not is_review_visual_only and step.last_edited_by != "HUMAN":
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{path_prefix}.transcriptRefs",
                    message=(
                        "Generated step must cite at least one transcriptRef or be explicitly "
                        "marked EDITOR_ADDED (or VISUAL_ONLY pending review)."
                    ),
                )
            )

    # 2. Label-specific evidence invariants
    label = step.evidence_label
    if label == EvidenceLabel.CORROBORATED:
        if not step.transcript_refs or not step.frame_refs:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{path_prefix}.evidenceLabel",
                    message="CORROBORATED requires both transcriptRefs and frameRefs.",
                )
            )
    elif label == EvidenceLabel.PARTIALLY_CORROBORATED:
        if not step.transcript_refs or not step.frame_refs:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{path_prefix}.evidenceLabel",
                    message="PARTIALLY_CORROBORATED requires both transcriptRefs and frameRefs.",
                )
            )
        if step.origin == StepOrigin.AI_GENERATED and step.review_status == ReviewStatus.APPROVED:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{path_prefix}.reviewStatus",
                    message="AI-generated PARTIALLY_CORROBORATED step cannot start as APPROVED.",
                )
            )
    elif label == EvidenceLabel.SPEECH_ONLY:
        if step.origin != StepOrigin.EDITOR_ADDED and not step.transcript_refs:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{path_prefix}.transcriptRefs",
                    message="SPEECH_ONLY requires at least one transcriptRef.",
                )
            )
        if step.frame_refs:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{path_prefix}.frameRefs",
                    message="SPEECH_ONLY must not attach frameRefs claiming visual corroboration.",
                )
            )
    elif label == EvidenceLabel.VISUAL_ONLY:
        if not step.frame_refs:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{path_prefix}.frameRefs",
                    message="VISUAL_ONLY requires at least one frameRef.",
                )
            )
        if step.transcript_refs and step.last_edited_by != "HUMAN":
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{path_prefix}.transcriptRefs",
                    message="VISUAL_ONLY cannot cite transcriptRefs unless human-reconciled.",
                )
            )
        if step.last_edited_by != "HUMAN" and step.review_status not in (
            ReviewStatus.NEEDS_REVIEW,
            ReviewStatus.FLAGGED,
        ):
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{path_prefix}.reviewStatus",
                    message="VISUAL_ONLY observations require NEEDS_REVIEW or FLAGGED status.",
                )
            )
    elif label == EvidenceLabel.CONFLICT:
        if step.last_edited_by != "HUMAN" and step.review_status not in (
            ReviewStatus.NEEDS_REVIEW,
            ReviewStatus.FLAGGED,
        ):
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{path_prefix}.reviewStatus",
                    message="CONFLICT steps must require human review (NEEDS_REVIEW or FLAGGED).",
                )
            )
    elif label == EvidenceLabel.UNOBSERVABLE and (
        step.last_edited_by != "HUMAN"
        and step.review_status not in (ReviewStatus.NEEDS_REVIEW, ReviewStatus.FLAGGED)
    ):
        issues.append(
            ValidationIssue(
                severity="ERROR",
                code=ErrorCode.VALIDATION_ERROR,
                path=f"{path_prefix}.reviewStatus",
                message="UNOBSERVABLE steps must require human review (NEEDS_REVIEW or FLAGGED).",
            )
        )

    # 3. Reference existence checks
    if valid_span_ids is not None:
        for ref in step.transcript_refs:
            if ref not in valid_span_ids:
                issues.append(
                    ValidationIssue(
                        severity="ERROR",
                        code=ErrorCode.VALIDATION_ERROR,
                        path=f"{path_prefix}.transcriptRefs",
                        message=f"Unknown transcriptRef '{ref}'.",
                    )
                )

    if valid_frame_keys is not None:
        for ref in step.frame_refs:
            if ref not in valid_frame_keys:
                issues.append(
                    ValidationIssue(
                        severity="ERROR",
                        code=ErrorCode.VALIDATION_ERROR,
                        path=f"{path_prefix}.frameRefs",
                        message=f"Unknown frameRef '{ref}'.",
                    )
                )

    if valid_observation_ids is not None:
        for ref in step.observation_refs:
            if ref not in valid_observation_ids:
                issues.append(
                    ValidationIssue(
                        severity="ERROR",
                        code=ErrorCode.VALIDATION_ERROR,
                        path=f"{path_prefix}.observationRefs",
                        message=f"Unknown observationRef '{ref}'.",
                    )
                )

    # 4. Timestamp bounds
    if duration_ms is not None:
        bound = duration_ms + DURATION_TOLERANCE_MS
        if step.start_ms is not None and step.start_ms > bound:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{path_prefix}.startMs",
                    message=f"Step startMs {step.start_ms} exceeds clip duration bound {bound}ms.",
                )
            )
        if step.end_ms is not None and step.end_ms > bound:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{path_prefix}.endMs",
                    message=f"Step endMs {step.end_ms} exceeds clip duration bound {bound}ms.",
                )
            )

    return issues


def validate_recipe_document(
    doc: RecipeDocument,
    *,
    duration_sec: float | None = None,
    enforce_strict_refs: bool = True,
) -> ValidationResult:
    """Validate an entire derived RecipeDocument before persisting or serving to the UI."""
    issues: list[ValidationIssue] = []
    duration_ms = int(round(duration_sec * 1000)) if duration_sec is not None else None

    span_ids: set[str] = set()
    for idx, span in enumerate(doc.transcript_spans):
        if span.span_id in span_ids:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"transcriptSpans[{idx}].spanId",
                    message=f"Duplicate spanId '{span.span_id}'.",
                )
            )
        span_ids.add(span.span_id)
        if duration_ms is not None and span.end_ms > duration_ms + DURATION_TOLERANCE_MS:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"transcriptSpans[{idx}].endMs",
                    message=f"Transcript span endMs {span.end_ms} exceeds clip duration.",
                )
            )

    frame_keys: set[str] = set()
    for idx, frame in enumerate(doc.frames):
        try:
            validate_s3_key(frame.frame_key, S3Prefix.FRAMES, doc.session_id)
        except ValueError as exc:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"frames[{idx}].frameKey",
                    message=str(exc),
                )
            )
        if frame.frame_key in frame_keys:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"frames[{idx}].frameKey",
                    message=f"Duplicate frameKey '{frame.frame_key}'.",
                )
            )
        frame_keys.add(frame.frame_key)

    observation_ids: set[str] = set()
    for idx, obs in enumerate(doc.observations):
        if obs.observation_id in observation_ids:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"observations[{idx}].observationId",
                    message=f"Duplicate observationId '{obs.observation_id}'.",
                )
            )
        observation_ids.add(obs.observation_id)
        if enforce_strict_refs:
            for ref in obs.frame_refs:
                if ref not in frame_keys:
                    issues.append(
                        ValidationIssue(
                            severity="ERROR",
                            code=ErrorCode.VALIDATION_ERROR,
                            path=f"observations[{idx}].frameRefs",
                            message=f"Observation references unknown frameKey '{ref}'.",
                        )
                    )

    step_ids: set[str] = set()
    expected_order = 1
    for idx, step in enumerate(doc.steps):
        path_prefix = f"steps[{idx}]"
        if step.step_id in step_ids:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{path_prefix}.stepId",
                    message=f"Duplicate stepId '{step.step_id}'.",
                )
            )
        step_ids.add(step.step_id)

        if step.order != expected_order:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.VALIDATION_ERROR,
                    path=f"{path_prefix}.order",
                    message=f"Expected contiguous step order {expected_order}, got {step.order}.",
                )
            )
        expected_order += 1

        issues.extend(validate_quantity_and_text(step, path_prefix))
        issues.extend(
            validate_evidence_invariants(
                step,
                path_prefix,
                valid_span_ids=span_ids if enforce_strict_refs else None,
                valid_frame_keys=frame_keys if enforce_strict_refs else None,
                valid_observation_ids=observation_ids if enforce_strict_refs else None,
                duration_ms=duration_ms,
            )
        )

    has_errors = any(issue.severity == "ERROR" for issue in issues)
    return ValidationResult(
        valid=not has_errors,
        issues=issues,
        parsed_document=doc if not has_errors else None,
    )


def _parse_and_validate_raw(
    raw_json: str,
    *,
    duration_sec: float | None = None,
    enforce_strict_refs: bool = True,
) -> ValidationResult:
    try:
        payload = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        return ValidationResult(
            valid=False,
            issues=[
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.MALFORMED_MODEL_OUTPUT,
                    path="$",
                    message=(
                        f"Malformed JSON output: {exc.msg} at line {exc.lineno} col {exc.colno}"
                    ),
                )
            ],
        )

    if not isinstance(payload, dict):
        return ValidationResult(
            valid=False,
            issues=[
                ValidationIssue(
                    severity="ERROR",
                    code=ErrorCode.MALFORMED_MODEL_OUTPUT,
                    path="$",
                    message="Model JSON root must be an object matching RecipeDocument.",
                )
            ],
        )

    try:
        doc = RecipeDocument.model_validate(payload)
    except ValidationError as exc:
        issues = [
            ValidationIssue(
                severity="ERROR",
                code=ErrorCode.MALFORMED_MODEL_OUTPUT,
                path=".".join(str(part) for part in err["loc"]) or "$",
                message=err["msg"],
            )
            for err in exc.errors()
        ]
        return ValidationResult(valid=False, issues=issues)

    return validate_recipe_document(
        doc,
        duration_sec=duration_sec,
        enforce_strict_refs=enforce_strict_refs,
    )


def validate_and_repair_model_json(
    raw_json: str,
    *,
    repair_fn: Callable[[str, list[str]], str] | None = None,
    duration_sec: float | None = None,
    enforce_strict_refs: bool = True,
) -> tuple[ValidationResult, list[str]]:
    """Validate model JSON and permit at most ONE repair attempt (T-10).

    Always returns the full list of raw payload strings produced so callers can persist
    raw service output separately regardless of pass/fail.
    """
    raw_attempts = [raw_json]
    first_result = _parse_and_validate_raw(
        raw_json,
        duration_sec=duration_sec,
        enforce_strict_refs=enforce_strict_refs,
    )
    if first_result.valid or repair_fn is None:
        return first_result, raw_attempts

    repaired_json = repair_fn(raw_json, first_result.error_messages)
    raw_attempts.append(repaired_json)
    repaired_result = _parse_and_validate_raw(
        repaired_json,
        duration_sec=duration_sec,
        enforce_strict_refs=enforce_strict_refs,
    )
    repaired_result.used_repair_attempt = True
    return repaired_result, raw_attempts
