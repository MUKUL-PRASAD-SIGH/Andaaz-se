"""Extra edge, boundary, fuzz, and multi-operation stress tests beyond baseline PRD matrix."""

from __future__ import annotations

from datetime import timedelta

import pytest

from andaaz_processor import (
    apply_step_patch,
    parse_aws_transcribe_json,
    validate_frame_manifest,
    validate_quantity_and_text,
)
from andaaz_shared import (
    MAX_CLIP_DURATION_SEC,
    MAX_FRAMES_PER_SESSION,
    EvidenceLabel,
    Frame,
    FrameQualityLabel,
    GestureClass,
    PatchStepRequest,
    ProcessingStatus,
    Quantity,
    QuantityExactness,
    RecipeStep,
    ReviewStatus,
    RightsType,
    Session,
    StepOrigin,
    StepPatchAction,
    SupportedLanguage,
    utc_now,
)


@pytest.mark.parametrize(
    "spoken_phrase",
    [
        "thoda sa",
        "thodi si",
        "zara sa",
        "mutthi bhar",
        "chutki bhar",
        "swaad anusar",
        "andaaze se",
        "a little",
        "pinch of salt",
        "handful",
        "to taste",
        "do chammach",
        "1 katori",
        "2 spoons",
    ],
)
def test_vague_or_nonstandard_spoken_amounts_cannot_be_marked_measured(spoken_phrase: str) -> None:
    step = RecipeStep(
        step_id="step-fuzz-1",
        order=1,
        instruction="Add ingredient as shown.",
        transcript_refs=["span-1"],
        frame_refs=["frames/sess-1/f1.jpg"],
        evidence_label=EvidenceLabel.CORROBORATED,
        evidence_reason="Aligned",
        quantity=Quantity(
            spoken_text=spoken_phrase,
            normalized_value=5.0,
            unit="g",
            exactness=QuantityExactness.MEASURED_SPOKEN,
        ),
    )
    issues = validate_quantity_and_text(step, "steps[0]")
    assert any(i.severity == "ERROR" for i in issues)


@pytest.mark.parametrize(
    ("instruction", "should_fail"),
    [
        ("Add 5g cardamom powder.", True),
        ("Add 2.5 tsp cumin.", True),
        ("Add 1/2 tsp salt.", True),
        ("Add ½ tsp turmeric.", True),
        ("Add one teaspoon cardamom.", True),
        ("Add aadha tsp cumin.", True),
        ("Pour 150 ml water.", True),
        ("Roast at 180°C.", True),
        ("Bake at 190 deg C.", True),
        ("Add a little cardamom powder.", False),
        ("Add 2 spoons ghee as spoken.", False),
        ("Add two spoons ghee as spoken.", False),
    ],
)
def test_ai_prose_measurement_injection_detector(instruction: str, should_fail: bool) -> None:
    step = RecipeStep(
        step_id="step-fuzz-2",
        order=1,
        instruction=instruction,
        source_language_quote="थोड़ा सा मसाला डालें",
        transcript_refs=["span-1"],
        frame_refs=["frames/sess-1/f1.jpg"],
        evidence_label=EvidenceLabel.CORROBORATED,
        evidence_reason="Aligned",
        quantity=Quantity(spoken_text="थोड़ा सा", exactness=QuantityExactness.APPROXIMATE),
        gesture_class=GestureClass.PINCH,
        origin=StepOrigin.AI_GENERATED,
    )
    errors = [i for i in validate_quantity_and_text(step, "steps[0]") if i.severity == "ERROR"]
    assert bool(errors) is should_fail


def test_transcribe_parser_handles_gaps_devanagari_danda_and_confidence_boundary() -> None:
    raw = {
        "results": {
            "items": [
                {
                    "start_time": "0.50",
                    "end_time": "0.80",
                    "alternatives": [{"confidence": "0.699", "content": "जीरा"}],
                    "type": "pronunciation",
                },
                {
                    "start_time": "0.85",
                    "end_time": "1.10",
                    "alternatives": [{"confidence": "0.700", "content": "डालें"}],
                    "type": "pronunciation",
                },
                {"alternatives": [{"confidence": "0.0", "content": "।"}], "type": "punctuation"},
                {
                    "start_time": "3.50",
                    "end_time": "4.00",
                    "alternatives": [{"confidence": "0.99", "content": "हिलाएं"}],
                    "type": "pronunciation",
                },
            ]
        }
    }
    spans = parse_aws_transcribe_json(raw, SupportedLanguage.HI_IN, max_gap_ms=1200)
    assert len(spans) == 2
    assert spans[0].words[0].is_low_confidence is True
    assert spans[0].words[1].is_low_confidence is False
    assert spans[0].has_low_confidence_words is True
    assert spans[1].has_low_confidence_words is False


