"""Deterministic validator tests: malformed JSON + 1 repair, quantities, evidence, frames."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from andaaz_processor import (
    validate_and_repair_model_json,
    validate_frame_manifest,
    validate_recipe_document,
    validate_s3_key,
    validate_session_creation,
)
from andaaz_shared import (
    CreateSessionRequest,
    ErrorCode,
    EvidenceLabel,
    Frame,
    FrameOrientation,
    FrameQualityLabel,
    FrameSeekStatus,
    GestureClass,
    ProcessingStatus,
    Quantity,
    QuantityExactness,
    RecipeDocument,
    RecipeStep,
    ReviewStatus,
    RightsType,
    S3Prefix,
    StepOrigin,
    SupportedLanguage,
    TranscriptSpan,
)


def _base_doc(**overrides: object) -> RecipeDocument:
    span = TranscriptSpan(
        span_id="span-001",
        text="थोड़ा सा इलायची डालें",
        start_ms=1000,
        end_ms=3000,
        word_confidence=0.91,
        language_code=SupportedLanguage.HI_IN,
        raw_item_ref="results.items[0]",
    )
    frame = Frame(
        timestamp_ms=2000,
        frame_key="frames/sess-val-01/frame-002000.jpg",
        width=1280,
        height=720,
        quality_label=FrameQualityLabel.GOOD,
        checksum="sha256-abcdef12",
        orientation=FrameOrientation.LANDSCAPE,
    )
    step = RecipeStep(
        step_id="step-001",
        order=1,
        instruction="Add a little cardamom.",
        source_language_quote="थोड़ा सा इलायची डालें",
        transcript_refs=["span-001"],
        frame_refs=["frames/sess-val-01/frame-002000.jpg"],
        evidence_label=EvidenceLabel.CORROBORATED,
        evidence_reason="Spoken instruction corroborated by visible pinch.",
        quantity=Quantity(spoken_text="thoda sa", exactness=QuantityExactness.APPROXIMATE),
        gesture_class=GestureClass.PINCH,
        start_ms=1000,
        end_ms=3000,
        review_status=ReviewStatus.DRAFT,
    )
    defaults: dict[str, object] = {
        "session_id": "sess-val-01",
        "status": ProcessingStatus.DRAFT_READY,
        "language_code": SupportedLanguage.HI_IN,
        "draft_version": 1,
        "rights_type": RightsType.OWN,
        "transcript_spans": [span],
        "frames": [frame],
        "observations": [],
        "steps": [step],
    }
    defaults.update(overrides)
    return RecipeDocument(**defaults)  # type: ignore[arg-type]


def test_t10_malformed_json_allows_single_repair_then_succeeds() -> None:
    good_json = json.dumps(_base_doc().to_wire())
    bad_json = '{"sessionId": "sess-val-01", broken'
    repair_calls = 0

    def repair_once(_raw: str, errors: list[str]) -> str:
        nonlocal repair_calls
        repair_calls += 1
        assert errors
        return good_json

    result, attempts = validate_and_repair_model_json(
        bad_json, repair_fn=repair_once, duration_sec=10.0
    )
    assert repair_calls == 1
    assert len(attempts) == 2
    assert result.valid
    assert result.used_repair_attempt
    assert result.parsed_document is not None


def test_t10_malformed_json_fails_safely_after_one_repair_attempt() -> None:
    repair_calls = 0

    def still_broken(_raw: str, _errors: list[str]) -> str:
        nonlocal repair_calls
        repair_calls += 1
        return '{"sessionId": "sess-val-01", "unexpectedHallucinatedKey": 42}'

    result, attempts = validate_and_repair_model_json(
        "{not json", repair_fn=still_broken, duration_sec=10.0
    )
    assert repair_calls == 1
    assert len(attempts) == 2
    assert not result.valid
    assert result.parsed_document is None
    assert any(issue.code == ErrorCode.MALFORMED_MODEL_OUTPUT for issue in result.issues)


def test_quantity_model_rejects_ungrounded_numeric_conversion() -> None:
    with pytest.raises(ValidationError):
        Quantity(
            spoken_text="thoda sa",
            normalized_value=1.0,
            unit="tsp",
            exactness=QuantityExactness.APPROXIMATE,
        )
    with pytest.raises(ValidationError):
        Quantity(
            spoken_text=None,
            normalized_value=5.0,
            unit="g",
            exactness=QuantityExactness.GESTURE_ONLY,
        )
    with pytest.raises(ValidationError):
        Quantity(
            spoken_text="100 grams",
            normalized_value=None,
            unit=None,
            exactness=QuantityExactness.MEASURED_SPOKEN,
        )


def test_validator_catches_ai_sneaking_numeric_unit_into_instruction_or_approximate_claim() -> None:
    doc = _base_doc()
    sneaky_step = doc.steps[0].model_copy(
        update={
            "instruction": "Add 1 tsp cardamom powder.",
            "quantity": Quantity(spoken_text="thoda sa", exactness=QuantityExactness.APPROXIMATE),
        }
    )
    res = validate_recipe_document(
        doc.model_copy(update={"steps": [sneaky_step]}), duration_sec=10.0
    )
    assert not res.valid
    assert any("ungrounded measurement" in msg for msg in res.error_messages)

    # Ungrounded cooking times invented in prose must also be rejected when not spoken
    sneaky_time = doc.steps[0].model_copy(
        update={
            "instruction": "Cook cardamom for 5 minutes.",
            "quantity": Quantity(spoken_text="thoda sa", exactness=QuantityExactness.APPROXIMATE),
        }
    )
    assert not validate_recipe_document(
        doc.model_copy(update={"steps": [sneaky_time]}), duration_sec=10.0
    ).valid

    # Spoken time present in source_language_quote is permitted
    spoken_time = doc.steps[0].model_copy(
        update={
            "instruction": "Simmer for 2 minutes.",
            "source_language_quote": "2 minutes tak pakayein",
            "quantity": Quantity(spoken_text="thoda sa", exactness=QuantityExactness.APPROXIMATE),
        }
    )
    assert validate_recipe_document(
        doc.model_copy(update={"steps": [spoken_time]}), duration_sec=10.0
    ).valid

    bad_measured = doc.steps[0].model_copy(
        update={
            "quantity": Quantity(
                spoken_text="thoda sa",
                normalized_value=1.0,
                unit="tsp",
                exactness=QuantityExactness.MEASURED_SPOKEN,
            )
        }
    )
    res2 = validate_recipe_document(
        doc.model_copy(update={"steps": [bad_measured]}), duration_sec=10.0
    )
    assert not res2.valid
    assert any("approximate or a non-standard vessel" in msg for msg in res2.error_messages)


def test_human_entered_measurement_is_permitted() -> None:
    doc = _base_doc()
    human_step = doc.steps[0].model_copy(
        update={
            "instruction": "Add 1 tsp cardamom powder (human measured).",
            "quantity": Quantity(
                spoken_text="thoda sa",
                normalized_value=1.0,
                unit="tsp",
                exactness=QuantityExactness.HUMAN_ENTERED,
            ),
            "last_edited_by": "HUMAN",
        }
    )
    res = validate_recipe_document(
        doc.model_copy(update={"steps": [human_step]}), duration_sec=10.0
    )
    assert res.valid


def test_evidence_label_invariants_across_all_six_labels() -> None:
    doc = _base_doc()
    base_step = doc.steps[0]

    # SPEECH_ONLY must not attach frame_refs
    speech_with_frames = base_step.model_copy(update={"evidence_label": EvidenceLabel.SPEECH_ONLY})
    assert not validate_recipe_document(
        doc.model_copy(update={"steps": [speech_with_frames]})
    ).valid

    # VISUAL_ONLY must not start as DRAFT/APPROVED and must have no transcript_refs
    visual_draft = base_step.model_copy(
        update={
            "evidence_label": EvidenceLabel.VISUAL_ONLY,
            "transcript_refs": [],
            "review_status": ReviewStatus.DRAFT,
        }
    )
    assert not validate_recipe_document(doc.model_copy(update={"steps": [visual_draft]})).valid

    visual_needs_review = visual_draft.model_copy(
        update={"review_status": ReviewStatus.NEEDS_REVIEW}
    )
    assert validate_recipe_document(doc.model_copy(update={"steps": [visual_needs_review]})).valid

    # CONFLICT cannot auto-approve
    conflict_approved = base_step.model_copy(
        update={"evidence_label": EvidenceLabel.CONFLICT, "review_status": ReviewStatus.APPROVED}
    )
    assert not validate_recipe_document(doc.model_copy(update={"steps": [conflict_approved]})).valid

    # EDITOR_ADDED allowed without transcript or frame refs
    editor_step = base_step.model_copy(
        update={
            "origin": StepOrigin.EDITOR_ADDED,
            "transcript_refs": [],
            "frame_refs": [],
            "evidence_label": EvidenceLabel.UNOBSERVABLE,
            "review_status": ReviewStatus.APPROVED,
            "last_edited_by": "HUMAN",
        }
    )
    assert validate_recipe_document(doc.model_copy(update={"steps": [editor_step]})).valid

    # Phantom observationRefs rejected even when observations list is empty
    phantom_obs = base_step.model_copy(update={"observation_refs": ["obs-missing"]})
    res_obs = validate_recipe_document(
        doc.model_copy(update={"observations": [], "steps": [phantom_obs]})
    )
    assert not res_obs.valid
    assert any("Unknown observationRef" in msg for msg in res_obs.error_messages)


def test_frame_manifest_and_s3_prefix_validation() -> None:
    validate_s3_key("incoming/sess-1/clip.mp4", S3Prefix.INCOMING, "sess-1")
    with pytest.raises(ValueError):
        validate_s3_key("incoming/sess-2/clip.mp4", S3Prefix.INCOMING, "sess-1")
    with pytest.raises(ValueError):
        validate_s3_key("frames/sess-1/../sess-2/x.jpg", S3Prefix.FRAMES, "sess-1")

    bad_frames = [
        Frame(
            timestamp_ms=2000,
            frame_key="frames/sess-1/f1.jpg",
            width=1280,
            height=720,
            quality_label=FrameQualityLabel.UNUSABLE,
            checksum="sha256-11111111",
            orientation=FrameOrientation.PORTRAIT,  # mismatch width > height
            seek_status=FrameSeekStatus.FAILED,
        )
    ]
    usable, issues = validate_frame_manifest("sess-1", bad_frames, duration_sec=10.0)
    assert usable == []
    assert any(i.code == ErrorCode.NO_USABLE_FRAMES for i in issues)
    assert any("Portrait frame cannot have width > height" in i.message for i in issues)


def test_session_creation_validation_gates() -> None:
    lang, issues = validate_session_creation(
        CreateSessionRequest(
            language_code="fr-FR",
            rights_type=RightsType.LICENSED,
            consent_confirmed=False,
            attribution_text=None,
        )
    )
    assert lang is None
    codes = {i.code for i in issues}
    assert ErrorCode.UNSUPPORTED_LANGUAGE in codes
    assert ErrorCode.RIGHTS_OR_CONSENT_MISSING in codes

    _lang2, url_issues = validate_session_creation(
        CreateSessionRequest(
            language_code="hi-IN",
            rights_type=RightsType.CREATOR_PERMISSION,
            consent_confirmed=True,
            attribution_text="Creator",
            source_url="javascript:alert(1)",
        )
    )
    assert any(i.path == "sourceUrl" for i in url_issues)
