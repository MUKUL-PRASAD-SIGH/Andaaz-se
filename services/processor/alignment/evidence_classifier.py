"""Deterministic six-label classification from explicit evidence signals."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from services.processor.types import EvidenceLabel


@dataclass(frozen=True, slots=True)
class EvidenceSignals:
    speech_present: bool
    visual_observable: bool
    visual_evidence_present: bool
    speech_visual_match: bool = False
    partial_match: bool = False
    conflict: bool = False
    transcript_refs: tuple[str, ...] = ()
    frame_refs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class EvidenceDecision:
    label: EvidenceLabel
    reason: str
    transcript_refs: tuple[str, ...]
    frame_refs: tuple[str, ...]


_REASONS = {
    EvidenceLabel.CORROBORATED: "Speech and visible evidence agree in the selected context.",
    EvidenceLabel.PARTIALLY_CORROBORATED: "Some visual evidence supports the speech, but the match is incomplete.",
    EvidenceLabel.SPEECH_ONLY: "The instruction was spoken, but a matching action is not visible in usable frames.",
    EvidenceLabel.VISUAL_ONLY: "An action is visible, but no corresponding instruction was found in speech.",
    EvidenceLabel.CONFLICT: "The speech and visible evidence conflict; review the source before approval.",
    EvidenceLabel.UNOBSERVABLE: "The selected frames do not provide usable evidence for this event.",
}


def classify_evidence(signals: EvidenceSignals) -> EvidenceDecision:
    """Assign one label without resolving contradictions or guessing missing evidence."""

    _validate_signals(signals)

    if signals.conflict:
        label = EvidenceLabel.CONFLICT
    elif not signals.visual_observable:
        label = EvidenceLabel.UNOBSERVABLE
    elif not signals.speech_present:
        label = (
            EvidenceLabel.VISUAL_ONLY
            if signals.visual_evidence_present
            else EvidenceLabel.UNOBSERVABLE
        )
    elif signals.partial_match:
        label = EvidenceLabel.PARTIALLY_CORROBORATED
    elif signals.speech_visual_match:
        label = EvidenceLabel.CORROBORATED
    elif signals.visual_evidence_present:
        # A visible but unrelated event does not support the spoken instruction.
        label = EvidenceLabel.SPEECH_ONLY
    else:
        label = EvidenceLabel.SPEECH_ONLY

    return EvidenceDecision(
        label=label,
        reason=_REASONS[label],
        transcript_refs=tuple(signals.transcript_refs),
        frame_refs=tuple(signals.frame_refs),
    )


def _validate_signals(signals: EvidenceSignals) -> None:
    boolean_fields = (
        "speech_present",
        "visual_observable",
        "visual_evidence_present",
        "speech_visual_match",
        "partial_match",
        "conflict",
    )
    for field_name in boolean_fields:
        if not isinstance(getattr(signals, field_name), bool):
            raise ValueError(f"{field_name} must be a boolean")

    if signals.conflict and not (
        signals.speech_present
        and signals.visual_observable
        and signals.visual_evidence_present
    ):
        raise ValueError("conflict requires speech and observable visual evidence")
    if (signals.speech_visual_match or signals.partial_match) and not (
        signals.speech_present
        and signals.visual_observable
        and signals.visual_evidence_present
    ):
        raise ValueError("a speech/visual match requires both evidence sources")
    if sum((signals.speech_visual_match, signals.partial_match, signals.conflict)) > 1:
        raise ValueError("match, partial_match and conflict are mutually exclusive")

    _validate_refs(signals.transcript_refs, "transcript_refs")
    _validate_refs(signals.frame_refs, "frame_refs")


def _validate_refs(refs: Sequence[str], field_name: str) -> None:
    if not isinstance(refs, (tuple, list)):
        raise ValueError(f"{field_name} must be a sequence of strings")
    if any(not isinstance(ref, str) or not ref.strip() for ref in refs):
        raise ValueError(f"{field_name} entries must be non-empty strings")