def test_clip_duration_and_frame_count_boundaries() -> None:
    valid_frames = [
        Frame(
            timestamp_ms=idx * 2000,
            frame_key=f"frames/sess-b/f-{idx:02d}.jpg",
            width=1280,
            height=720,
            quality_label=FrameQualityLabel.GOOD,
            checksum=f"sha256-{idx:08d}",
        )
        for idx in range(MAX_FRAMES_PER_SESSION)
    ]
    usable, issues = validate_frame_manifest(
        "sess-b", valid_frames, duration_sec=MAX_CLIP_DURATION_SEC
    )
    assert len(usable) == MAX_FRAMES_PER_SESSION
    assert not any(i.severity == "ERROR" for i in issues)

    too_many = valid_frames + [
        Frame(
            timestamp_ms=101000,
            frame_key="frames/sess-b/f-extra.jpg",
            width=1280,
            height=720,
            quality_label=FrameQualityLabel.GOOD,
            checksum="sha256-extra999",
        )
    ]
    _, err_issues = validate_frame_manifest("sess-b", too_many, duration_sec=MAX_CLIP_DURATION_SEC)
    assert any("exceeds maximum 50" in i.message for i in err_issues)

    _, dur_issues = validate_frame_manifest("sess-b", valid_frames[:2], duration_sec=120.5)
    assert any(i.code.value == "INVALID_MEDIA" for i in dur_issues)


def test_chained_split_edit_merge_add_preserves_order_and_provenance() -> None:
    now = utc_now()
    session = Session(
        session_id="sess-chain",
        owner_id="usr-1",
        status=ProcessingStatus.DRAFT_READY,
        language_code=SupportedLanguage.EN_IN,
        rights_type=RightsType.OWN,
        consent_confirmed=True,
        created_at=now,
        updated_at=now,
        retention_until=now + timedelta(days=30),
        draft_version=1,
    )
    steps = [
        RecipeStep(
            step_id="step-a",
            order=1,
            instruction="Boil milk and add sugar",
            transcript_refs=["span-1"],
            frame_refs=["frames/sess-chain/f1.jpg"],
            evidence_label=EvidenceLabel.CORROBORATED,
            evidence_reason="Aligned",
            review_status=ReviewStatus.DRAFT,
        ),
        RecipeStep(
            step_id="step-b",
            order=2,
            instruction="Simmer for a bit",
            transcript_refs=["span-2"],
            frame_refs=[],
            evidence_label=EvidenceLabel.SPEECH_ONLY,
            evidence_reason="Speech only",
            review_status=ReviewStatus.DRAFT,
        ),
    ]

    session, steps = apply_step_patch(
        session,
        steps,
        "step-a",
        PatchStepRequest(
            action=StepPatchAction.SPLIT,
            expected_version=1,
            split_instructions=["Boil milk", "Add sugar"],
        ),
    )
    assert [s.order for s in steps] == [1, 2, 3]

    session, steps = apply_step_patch(
        session,
        steps,
        steps[1].step_id,
        PatchStepRequest(
            action=StepPatchAction.EDIT,
            expected_version=1,
            quantity=Quantity(
                spoken_text="2 tbsp",
                normalized_value=2.0,
                unit="tbsp",
                exactness=QuantityExactness.HUMAN_ENTERED,
            ),
        ),
    )
    assert steps[1].quantity.normalized_value == 2.0

    session, steps = apply_step_patch(
        session,
        steps,
        steps[0].step_id,
        PatchStepRequest(
            action=StepPatchAction.ADD_EDITOR_STEP,
            expected_version=steps[0].version,
            instruction="Check pan heat before adding milk.",
        ),
    )
    assert [s.order for s in steps] == [1, 2, 3, 4]
    assert steps[1].origin == StepOrigin.EDITOR_ADDED
