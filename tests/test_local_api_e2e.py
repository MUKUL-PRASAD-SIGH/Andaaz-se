"""End-to-end HTTP integration tests across all 7 frozen FastAPI endpoints."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from andaaz_processor import PipelineProcessor
from andaaz_shared import (
    EvidenceLabel,
    ProcessingStatus,
    Quantity,
    QuantityExactness,
    RecipeDocument,
    RecipeStep,
    ReviewStatus,
    utc_now,
)
from local_mock import FakeAuditLogger, FakeObjectStorage, FakeSessionRepository, create_app

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic-demo"


def test_full_http_e2e_journey_including_t13_upload_retry_and_export_delete() -> None:
    storage = FakeObjectStorage()
    repo = FakeSessionRepository()
    logger = FakeAuditLogger()
    app = create_app(storage=storage, repo=repo, logger=logger)
    client = TestClient(app)

    # Health check & CORS origin verification
    health_ok = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert health_ok.status_code == 200
    assert health_ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    health_evil = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in health_evil.headers

    # Unsupported language blocked (T-14)
    bad_lang = client.post(
        "/v1/sessions",
        json={"languageCode": "es-ES", "rightsType": "own", "consentConfirmed": True},
    )
    assert bad_lang.status_code == 400
    assert bad_lang.json()["error"]["code"] == "UNSUPPORTED_LANGUAGE"

    # Missing consent blocked
    no_consent = client.post(
        "/v1/sessions",
        json={"languageCode": "hi-IN", "rightsType": "own", "consentConfirmed": False},
    )
    assert no_consent.status_code == 400
    assert no_consent.json()["error"]["code"] == "RIGHTS_OR_CONSENT_MISSING"

    # Create valid session
    created = client.post(
        "/v1/sessions",
        json={
            "languageCode": "hi-IN",
            "rightsType": "creator_permission",
            "consentConfirmed": True,
            "attributionText": "Home Cook Asha",
            "sourceUrl": "https://example.invalid/asha-clip",
        },
    )
    assert created.status_code == 201
    sess_payload = created.json()
    sid = sess_payload["sessionId"]
    token = sess_payload["ownerToken"]
    headers = {"X-Session-Token": token}

    # Request presigned upload URLs for video + frame
    v_url_res = client.post(
        f"/v1/sessions/{sid}/upload-url",
        headers=headers,
        json={
            "assetType": "VIDEO",
            "fileName": "halwa.mp4",
            "contentType": "video/mp4",
            "contentLengthBytes": 50000,
        },
    )
    assert v_url_res.status_code == 200
    v_key = v_url_res.json()["objectKey"]
    v_token = v_url_res.json()["uploadUrl"].split("/")[-1]

    f_url_res = client.post(
        f"/v1/sessions/{sid}/upload-url",
        headers=headers,
        json={
            "assetType": "FRAME",
            "fileName": "f0.jpg",
            "contentType": "image/jpeg",
            "contentLengthBytes": 5000,
            "timestampMs": 2000,
        },
    )
    assert f_url_res.status_code == 200
    f_key = f_url_res.json()["objectKey"]
    f_token = f_url_res.json()["uploadUrl"].split("/")[-1]

    # T-13: Upload interrupted (only video uploaded, frame missing) -> recoverable 409
    put_video = client.put(
        f"/_local_s3_put/{v_token}",
        headers={"Content-Type": "video/mp4"},
        content=b"mp4-binary-payload",
    )
    assert put_video.status_code == 200

    # Reusing single-use presigned URL fails
    reused = client.put(
        f"/_local_s3_put/{v_token}",
        headers={"Content-Type": "video/mp4"},
        content=b"mp4-binary-payload",
    )
    assert reused.status_code == 403

    incomplete = client.post(
        f"/v1/sessions/{sid}/complete",
        headers=headers,
        json={
            "sourceVideoKey": v_key,
            "durationSec": 26.0,
            "frames": [
                {
                    "timestampMs": 2000,
                    "frameKey": f_key,
                    "width": 1280,
                    "height": 720,
                    "qualityLabel": "GOOD",
                    "checksum": "sha256-0002000a",
                }
            ],
        },
    )
    assert incomplete.status_code == 409
    assert incomplete.json()["error"]["retryable"] is True

    # Recover upload by fulfilling missing frame PUT, then complete succeeds
    put_frame = client.put(
        f"/_local_s3_put/{f_token}",
        headers={"Content-Type": "image/jpeg"},
        content=b"jpeg-binary-payload",
    )
    assert put_frame.status_code == 200

    completed = client.post(
        f"/v1/sessions/{sid}/complete",
        headers=headers,
        json={
            "sourceVideoKey": v_key,
            "durationSec": 26.0,
            "frames": [
                {
                    "timestampMs": 2000,
                    "frameKey": f_key,
                    "width": 1280,
                    "height": 720,
                    "qualityLabel": "GOOD",
                    "checksum": "sha256-0002000a",
                }
            ],
        },
    )
    assert completed.status_code == 202
    assert completed.json()["status"] == "READY_TO_PROCESS"

    # Idempotent retry of /complete with identical payload returns 202 with same jobId
    completed_retry = client.post(
        f"/v1/sessions/{sid}/complete",
        headers=headers,
        json={
            "sourceVideoKey": v_key,
            "durationSec": 26.0,
            "frames": [
                {
                    "timestampMs": 2000,
                    "frameKey": f_key,
                    "width": 1280,
                    "height": 720,
                    "qualityLabel": "GOOD",
                    "checksum": "sha256-0002000a",
                }
            ],
        },
    )
    assert completed_retry.status_code == 202
    assert completed_retry.json()["jobId"] == completed.json()["jobId"]

    # Conflicting /complete payload returns 409
    completed_diff = client.post(
        f"/v1/sessions/{sid}/complete",
        headers=headers,
        json={
            "sourceVideoKey": f"incoming/{sid}/other.mp4",
            "durationSec": 26.0,
            "frames": [],
        },
    )
    assert completed_diff.status_code == 409

    # Run background processor
    raw_hi = json.loads((FIXTURES_DIR / "sample_hi_transcribe.json").read_text(encoding="utf-8"))

    def vision_stub(*, session, spans, frames, **_kw):
        doc = RecipeDocument(
            session_id=session.session_id,
            status=ProcessingStatus.DRAFT_READY,
            language_code=session.language_code,
            draft_version=1,
            attribution_text=session.attribution_text,
            rights_type=session.rights_type,
            transcript_spans=spans,
            frames=frames,
            observations=[],
            steps=[
                RecipeStep(
                    step_id="step-1",
                    order=1,
                    instruction="Heat 2 spoons of ghee in a kadhai.",
                    source_language_quote=spans[0].text,
                    transcript_refs=[spans[0].span_id],
                    frame_refs=[frames[0].frame_key],
                    evidence_label=EvidenceLabel.CORROBORATED,
                    evidence_reason="Speech and frame match at 2.0s.",
                    quantity=Quantity(
                        spoken_text="दो चम्मच", exactness=QuantityExactness.SPOKEN_NONSTANDARD_VESSEL
                    ),
                    start_ms=1200,
                    end_ms=5800,
                    review_status=ReviewStatus.DRAFT,
                )
            ],
        )
        return json.dumps(doc.to_wire())

    PipelineProcessor(
        storage=storage, repo=repo, vision_fn=vision_stub, logger=logger
    ).handle_transcription_complete(session_id=sid, raw_transcribe_payload=raw_hi, attempt=1)

    # Read status and recipe
    status_res = client.get(f"/v1/sessions/{sid}", headers=headers)
    assert status_res.status_code == 200
    assert status_res.json()["status"] == "DRAFT_READY"

    recipe_res = client.get(f"/v1/sessions/{sid}/recipe", headers=headers)
    assert recipe_res.status_code == 200
    assert recipe_res.json()["steps"][0]["stepId"] == "step-1"

    # Approve step and verify stale version returns 409
    stale_patch = client.patch(
        f"/v1/sessions/{sid}/steps/step-1",
        headers=headers,
        json={"action": "APPROVE", "expectedVersion": 99},
    )
    assert stale_patch.status_code == 409
    assert stale_patch.json()["error"]["code"] == "VERSION_CONFLICT"

    ok_patch = client.patch(
        f"/v1/sessions/{sid}/steps/step-1",
        headers=headers,
        json={"action": "APPROVE", "expectedVersion": 1},
    )
    assert ok_patch.status_code == 200
    assert ok_patch.json()["sessionStatus"] == "APPROVED"

    # Export Markdown + HTML with attribution
    md_export = client.get(f"/v1/sessions/{sid}/recipe?exportFormat=markdown", headers=headers)
    assert md_export.status_code == 200
    assert "Home Cook Asha" in md_export.text

    html_export = client.get(f"/v1/sessions/{sid}/recipe?exportFormat=html", headers=headers)
    assert html_export.status_code == 200
    assert "Home Cook Asha" in html_export.text

    # Delete session and verify idempotency + post-delete blocks
    del_res = client.delete(f"/v1/sessions/{sid}", headers=headers)
    assert del_res.status_code == 200
    assert del_res.json()["status"] == "DELETED"
    assert del_res.json()["deletedObjectsCount"] >= 2

    del_again = client.delete(f"/v1/sessions/{sid}", headers=headers)
    assert del_again.status_code == 200
    assert del_again.json()["status"] == "DELETED"

    assert client.get(f"/v1/sessions/{sid}/recipe", headers=headers).status_code == 409
    assert client.get(f"/v1/sessions/{sid}", headers=headers).json()["status"] == "DELETED"


def test_expired_presigned_url_and_cleanup_retry_paths() -> None:
    storage = FakeObjectStorage()
    repo = FakeSessionRepository()
    app = create_app(storage=storage, repo=repo)
    client = TestClient(app)

    created = client.post(
        "/v1/sessions",
        json={"languageCode": "en-IN", "rightsType": "own", "consentConfirmed": True},
    ).json()
    sid, token = created["sessionId"], created["ownerToken"]
    headers = {"X-Session-Token": token}

    grant = storage.create_presigned_put_url(
        object_key=f"incoming/{sid}/late.mp4",
        content_type="video/mp4",
        max_bytes=1024,
        ttl_seconds=1,
    )
    try:
        storage.fulfill_presigned_put(
            grant["token"],
            data=b"abc",
            content_type="video/mp4",
            now=utc_now() + timedelta(seconds=10),
        )
        raise AssertionError("Expected expired token to fail")
    except PermissionError as exc:
        assert "expired" in str(exc).lower()

    # Simulate cleanup failure -> CLEANUP_RETRY (202), then recover -> DELETED (200)
    storage.simulate_delete_failure = True
    retry_del = client.delete(f"/v1/sessions/{sid}", headers=headers)
    assert retry_del.status_code == 202
    assert retry_del.json()["status"] == "CLEANUP_RETRY"

    storage.simulate_delete_failure = False
    ok_del = client.delete(f"/v1/sessions/{sid}", headers=headers)
    assert ok_del.status_code == 200
    assert ok_del.json()["status"] == "DELETED"
