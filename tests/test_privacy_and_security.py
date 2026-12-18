"""Privacy, authorization, S3 isolation, log scrubbing, and secret-scanning security tests."""

from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from andaaz_processor import PipelineProcessor, sanitize_log_context
from andaaz_shared import (
    EvidenceLabel,
    ProcessingStatus,
    RecipeDocument,
    RecipeStep,
)
from local_mock import FakeAuditLogger, FakeObjectStorage, FakeSessionRepository, create_app

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES_DIR = REPO_ROOT / "fixtures" / "synthetic-demo"


def test_log_scrubber_strips_sensitive_media_transcript_and_secret_fields() -> None:
    dirty = {
        "sessionId": "sess-sec-1",
        "stage": "ANALYZING",
        "rawTranscript": "secret kitchen conversation",
        "text": "sensitive spoken words",
        "faceDescription": "person wearing glasses",
        "kitchenDetails": "small stove",
        "ownerToken": "tok-secret-123",
        "presignedUrl": "https://s3.example.com/signed?X-Amz-Signature=deadbeef",
        "event": "ok AKIAIOSFODNN7EXAMPLE Bearer supersecrettoken123",
    }
    cleaned = sanitize_log_context(dirty)
    assert cleaned["sessionId"] == "sess-sec-1"
    assert cleaned["stage"] == "ANALYZING"
    for forbidden in (
        "rawTranscript",
        "text",
        "faceDescription",
        "kitchenDetails",
        "ownerToken",
        "presignedUrl",
    ):
        assert forbidden not in cleaned
    assert "AKIAIOSFODNN7EXAMPLE" not in cleaned["event"]
    assert "supersecrettoken123" not in cleaned["event"]


def test_audit_logs_never_leak_transcript_words_or_tokens_during_full_run() -> None:
    storage = FakeObjectStorage()
    repo = FakeSessionRepository()
    logger = FakeAuditLogger()
    app = create_app(storage=storage, repo=repo, logger=logger)
    client = TestClient(app)

    created = client.post(
        "/v1/sessions",
        json={"languageCode": "hi-IN", "rightsType": "own", "consentConfirmed": True},
    ).json()
    sid, token = created["sessionId"], created["ownerToken"]
    headers = {"X-Session-Token": token}

    vid_key = f"incoming/{sid}/clip.mp4"
    frame_key = f"frames/{sid}/f1.jpg"
    storage.put_bytes(vid_key, b"mp4", content_type="video/mp4")
    storage.put_bytes(frame_key, b"jpg", content_type="image/jpeg")

    client.post(
        f"/v1/sessions/{sid}/complete",
        headers=headers,
        json={
            "sourceVideoKey": vid_key,
            "durationSec": 12.0,
            "frames": [
                {
                    "timestampMs": 1000,
                    "frameKey": frame_key,
                    "width": 640,
                    "height": 360,
                    "qualityLabel": "GOOD",
                    "checksum": "sha256-11112222",
                }
            ],
        },
    )
    raw_hi = json.loads((FIXTURES_DIR / "sample_hi_transcribe.json").read_text(encoding="utf-8"))

    def vision(*, session, spans, frames, **_kw):
        return json.dumps(
            RecipeDocument(
                session_id=session.session_id,
                status=ProcessingStatus.DRAFT_READY,
                language_code=session.language_code,
                draft_version=1,
                rights_type=session.rights_type,
                transcript_spans=spans,
                frames=frames,
                observations=[],
                steps=[
                    RecipeStep(
                        step_id="step-1",
                        order=1,
                        instruction="Stir ghee",
                        transcript_refs=[spans[0].span_id],
                        frame_refs=[frames[0].frame_key],
                        evidence_label=EvidenceLabel.CORROBORATED,
                        evidence_reason="Match",
                    )
                ],
            ).to_wire()
        )

    PipelineProcessor(
        storage=storage, repo=repo, vision_fn=vision, logger=logger
    ).handle_transcription_complete(session_id=sid, raw_transcribe_payload=raw_hi, attempt=1)
    serialized_logs = json.dumps(logger.events, ensure_ascii=False)
    assert token not in serialized_logs
    assert "कड़ाही" not in serialized_logs
    assert "इलायची" not in serialized_logs
    assert storage.public_access_blocked is True


def test_ownership_checks_block_unauthorized_or_cross_session_access() -> None:
    app = create_app()
    client = TestClient(app)

    s1 = client.post(
        "/v1/sessions",
        json={"languageCode": "en-IN", "rightsType": "own", "consentConfirmed": True},
    ).json()
    s2 = client.post(
        "/v1/sessions",
        json={"languageCode": "en-IN", "rightsType": "own", "consentConfirmed": True},
    ).json()

    # Missing token
    assert client.get(f"/v1/sessions/{s1['sessionId']}").status_code == 403
    # Wrong session token (s2 token used on s1)
    assert (
        client.get(
            f"/v1/sessions/{s1['sessionId']}",
            headers={"X-Session-Token": s2["ownerToken"]},
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/v1/sessions/{s1['sessionId']}",
            headers={"X-Session-Token": s2["ownerToken"]},
        ).status_code
        == 403
    )
    # Non-existent session
    assert (
        client.get(
            "/v1/sessions/sess-nonexistent",
            headers={"X-Session-Token": s1["ownerToken"]},
        ).status_code
        == 404
    )


def test_repository_contains_no_committed_aws_secrets_or_keys() -> None:
    key_pattern = re.compile(r"(?:AKIA|ASIA)[0-9A-Z]{16}")
    for folder in ("packages", "services", "fixtures", "docs"):
        target = REPO_ROOT / folder
        if not target.exists():
            continue
        for file_path in target.rglob("*"):
            if file_path.is_file() and "node_modules" not in file_path.parts:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
                assert not key_pattern.search(content), f"Potential AWS key found in {file_path}"
