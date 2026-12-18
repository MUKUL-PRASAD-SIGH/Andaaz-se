"""Contract parity tests ensuring Python models, TypeScript definitions, and OpenAPI stay locked."""

from __future__ import annotations

import json
import re
from pathlib import Path

import jsonschema
import yaml
from fastapi.testclient import TestClient

from andaaz_processor import PipelineProcessor, validate_recipe_document
from andaaz_shared import (
    ALLOWED_TRANSITIONS,
    STAGE_PROGRESS_MAP,
    CompleteUploadRequest,
    CompleteUploadResponse,
    CreateSessionRequest,
    CreateSessionResponse,
    DeleteSessionResponse,
    ErrorCode,
    EvidenceLabel,
    ExportFormat,
    Frame,
    FrameOrientation,
    FrameQualityLabel,
    FrameSeekStatus,
    GestureClass,
    Observation,
    PatchStepRequest,
    PatchStepResponse,
    ProcessingStatus,
    Quantity,
    QuantityExactness,
    RecipeDocument,
    RecipeStep,
    ReviewStatus,
    RightsType,
    S3Prefix,
    SafeError,
    Session,
    SessionStatusResponse,
    StepOrigin,
    StepPatchAction,
    SupportedLanguage,
    TranscriptSpan,
    TranscriptWord,
    UploadAssetType,
    UploadUrlRequest,
    UploadUrlResponse,
)
from andaaz_shared.openapi_gen import build_openapi_spec
from local_mock import FakeAuditLogger, FakeObjectStorage, FakeSessionRepository, create_app

REPO_ROOT = Path(__file__).resolve().parents[1]
TS_DIR = REPO_ROOT / "packages" / "shared" / "ts"
FIXTURES_DIR = REPO_ROOT / "fixtures" / "synthetic-demo"
OPENAPI_PATH = REPO_ROOT / "packages" / "shared" / "openapi.yaml"


def _parse_ts_enums(ts_text: str) -> dict[str, dict[str, str]]:
    enums: dict[str, dict[str, str]] = {}
    enum_pattern = re.compile(r"export enum (\w+)\s*\{(.*?)\}", re.DOTALL)
    member_pattern = re.compile(r'(\w+)\s*=\s*"([^"]+)"')
    for match in enum_pattern.finditer(ts_text):
        name, body = match.group(1), match.group(2)
        enums[name] = dict(member_pattern.findall(body))
    return enums


def test_python_and_typescript_enums_match_exactly() -> None:
    ts_enums = _parse_ts_enums((TS_DIR / "enums.ts").read_text(encoding="utf-8"))
    py_enums = {
        "SupportedLanguage": SupportedLanguage,
        "RightsType": RightsType,
        "ProcessingStatus": ProcessingStatus,
        "EvidenceLabel": EvidenceLabel,
        "GestureClass": GestureClass,
        "QuantityExactness": QuantityExactness,
        "ReviewStatus": ReviewStatus,
        "StepOrigin": StepOrigin,
        "FrameQualityLabel": FrameQualityLabel,
        "FrameSeekStatus": FrameSeekStatus,
        "FrameOrientation": FrameOrientation,
        "UploadAssetType": UploadAssetType,
        "S3Prefix": S3Prefix,
        "StepPatchAction": StepPatchAction,
        "ExportFormat": ExportFormat,
        "ErrorCode": ErrorCode,
    }
    assert set(ts_enums.keys()) == set(py_enums.keys())
    for name, py_enum in py_enums.items():
        py_members = {member.name: member.value for member in py_enum}
        assert ts_enums[name] == py_members, f"Enum mismatch in {name}"


def test_typescript_state_machine_matches_python() -> None:
    ts_sm = (TS_DIR / "stateMachine.ts").read_text(encoding="utf-8")
    for status in ProcessingStatus:
        assert f"[ProcessingStatus.{status.name}]" in ts_sm
        assert f"[ProcessingStatus.{status.name}]: {STAGE_PROGRESS_MAP[status]}" in ts_sm
        for target in ALLOWED_TRANSITIONS[status]:
            assert f"ProcessingStatus.{target.name}" in ts_sm


def test_openapi_yaml_matches_generated_spec_and_frozen_routes() -> None:
    on_disk = yaml.safe_load(OPENAPI_PATH.read_text(encoding="utf-8"))
    generated = build_openapi_spec()
    assert on_disk == generated

    expected_paths = {
        "/v1/sessions",
        "/v1/sessions/{id}/upload-url",
        "/v1/sessions/{id}/complete",
        "/v1/sessions/{id}",
        "/v1/sessions/{id}/recipe",
        "/v1/sessions/{id}/steps/{stepId}",
    }
    assert set(on_disk["paths"].keys()) == expected_paths
    assert set(on_disk["paths"]["/v1/sessions/{id}"].keys()) == {"get", "delete"}
    assert "SessionTokenAuth" in on_disk["components"]["securitySchemes"]


