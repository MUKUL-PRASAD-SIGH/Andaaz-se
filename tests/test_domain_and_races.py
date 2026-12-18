"""Domain mutation, optimistic concurrency, multithreaded race, and private export tests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from andaaz_processor import (
    DomainError,
    SessionDeletedError,
    VersionConflictError,
    apply_step_patch,
    merge_worker_results_safely,
    render_private_export,
)
from andaaz_shared import (
    EvidenceLabel,
    ExportFormat,
    Frame,
    FrameQualityLabel,
    PatchStepRequest,
    ProcessingStatus,
    Quantity,
    QuantityExactness,
    RecipeDocument,
    RecipeStep,
    ReviewStatus,
    RightsType,
    Session,
    StepOrigin,
    StepPatchAction,
    SupportedLanguage,
    TranscriptSpan,
    utc_now,
)
from local_mock import FakeSessionRepository


def _sample_session_and_steps() -> tuple[Session, list[RecipeStep]]:
    now = utc_now()
    session = Session(
        session_id="sess-dom-01",
        owner_id="usr-1",
        status=ProcessingStatus.REVIEW_REQUIRED,
        language_code=SupportedLanguage.HI_IN,
        rights_type=RightsType.CREATOR_PERMISSION,
        attribution_text="Creator Riya",
        consent_confirmed=True,
        created_at=now,
        updated_at=now,
        retention_until=now + timedelta(days=30),
        draft_version=1,
    )
    steps = [
        RecipeStep(
            step_id="step-1",
            order=1,
            instruction="Heat 2 spoons ghee",
            transcript_refs=["span-1"],
            frame_refs=["frames/sess-dom-01/f1.jpg"],
            evidence_label=EvidenceLabel.CORROBORATED,
            evidence_reason="Aligned",
            quantity=Quantity(
                spoken_text="do chammach", exactness=QuantityExactness.SPOKEN_NONSTANDARD_VESSEL
            ),
            review_status=ReviewStatus.DRAFT,
            version=1,
            start_ms=1000,
            end_ms=3000,
        ),
        RecipeStep(
            step_id="step-2",
            order=2,
            instruction="Add a little cardamom",
            transcript_refs=["span-2"],
            frame_refs=["frames/sess-dom-01/f2.jpg"],
            evidence_label=EvidenceLabel.CONFLICT,
            evidence_reason="Speech says pinch, frame ambiguous",
            quantity=Quantity(spoken_text="thoda sa", exactness=QuantityExactness.APPROXIMATE),
            review_status=ReviewStatus.NEEDS_REVIEW,
            version=1,
            start_ms=4000,
            end_ms=6000,
        ),
    ]
    return session, steps


def test_edit_approve_flag_merge_split_and_add_editor_step() -> None:
    session, steps = _sample_session_and_steps()

    # Flag step-1
    session, steps = apply_step_patch(
        session,
        steps,
        "step-1",
        PatchStepRequest(
            action=StepPatchAction.FLAG, expected_version=1, flag_reason="Check ghee smoke"
        ),
    )
    assert steps[0].review_status == ReviewStatus.FLAGGED
    assert steps[0].version == 2
    assert session.draft_version == 2

    # Split step-1 into 2 steps
    session, steps = apply_step_patch(
        session,
        steps,
        "step-1",
        PatchStepRequest(
            action=StepPatchAction.SPLIT,
            expected_version=2,
            split_instructions=["Warm kadhai", "Melt 2 spoons ghee"],
        ),
    )
    assert len(steps) == 3
    assert [s.order for s in steps] == [1, 2, 3]
    assert steps[0].split_from_step_id == "step-1"
    assert not steps[0].is_flagged and steps[0].flag_reason is None
    assert not steps[1].is_flagged and steps[1].flag_reason is None

    with pytest.raises(ValueError):
        PatchStepRequest(
            action=StepPatchAction.SPLIT,
            expected_version=1,
            split_instructions=["   ", "Only one real step"],
        )

    # Merge the two split steps back together
    session, steps = apply_step_patch(
        session,
        steps,
        steps[0].step_id,
        PatchStepRequest(
            action=StepPatchAction.MERGE,
            expected_version=1,
            merge_target_step_ids=[steps[1].step_id],
            instruction="Warm kadhai and melt 2 spoons ghee",
        ),
    )
    assert len(steps) == 2
    assert [s.order for s in steps] == [1, 2]
    assert len(steps[0].merged_from_step_ids) == 2

    # Add editor step
    session, steps = apply_step_patch(
        session,
        steps,
        "new",
        PatchStepRequest(
            action=StepPatchAction.ADD_EDITOR_STEP,
            expected_version=session.draft_version,
            instruction="Serve hot.",
        ),
    )
    assert len(steps) == 3
    assert [s.order for s in steps] == [1, 2, 3]
    assert steps[2].origin == StepOrigin.EDITOR_ADDED

    # Splitting an unresolved CONFLICT step preserves NEEDS_REVIEW
    _s_conf, split_conflict = apply_step_patch(
        session,
        steps,
        "step-2",
        PatchStepRequest(
            action=StepPatchAction.SPLIT,
            expected_version=1,
            split_instructions=["Check spoon claim", "Check handful frame"],
        ),
    )
    conflict_children = [s for s in split_conflict if s.split_from_step_id == "step-2"]
    assert len(conflict_children) == 2
    assert all(s.review_status == ReviewStatus.NEEDS_REVIEW for s in conflict_children)

    # Cue-only EDIT on unresolved CONFLICT step keeps NEEDS_REVIEW
    _s_cue, cue_edited = apply_step_patch(
        session,
        steps,
        "step-2",
        PatchStepRequest(
            action=StepPatchAction.EDIT, expected_version=1, cue="Check spoon vs hand"
        ),
    )
    cue_step = next(s for s in cue_edited if s.step_id == "step-2")
    assert cue_step.review_status == ReviewStatus.NEEDS_REVIEW

    # Approving CONFLICT step without resolving instruction/label is blocked
    with pytest.raises(DomainError):
        apply_step_patch(
            session,
            steps,
            "step-2",
            PatchStepRequest(action=StepPatchAction.APPROVE, expected_version=1),
        )

    # Resolve step-2 and approve all steps -> session becomes APPROVED
    session, steps = apply_step_patch(
        session,
        steps,
        "step-2",
        PatchStepRequest(
            action=StepPatchAction.APPROVE,
            expected_version=1,
            evidence_label=EvidenceLabel.PARTIALLY_CORROBORATED,
            instruction="Add a pinch of cardamom (reviewer confirmed).",
        ),
    )
    session, steps = apply_step_patch(
        session,
        steps,
        steps[0].step_id,
        PatchStepRequest(action=StepPatchAction.APPROVE, expected_version=steps[0].version),
    )
    session, steps = apply_step_patch(
        session,
        steps,
        steps[2].step_id,
        PatchStepRequest(action=StepPatchAction.APPROVE, expected_version=steps[2].version),
    )
    assert session.status == ProcessingStatus.APPROVED


def test_multithreaded_concurrent_patch_race_allows_only_one_winner() -> None:
    repo = FakeSessionRepository()
    session, steps = _sample_session_and_steps()
    fresh_session = session.model_copy(
        update={"status": ProcessingStatus.ANALYZING, "draft_version": 0}
    )
    repo.create_session(fresh_session, "tok-race")
    repo.persist_recipe_result(
        session_id=session.session_id,
        expected_draft_version=0,
        new_draft_version=1,
        new_status=ProcessingStatus.REVIEW_REQUIRED,
        spans=[],
        observations=[],
        steps=steps,
    )

    def attempt_edit(new_text: str) -> str:
        cur_session, _, _, _, cur_steps = repo.get_recipe_bundle(session.session_id)
        try:
            updated_s, updated_st = apply_step_patch(
                cur_session,
                cur_steps,
                "step-1",
                PatchStepRequest(
                    action=StepPatchAction.EDIT, expected_version=1, instruction=new_text
                ),
            )
            repo.save_steps_conditional(
                session_id=session.session_id,
                expected_draft_version=1,
                updated_session=updated_s,
                updated_steps=updated_st,
            )
            return "WINNER"
        except VersionConflictError:
            return "CONFLICT"

    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(attempt_edit, ["Edit A", "Edit B", "Edit C", "Edit D"]))

    assert outcomes.count("WINNER") == 1
    assert outcomes.count("CONFLICT") == 3


def test_late_worker_retry_cannot_overwrite_human_edit_or_deleted_session() -> None:
    session, steps = _sample_session_and_steps()
    edited_session, edited_steps = apply_step_patch(
        session,
        steps,
        "step-1",
        PatchStepRequest(
            action=StepPatchAction.EDIT, expected_version=1, instruction="Human fixed step 1"
        ),
    )

    # Retry from old draftVersion=1 is rejected
    with pytest.raises(VersionConflictError):
        merge_worker_results_safely(
            session=edited_session,
            existing_steps=edited_steps,
            worker_steps=steps,
            expected_draft_version=1,
        )

    # Selective recompute at matching draftVersion=2 preserves human step-1 verbatim
    recomputed_step_1 = steps[0].model_copy(update={"instruction": "Old AI phrasing"})
    recomputed_step_3 = steps[0].model_copy(
        update={"step_id": "step-3", "order": 3, "instruction": "New AI step 3"}
    )
    merged = merge_worker_results_safely(
        session=edited_session,
        existing_steps=edited_steps,
        worker_steps=[recomputed_step_1, recomputed_step_3],
        expected_draft_version=edited_session.draft_version,
    )
    assert merged[0].instruction == "Human fixed step 1"
    assert any(s.step_id == "step-3" for s in merged)

    deleting = edited_session.model_copy(update={"status": ProcessingStatus.DELETING})
    with pytest.raises(SessionDeletedError):
        merge_worker_results_safely(
            session=deleting,
            existing_steps=edited_steps,
            worker_steps=steps,
            expected_draft_version=edited_session.draft_version,
        )


def test_private_export_requires_approval_and_escapes_html_attribution() -> None:
    session, steps = _sample_session_and_steps()
    doc = RecipeDocument(
        session_id=session.session_id,
        status=ProcessingStatus.REVIEW_REQUIRED,
        language_code=SupportedLanguage.HI_IN,
        draft_version=1,
        attribution_text="Creator <script>alert(1)</script>",
        rights_type=RightsType.CREATOR_PERMISSION,
        transcript_spans=[
            TranscriptSpan(
                span_id="span-1",
                text="दो चम्मच घी",
                start_ms=1000,
                end_ms=3000,
                word_confidence=0.95,
                language_code=SupportedLanguage.HI_IN,
                raw_item_ref="results.items[0]",
            )
        ],
        frames=[
            Frame(
                timestamp_ms=1500,
                frame_key="frames/sess-dom-01/f1.jpg",
                width=640,
                height=360,
                quality_label=FrameQualityLabel.GOOD,
                checksum="sha256-12345678",
            )
        ],
        observations=[],
        steps=[
            steps[0].model_copy(
                update={"review_status": ReviewStatus.APPROVED, "last_edited_by": "HUMAN"}
            )
        ],
    )

    with pytest.raises(DomainError):
        render_private_export(doc, ExportFormat.MARKDOWN)

    approved_doc = doc.model_copy(
        update={
            "status": ProcessingStatus.APPROVED,
            "steps": [
                steps[0].model_copy(
                    update={"review_status": ReviewStatus.APPROVED, "last_edited_by": "HUMAN"}
                ),
                RecipeStep(
                    step_id="step-ed-1",
                    order=2,
                    instruction="Garnish and serve.",
                    evidence_label=EvidenceLabel.UNOBSERVABLE,
                    evidence_reason="Editor-added step without linked source evidence.",
                    origin=StepOrigin.EDITOR_ADDED,
                    review_status=ReviewStatus.APPROVED,
                    last_edited_by="HUMAN",
                ),
            ],
        }
    )
    md = render_private_export(approved_doc, ExportFormat.MARKDOWN)
    assert "Creator <script>alert(1)</script>" in md
    assert "SPOKEN_NONSTANDARD_VESSEL" in md
    assert "Editor-added (no video timestamp)" in md
    assert "Nonems" not in md

    rendered_html = render_private_export(approved_doc, ExportFormat.HTML)
    assert "<script>" not in rendered_html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered_html
    assert "Editor-added (no video timestamp)" in rendered_html
    assert "Nonems" not in rendered_html
