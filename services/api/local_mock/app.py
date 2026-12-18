"""Local FastAPI mock server implementing the 7 frozen Andaaz Se API endpoints.

Intended for P1 frontend integration, P2 AI adapter testing, and P3 end-to-end QA.
All responses follow the exact camelCase OpenAPI 3.1 contract in packages/shared/openapi.yaml.
"""

from __future__ import annotations

import re
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from andaaz_processor import (
    DomainError,
    SessionDeletedError,
    apply_step_patch,
    render_private_export,
    sanitize_log_context,
    validate_frame_manifest,
    validate_s3_key,
    validate_session_creation,
)
from andaaz_shared import (
    STAGE_PROGRESS_MAP,
    TERMINAL_OR_DELETING_STATUSES,
    ApiErrorResponse,
    CompleteUploadRequest,
    CompleteUploadResponse,
    CreateSessionRequest,
    CreateSessionResponse,
    DeleteSessionResponse,
    ErrorCode,
    ExportFormat,
    PatchStepRequest,
    PatchStepResponse,
    ProcessingStatus,
    RecipeDocument,
    S3Prefix,
    SafeError,
    Session,
    SessionStatusResponse,
    UploadAssetType,
    UploadUrlRequest,
    UploadUrlResponse,
    assert_transition,
    build_idempotent_job_id,
    utc_now,
)

from .fake_adapters import (
    FakeAuditLogger,
    FakeObjectStorage,
    FakeSessionRepository,
    make_retention_timestamp,
)

LOCAL_DEV_CORS_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
)


def _error_json(
    code: ErrorCode, message: str, *, status_code: int, retryable: bool = False
) -> JSONResponse:
    payload = ApiErrorResponse(
        error=SafeError(code=code, message=message, retryable=retryable)
    ).to_wire()
    return JSONResponse(status_code=status_code, content=payload)