def test_frozen_api_examples_and_gold_annotations_validate() -> None:
    examples = json.loads((FIXTURES_DIR / "api_examples.json").read_text(encoding="utf-8"))
    CreateSessionRequest.model_validate(examples["createSessionRequest"])
    CreateSessionResponse.model_validate(examples["createSessionResponse"])
    UploadUrlRequest.model_validate(examples["uploadUrlRequestVideo"])
    UploadUrlResponse.model_validate(examples["uploadUrlResponseVideo"])
    CompleteUploadRequest.model_validate(examples["completeUploadRequest"])
    CompleteUploadResponse.model_validate(examples["completeUploadResponse"])
    PatchStepRequest.model_validate(examples["patchStepRequestApprove"])
    PatchStepRequest.model_validate(examples["patchStepRequestEdit"])
    DeleteSessionResponse.model_validate(examples["deleteSessionResponse"])

    gold_raw = json.loads((FIXTURES_DIR / "gold_annotations.json").read_text(encoding="utf-8"))
    gold_doc = RecipeDocument.model_validate(gold_raw)
    result = validate_recipe_document(gold_doc, duration_sec=26.0, enforce_strict_refs=True)
    assert result.valid, f"Gold fixture validation failed: {result.error_messages}"


def test_live_http_responses_validate_against_openapi_schemas() -> None:
    spec = yaml.safe_load(OPENAPI_PATH.read_text(encoding="utf-8"))
    schemas = spec["components"]["schemas"]

    def validate_schema(payload: dict[str, object], schema_name: str) -> None:
        doc = {"$ref": f"#/components/schemas/{schema_name}", "components": {"schemas": schemas}}
        jsonschema.validate(instance=payload, schema=doc)

    client = TestClient(create_app())
    err_res = client.post(
        "/v1/sessions",
        json={"languageCode": "fr-FR", "rightsType": "own", "consentConfirmed": True},
    )
    assert err_res.status_code == 400
    validate_schema(err_res.json(), "ApiErrorResponse")

    ok_res = client.post(
        "/v1/sessions",
        json={"languageCode": "hi-IN", "rightsType": "own", "consentConfirmed": True},
    )
    assert ok_res.status_code == 201
    created = ok_res.json()
    validate_schema(created, "CreateSessionResponse")

    sid, token = created["sessionId"], created["ownerToken"]
    headers = {"X-Session-Token": token}
    url_res = client.post(
        f"/v1/sessions/{sid}/upload-url",
        headers=headers,
        json={
            "assetType": "VIDEO",
            "fileName": "my demo clip?.mp4",
            "contentType": "video/mp4",
            "contentLengthBytes": 2048,
        },
    )
    assert url_res.status_code == 200
    validate_schema(url_res.json(), "UploadUrlResponse")
    assert " " not in url_res.json()["objectKey"]
    assert "?" not in url_res.json()["objectKey"]

    status_res = client.get(f"/v1/sessions/{sid}", headers=headers)
    assert status_res.status_code == 200
    validate_schema(status_res.json(), "SessionStatusResponse")

    # Validate CompleteUploadResponse, RecipeDocument, PatchStepResponse, DeleteSessionResponse
    storage = FakeObjectStorage()
    repo = FakeSessionRepository()
    logger = FakeAuditLogger()
    app = create_app(storage=storage, repo=repo, logger=logger)
    full_client = TestClient(app)

    s_created = full_client.post(
        "/v1/sessions",
        json={"languageCode": "en-IN", "rightsType": "own", "consentConfirmed": True},
    ).json()
    s_id, s_tok = s_created["sessionId"], s_created["ownerToken"]
    s_hdr = {"X-Session-Token": s_tok}
    v_url = full_client.post(
        f"/v1/sessions/{s_id}/upload-url",
        headers=s_hdr,
        json={
            "assetType": "VIDEO",
            "fileName": "c.mp4",
            "contentType": "video/mp4",
            "contentLengthBytes": 1024,
        },
    ).json()
    f_url = full_client.post(
        f"/v1/sessions/{s_id}/upload-url",
        headers=s_hdr,
        json={
            "assetType": "FRAME",
            "fileName": "f.jpg",
            "contentType": "image/jpeg",
            "contentLengthBytes": 512,
            "timestampMs": 1000,
        },
    ).json()
    storage.put_bytes(v_url["objectKey"], b"mp4", content_type="video/mp4")
    storage.put_bytes(f_url["objectKey"], b"jpg", content_type="image/jpeg")

    comp_res = full_client.post(
        f"/v1/sessions/{s_id}/complete",
        headers=s_hdr,
        json={
            "sourceVideoKey": v_url["objectKey"],
            "durationSec": 15.0,
            "frames": [
                {
                    "timestampMs": 1000,
                    "frameKey": f_url["objectKey"],
                    "width": 640,
                    "height": 360,
                    "qualityLabel": "GOOD",
                    "checksum": "sha256-abcdef12",
                }
            ],
        },
    )
    assert comp_res.status_code == 202
    validate_schema(comp_res.json(), "CompleteUploadResponse")

    raw_en = json.loads((FIXTURES_DIR / "sample_en_transcribe.json").read_text(encoding="utf-8"))
    PipelineProcessor(
        storage=storage,
        repo=repo,
        vision_fn=lambda *, session, spans, frames, **_kw: RecipeDocument(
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
                    instruction="Heat two spoons ghee.",
                    transcript_refs=[spans[0].span_id],
                    frame_refs=[frames[0].frame_key],
                    evidence_label=EvidenceLabel.CORROBORATED,
                    evidence_reason="Matched",
                )
            ],
        ),
        logger=logger,
    ).handle_transcription_complete(session_id=s_id, raw_transcribe_payload=raw_en)

    rec_res = full_client.get(f"/v1/sessions/{s_id}/recipe", headers=s_hdr)
    assert rec_res.status_code == 200
    assert rec_res.json()["status"] == "DRAFT_READY"
    validate_schema(rec_res.json(), "RecipeDocument")

    patch_res = full_client.patch(
        f"/v1/sessions/{s_id}/steps/step-1",
        headers=s_hdr,
        json={"action": "APPROVE", "expectedVersion": 1},
    )
    assert patch_res.status_code == 200
    validate_schema(patch_res.json(), "PatchStepResponse")

    del_res = full_client.delete(f"/v1/sessions/{s_id}", headers=s_hdr)
    assert del_res.status_code == 200
    validate_schema(del_res.json(), "DeleteSessionResponse")

    # Verify FastAPI route set covers every frozen OpenAPI path
    fastapi_paths = {
        p.replace("{session_id}", "{id}").replace("{step_id}", "{stepId}")
        for p in app.openapi()["paths"]
        if p.startswith("/v1/")
    }
    assert fastapi_paths == set(spec["paths"].keys())


