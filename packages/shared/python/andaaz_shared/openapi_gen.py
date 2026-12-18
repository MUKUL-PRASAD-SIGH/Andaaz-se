"""OpenAPI 3.1 specification builder and serializer for the frozen Andaaz Se API contract."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .api import (
    ApiErrorResponse,
    CompleteUploadRequest,
    CompleteUploadResponse,
    CreateSessionRequest,
    CreateSessionResponse,
    DeleteSessionResponse,
    GetRecipeResponse,
    PatchStepRequest,
    PatchStepResponse,
    SessionStatusResponse,
    UploadUrlRequest,
    UploadUrlResponse,
)
from .models import (
    CamelBaseModel,
    Frame,
    Observation,
    ProcessingJobRecord,
    Quantity,
    RawServiceArtifact,
    RecipeDocument,
    RecipeStep,
    SafeError,
    Session,
    TranscriptSpan,
    TranscriptWord,
)


def _schema_ref(name: str) -> dict[str, str]:
    return {"$ref": f"#/components/schemas/{name}"}


def _collect_schemas() -> dict[str, Any]:
    """Collect normalized OpenAPI component schemas from canonical Pydantic models."""
    models: list[type[CamelBaseModel]] = [
        SafeError,
        Session,
        Frame,
        TranscriptWord,
        TranscriptSpan,
        Observation,
        Quantity,
        RecipeStep,
        RawServiceArtifact,
        RecipeDocument,
        ProcessingJobRecord,
        CreateSessionRequest,
        CreateSessionResponse,
        UploadUrlRequest,
        UploadUrlResponse,
        CompleteUploadRequest,
        CompleteUploadResponse,
        SessionStatusResponse,
        PatchStepRequest,
        PatchStepResponse,
        DeleteSessionResponse,
        ApiErrorResponse,
    ]
    components: dict[str, Any] = {}
    for model in models:
        schema = model.model_json_schema(by_alias=True, ref_template="#/components/schemas/{model}")
        defs = schema.pop("$defs", {})
        for def_name, def_schema in defs.items():
            components.setdefault(def_name, def_schema)
        components[model.__name__] = schema
    return dict(sorted(components.items()))


def build_openapi_spec() -> dict[str, Any]:
    """Construct the canonical OpenAPI 3.1 contract for all 7 Andaaz Se endpoints."""
    error_response = {
        "description": "User-safe structured API error",
        "content": {"application/json": {"schema": _schema_ref("ApiErrorResponse")}},
    }
    session_id_param = {
        "name": "id",
        "in": "path",
        "required": True,
        "schema": {"type": "string"},
        "description": "Unique session identifier",
    }
    token_security: list[dict[str, list[str]]] = [{"SessionTokenAuth": []}]

    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Andaaz Se Session & Evidence Recipe API",
            "version": "1.0.0",
            "description": (
                "Frozen P3 integration contract for Andaaz Se (T+2 gate). "
                "Supports rights-gated upload, asynchronous processing status, "
                "evidence-linked recipe retrieval, optimistic-locked step edits, and deletion."
            ),
        },
        "servers": [
            {"url": "http://127.0.0.1:8000", "description": "Local P3 mock API server"},
            {
                "url": "https://api.andaaz-se.example.invalid",
                "description": "P4 API Gateway target",
            },
        ],
        "components": {
            "securitySchemes": {
                "SessionTokenAuth": {
                    "type": "apiKey",
                    "in": "header",
                    "name": "X-Session-Token",
                    "description": (
                        "Short-lived per-session ownership token returned by POST /v1/sessions"
                    ),
                }
            },
            "schemas": _collect_schemas(),
        },
        "paths": {
            "/v1/sessions": {
                "post": {
                    "operationId": "createSession",
                    "summary": (
                        "Create a recipe session with language, rights, and consent metadata"
                    ),
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {"schema": _schema_ref("CreateSessionRequest")}
                        },
                    },
                    "responses": {
                        "201": {
                            "description": "Session created",
                            "content": {
                                "application/json": {"schema": _schema_ref("CreateSessionResponse")}
                            },
                        },
                        "400": error_response,
                        "422": error_response,
                    },
                }
            },
            "/v1/sessions/{id}/upload-url": {
                "post": {
                    "operationId": "createUploadUrl",
                    "summary": (
                        "Generate a short-lived, object-scoped upload URL for one video or frame"
                    ),
                    "security": token_security,
                    "parameters": [session_id_param],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {"schema": _schema_ref("UploadUrlRequest")}
                        },
                    },
                    "responses": {
                        "200": {
                            "description": "Scoped presigned upload URL issued",
                            "content": {
                                "application/json": {"schema": _schema_ref("UploadUrlResponse")}
                            },
                        },
                        "400": error_response,
                        "403": error_response,
                        "404": error_response,
                        "409": error_response,
                    },
                }
            },
            "/v1/sessions/{id}/complete": {
                "post": {
                    "operationId": "completeUpload",
                    "summary": "Validate video key and frame manifest and start async processing",
                    "security": token_security,
                    "parameters": [session_id_param],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {"schema": _schema_ref("CompleteUploadRequest")}
                        },
                    },
                    "responses": {
                        "202": {
                            "description": "Upload validated; asynchronous processing accepted",
                            "content": {
                                "application/json": {
                                    "schema": _schema_ref("CompleteUploadResponse")
                                }
                            },
                        },
                        "400": error_response,
                        "403": error_response,
                        "404": error_response,
                        "409": error_response,
                    },
                }
            },
            "/v1/sessions/{id}": {
                "get": {
                    "operationId": "getSessionStatus",
                    "summary": "Read session stage, progress, and safe error metadata",
                    "security": token_security,
                    "parameters": [session_id_param],
                    "responses": {
                        "200": {
                            "description": "Session status",
                            "content": {
                                "application/json": {"schema": _schema_ref("SessionStatusResponse")}
                            },
                        },
                        "403": error_response,
                        "404": error_response,
                    },
                },
                "delete": {
                    "operationId": "deleteSession",
                    "summary": "Delete source media, derived artifacts, and session metadata",
                    "security": token_security,
                    "parameters": [session_id_param],
                    "responses": {
                        "200": {
                            "description": "Session and artifacts deleted or cleanup scheduled",
                            "content": {
                                "application/json": {"schema": _schema_ref("DeleteSessionResponse")}
                            },
                        },
                        "403": error_response,
                        "404": error_response,
                        "409": error_response,
                    },
                },
            },
            "/v1/sessions/{id}/recipe": {
                "get": {
                    "operationId": "getRecipe",
                    "summary": (
                        "Read validated recipe steps, observations, transcript spans, and frames"
                    ),
                    "security": token_security,
                    "parameters": [session_id_param],
                    "responses": {
                        "200": {
                            "description": "Validated evidence-linked recipe document",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "$ref": "#/components/schemas/" + GetRecipeResponse.__name__
                                    }
                                }
                            },
                        },
                        "403": error_response,
                        "404": error_response,
                        "409": error_response,
                    },
                }
            },
            "/v1/sessions/{id}/steps/{stepId}": {
                "patch": {
                    "operationId": "patchStep",
                    "summary": (
                        "Edit, approve, flag, merge, split, or add a recipe step "
                        "with optimistic locking"
                    ),
                    "security": token_security,
                    "parameters": [
                        session_id_param,
                        {
                            "name": "stepId",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string"},
                            "description": "Target stepId or 'new' for ADD_EDITOR_STEP",
                        },
                    ],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {"schema": _schema_ref("PatchStepRequest")}
                        },
                    },
                    "responses": {
                        "200": {
                            "description": "Step mutation persisted with bumped version",
                            "content": {
                                "application/json": {"schema": _schema_ref("PatchStepResponse")}
                            },
                        },
                        "400": error_response,
                        "403": error_response,
                        "404": error_response,
                        "409": error_response,
                        "422": error_response,
                    },
                }
            },
        },
    }


def write_openapi_yaml(target_path: Path) -> Path:
    """Write the frozen OpenAPI 3.1 YAML specification to disk."""
    spec = build_openapi_spec()
    target_path.parent.mkdir(parents=True, exist_ok=True)
    rendered = yaml.safe_dump(spec, sort_keys=False, allow_unicode=True)
    target_path.write_text(rendered, encoding="utf-8")
    return target_path


if __name__ == "__main__":
    output = Path(__file__).resolve().parents[2] / "openapi.yaml"
    write_openapi_yaml(output)
    print(f"Wrote OpenAPI spec to {output}")