def _extract_token(x_session_token: str | None, authorization: str | None) -> str | None:
    if x_session_token:
        return x_session_token.strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def create_app(
    *,
    storage: FakeObjectStorage | None = None,
    repo: FakeSessionRepository | None = None,
    logger: FakeAuditLogger | None = None,
) -> FastAPI:
    """Create a configured local mock FastAPI application."""
    app = FastAPI(title="Andaaz Se Local Mock API", version="1.0.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(LOCAL_DEV_CORS_ORIGINS),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Session-Token", "Authorization"],
    )
    app.state.storage = storage or FakeObjectStorage()
    app.state.repo = repo or FakeSessionRepository()
    app.state.logger = logger or FakeAuditLogger()

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        msg = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
        return _error_json(ErrorCode.VALIDATION_ERROR, msg, status_code=422)

    @app.exception_handler(DomainError)
    async def domain_exception_handler(_: Request, exc: DomainError) -> JSONResponse:
        return _error_json(
            exc.code, exc.message, status_code=exc.status_code, retryable=exc.retryable
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
        detail = exc.detail
        if isinstance(detail, dict) and "code" in detail and "message" in detail:
            return _error_json(
                ErrorCode(detail["code"]),
                str(detail["message"]),
                status_code=exc.status_code,
                retryable=bool(detail.get("retryable", False)),
            )
        return _error_json(ErrorCode.VALIDATION_ERROR, str(detail), status_code=exc.status_code)

    def _require_owned_session(session_id: str, token: str | None) -> Session:
        store: FakeSessionRepository = app.state.repo
        try:
            session = store.get_session(session_id)
        except KeyError as exc:
            raise HTTPException(
                status_code=404,
                detail={
                    "code": ErrorCode.NOT_FOUND.value,
                    "message": f"Session '{session_id}' not found.",
                },
            ) from exc
        if not store.verify_owner_token(session_id, token):
            raise HTTPException(
                status_code=403,
                detail={
                    "code": ErrorCode.PERMISSION_DENIED.value,
                    "message": "Invalid or missing session ownership token.",
                },
            )
        return session

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "mode": "local_mock"}

    @app.post("/v1/sessions", status_code=status.HTTP_201_CREATED)
    def create_session(req: CreateSessionRequest) -> JSONResponse:
        resolved_lang, issues = validate_session_creation(req)
        errors = [i for i in issues if i.severity == "ERROR"]
        if errors or resolved_lang is None:
            first = errors[0]
            return _error_json(first.code, first.message, status_code=400, retryable=False)

        now = utc_now()
        session_id = f"sess-{uuid4().hex[:12]}"
        owner_id = f"usr-{uuid4().hex[:8]}"
        owner_token = f"tok-{uuid4().hex}"
        session = Session(
            session_id=session_id,
            owner_id=owner_id,
            status=ProcessingStatus.CREATED,
            language_code=resolved_lang,
            rights_type=req.rights_type,
            source_url=req.source_url,
            attribution_text=req.attribution_text,
            consent_confirmed=req.consent_confirmed,
            created_at=now,
            updated_at=now,
            retention_until=make_retention_timestamp(req.retention_days),
        )
        app.state.repo.create_session(session, owner_token)
        app.state.logger.log(
            sanitize_log_context(
                {
                    "sessionId": session_id,
                    "stage": ProcessingStatus.CREATED.value,
                    "event": "session_created",
                }
            )
        )
        body = CreateSessionResponse(
            session_id=session_id,
            owner_token=owner_token,
            status=session.status,
            language_code=resolved_lang,
            retention_until=session.retention_until,
            created_at=session.created_at,
        ).to_wire()
        return JSONResponse(status_code=201, content=body)

    @app.post("/v1/sessions/{session_id}/upload-url")
    def create_upload_url(
        session_id: str,
        req: UploadUrlRequest,
        request: Request,
        x_session_token: str | None = Header(default=None, alias="X-Session-Token"),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> JSONResponse:
        token = _extract_token(x_session_token, authorization)
        session = _require_owned_session(session_id, token)
        if session.status in TERMINAL_OR_DELETING_STATUSES:
            raise SessionDeletedError(session_id, session.status)
        if session.status not in (ProcessingStatus.CREATED, ProcessingStatus.UPLOADING):
            raise DomainError(
                ErrorCode.INVALID_STATE_TRANSITION,
                f"Cannot issue upload URL in status '{session.status.value}'.",
                status_code=409,
            )

        raw_name = req.file_name.replace("\\", "/").split("/")[-1]
        if not raw_name or ".." in req.file_name:
            raise DomainError(ErrorCode.VALIDATION_ERROR, "Unsafe fileName.", status_code=400)
        safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", raw_name).strip("._") or "asset"

        if req.asset_type == UploadAssetType.VIDEO:
            object_key = f"{S3Prefix.INCOMING.value}{session_id}/{safe_name}"
            validate_s3_key(object_key, S3Prefix.INCOMING, session_id)
        else:
            ts = req.timestamp_ms or 0
            object_key = f"{S3Prefix.FRAMES.value}{session_id}/frame-{ts:06d}-{safe_name}"
            validate_s3_key(object_key, S3Prefix.FRAMES, session_id)

        grant = app.state.storage.create_presigned_put_url(
            object_key=object_key,
            content_type=req.content_type,
            max_bytes=req.content_length_bytes,
            ttl_seconds=300,
        )
        if session.status == ProcessingStatus.CREATED:
            app.state.repo.update_session_status(session_id, ProcessingStatus.UPLOADING)

        base_origin = str(request.base_url).rstrip("/")
        upload_url = grant["uploadUrl"]
        if "token" in grant and base_origin.startswith(("http://", "https://")):
            upload_url = f"{base_origin}/_local_s3_put/{grant['token']}"

        resp = UploadUrlResponse(
            object_key=grant["objectKey"],
            upload_url=upload_url,
            expires_at=grant["expiresAt"],
            required_headers=grant["requiredHeaders"],
        ).to_wire()
        return JSONResponse(status_code=200, content=resp)

    @app.put("/_local_s3_put/{token}")
    async def local_s3_put(token: str, request: Request) -> JSONResponse:
        """Local test-only endpoint simulating S3 presigned PUT upload."""
        content_type = request.headers.get("content-type", "")
        raw_bytes = await request.body()
        try:
            key = app.state.storage.fulfill_presigned_put(
                token, data=raw_bytes, content_type=content_type
            )
        except PermissionError as exc:
            return _error_json(ErrorCode.PERMISSION_DENIED, str(exc), status_code=403)
        except ValueError as exc:
            return _error_json(ErrorCode.INVALID_MEDIA, str(exc), status_code=400)
        return JSONResponse(status_code=200, content={"uploadedKey": key})

    @app.post("/v1/sessions/{session_id}/complete", status_code=status.HTTP_202_ACCEPTED)
    def complete_upload(
        session_id: str,
        req: CompleteUploadRequest,
        x_session_token: str | None = Header(default=None, alias="X-Session-Token"),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> JSONResponse:
        token = _extract_token(x_session_token, authorization)
        session = _require_owned_session(session_id, token)

        if session.status in TERMINAL_OR_DELETING_STATUSES:
            raise SessionDeletedError(session_id, session.status)

        try:
            validate_s3_key(req.source_video_key, S3Prefix.INCOMING, session_id)
        except ValueError as exc:
            raise DomainError(ErrorCode.VALIDATION_ERROR, str(exc), status_code=400) from exc

        if not app.state.storage.exists(req.source_video_key):
            raise DomainError(
                ErrorCode.INVALID_MEDIA,
                "Source MP4 upload is incomplete or missing; "
                "upload the video before calling /complete.",
                status_code=409,
                retryable=True,
            )

        usable_frames, frame_issues = validate_frame_manifest(
            session_id, req.frames, req.duration_sec
        )
        errors = [i for i in frame_issues if i.severity == "ERROR"]
        if errors:
            raise DomainError(errors[0].code, errors[0].message, status_code=400)

        for frame in req.frames:
            if not app.state.storage.exists(frame.frame_key):
                raise DomainError(
                    ErrorCode.INVALID_MEDIA,
                    f"Frame object '{frame.frame_key}' missing from storage; retry frame upload.",
                    status_code=409,
                    retryable=True,
                )

        if session.status == ProcessingStatus.READY_TO_PROCESS:
            if (
                session.source_video_key == req.source_video_key
                and session.frame_count == len(req.frames)
                and session.active_job_id is not None
            ):
                body = CompleteUploadResponse(
                    session_id=session_id,
                    status=session.status,
                    job_id=session.active_job_id,
                    accepted_frame_count=session.frame_count,
                ).to_wire()
                return JSONResponse(status_code=202, content=body)
            raise DomainError(
                ErrorCode.INVALID_STATE_TRANSITION,
                f"Cannot complete upload from status '{session.status.value}'.",
                status_code=409,
            )

        if session.status not in (ProcessingStatus.CREATED, ProcessingStatus.UPLOADING):
            raise DomainError(
                ErrorCode.INVALID_STATE_TRANSITION,
                f"Cannot complete upload from status '{session.status.value}'.",
                status_code=409,
            )

        job_id = build_idempotent_job_id(session_id, ProcessingStatus.TRANSCRIBING, attempt=1)
        updated = app.state.repo.set_upload_manifest(
            session_id,
            source_video_key=req.source_video_key,
            duration_sec=req.duration_sec,
            has_audio=req.has_audio,
            frames=req.frames,
            active_job_id=job_id,
        )
        app.state.logger.log(
            sanitize_log_context(
                {
                    "sessionId": session_id,
                    "stage": updated.status.value,
                    "jobId": job_id,
                    "frameCount": len(usable_frames),
                    "event": "upload_completed",
                }
            )
        )
        body = CompleteUploadResponse(
            session_id=session_id,
            status=updated.status,
            job_id=job_id,
            accepted_frame_count=len(req.frames),
        ).to_wire()
        return JSONResponse(status_code=202, content=body)

    @app.get("/v1/sessions/{session_id}")
    def get_session_status(
        session_id: str,
        x_session_token: str | None = Header(default=None, alias="X-Session-Token"),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> JSONResponse:
        token = _extract_token(x_session_token, authorization)
        session = _require_owned_session(session_id, token)
        body = SessionStatusResponse(
            session_id=session.session_id,
            status=session.status,
            stage_progress_pct=STAGE_PROGRESS_MAP.get(session.status, 0),
            language_code=session.language_code,
            rights_type=session.rights_type,
            attribution_text=session.attribution_text,
            consent_confirmed=session.consent_confirmed,
            duration_sec=session.duration_sec,
            frame_count=session.frame_count,
            draft_version=session.draft_version,
            active_job_id=session.active_job_id,
            error=session.error,
            created_at=session.created_at,
            updated_at=session.updated_at,
            retention_until=session.retention_until,
        ).to_wire()
        return JSONResponse(status_code=200, content=body)

    @app.get("/v1/sessions/{session_id}/recipe")
    def get_recipe(
        session_id: str,
        export_format: ExportFormat | None = Query(default=None, alias="exportFormat"),
        x_session_token: str | None = Header(default=None, alias="X-Session-Token"),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> Response:
        token = _extract_token(x_session_token, authorization)
        _require_owned_session(session_id, token)
        session, spans, frames, observations, steps = app.state.repo.get_recipe_bundle(session_id)
        if session.status in TERMINAL_OR_DELETING_STATUSES:
            raise SessionDeletedError(session_id, session.status)

        doc = RecipeDocument(
            session_id=session.session_id,
            status=session.status,
            language_code=session.language_code,
            draft_version=session.draft_version,
            attribution_text=session.attribution_text,
            rights_type=session.rights_type,
            transcript_spans=spans,
            frames=frames,
            observations=observations,
            steps=steps,
        )
        if export_format is not None:
            rendered = render_private_export(doc, export_format)
            if session.status == ProcessingStatus.APPROVED:
                assert_transition(session.status, ProcessingStatus.EXPORTED)
                app.state.repo.update_session_status(session_id, ProcessingStatus.EXPORTED)
                exported_doc = doc.model_copy(update={"status": ProcessingStatus.EXPORTED})
                rendered = render_private_export(exported_doc, export_format)
            media_type = "text/html" if export_format == ExportFormat.HTML else "text/markdown"
            return Response(content=rendered, media_type=media_type, status_code=200)

        return JSONResponse(status_code=200, content=doc.to_wire())

    @app.patch("/v1/sessions/{session_id}/steps/{step_id}")
    def patch_step(
        session_id: str,
        step_id: str,
        req: PatchStepRequest,
        x_session_token: str | None = Header(default=None, alias="X-Session-Token"),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> JSONResponse:
        token = _extract_token(x_session_token, authorization)
        _require_owned_session(session_id, token)
        session, _, _, _, steps = app.state.repo.get_recipe_bundle(session_id)
        expected_draft = session.draft_version

        updated_session, updated_steps = apply_step_patch(session, steps, step_id, req)
        app.state.repo.save_steps_conditional(
            session_id=session_id,
            expected_draft_version=expected_draft,
            updated_session=updated_session,
            updated_steps=updated_steps,
        )

        app.state.logger.log(
            sanitize_log_context(
                {
                    "sessionId": session_id,
                    "stage": updated_session.status.value,
                    "stepCount": len(updated_steps),
                    "event": f"step_patched:{req.action.value}",
                }
            )
        )
        body = PatchStepResponse(
            session_id=session_id,
            draft_version=updated_session.draft_version,
            session_status=updated_session.status,
            updated_steps=updated_steps,
        ).to_wire()
        return JSONResponse(status_code=200, content=body)

    @app.delete("/v1/sessions/{session_id}")
    def delete_session(
        session_id: str,
        x_session_token: str | None = Header(default=None, alias="X-Session-Token"),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> JSONResponse:
        token = _extract_token(x_session_token, authorization)
        session = _require_owned_session(session_id, token)

        if session.status == ProcessingStatus.DELETED:
            body = DeleteSessionResponse(
                session_id=session_id,
                status=ProcessingStatus.DELETED,
                deleted_objects_count=0,
                message="Session already deleted.",
            ).to_wire()
            return JSONResponse(status_code=200, content=body)

        if session.status != ProcessingStatus.DELETING:
            assert_transition(session.status, ProcessingStatus.DELETING)
            app.state.repo.update_session_status(session_id, ProcessingStatus.DELETING)

        try:
            deleted_count = app.state.storage.delete_session_objects(session_id)
        except OSError:
            app.state.repo.update_session_status(
                session_id,
                ProcessingStatus.CLEANUP_RETRY,
                error=SafeError(
                    code=ErrorCode.CLEANUP_FAILED,
                    message="Object cleanup failed; scheduled for retry.",
                    retryable=True,
                    stage=ProcessingStatus.DELETING,
                ),
            )
            body = DeleteSessionResponse(
                session_id=session_id,
                status=ProcessingStatus.CLEANUP_RETRY,
                deleted_objects_count=0,
                message="Cleanup queued for retry; session remains locked.",
            ).to_wire()
            return JSONResponse(status_code=202, content=body)

        app.state.repo.mark_deleted(session_id)
        app.state.repo.purge_session_records(session_id)
        app.state.logger.log(
            sanitize_log_context(
                {
                    "sessionId": session_id,
                    "stage": ProcessingStatus.DELETED.value,
                    "event": "session_deleted",
                }
            )
        )
        body = DeleteSessionResponse(
            session_id=session_id,
            status=ProcessingStatus.DELETED,
            deleted_objects_count=deleted_count,
            message="Source video, derived frames, transcripts, and metadata deleted.",
        ).to_wire()
        return JSONResponse(status_code=200, content=body)

    return app


app = create_app()