def _parse_ts_interfaces(ts_text: str) -> dict[str, set[str]]:
    interfaces: dict[str, set[str]] = {}
    iface_pattern = re.compile(r"export interface (\w+)\s*\{(.*?)\}", re.DOTALL)
    field_pattern = re.compile(r"^\s*(\w+)\??\s*:", re.MULTILINE)
    for match in iface_pattern.finditer(ts_text):
        interfaces[match.group(1)] = set(field_pattern.findall(match.group(2)))
    return interfaces


def test_python_and_typescript_interface_fields_match() -> None:
    ts_interfaces = {
        **_parse_ts_interfaces((TS_DIR / "models.ts").read_text(encoding="utf-8")),
        **_parse_ts_interfaces((TS_DIR / "api.ts").read_text(encoding="utf-8")),
    }
    py_models = {
        "SafeError": SafeError,
        "Session": Session,
        "Frame": Frame,
        "TranscriptWord": TranscriptWord,
        "TranscriptSpan": TranscriptSpan,
        "Observation": Observation,
        "Quantity": Quantity,
        "RecipeStep": RecipeStep,
        "RecipeDocument": RecipeDocument,
        "CreateSessionRequest": CreateSessionRequest,
        "CreateSessionResponse": CreateSessionResponse,
        "UploadUrlRequest": UploadUrlRequest,
        "UploadUrlResponse": UploadUrlResponse,
        "CompleteUploadRequest": CompleteUploadRequest,
        "CompleteUploadResponse": CompleteUploadResponse,
        "SessionStatusResponse": SessionStatusResponse,
        "PatchStepRequest": PatchStepRequest,
        "PatchStepResponse": PatchStepResponse,
        "DeleteSessionResponse": DeleteSessionResponse,
    }
    for name, model in py_models.items():
        py_wire_fields = {f.alias or k for k, f in model.model_fields.items()}
        assert ts_interfaces[name] == py_wire_fields, f"Interface field mismatch in {name}"
