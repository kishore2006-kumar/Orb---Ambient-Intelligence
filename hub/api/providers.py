"""Settings for outside services (language model, speech). Keys are stored encrypted."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from hub.api.deps import get_db, require_hub_token
from hub.assistant import llm
from hub.providers import crypto, store

router = APIRouter()

_MESSAGES = {
    "provider_not_supported": "That provider is not supported for this purpose.",
    "invalid_endpoint": "The address must start with http:// or https://.",
    "invalid_voice": "The voice id must be 10 to 40 letters or digits.",
    "api_key_required": "This provider needs an API key.",
    "secret_key_missing": (
        "Set HUB_SECRET_KEY in .env first (see the README), then restart the hub."
    ),
    "secret_key_invalid": "HUB_SECRET_KEY is wrong or was changed; saved keys cannot be read.",
}


def _fail(status: int, code: str, message: str | None = None) -> HTTPException:
    return HTTPException(
        status_code=status, detail={"code": code, "message": message or _MESSAGES.get(code, code)}
    )


class ProviderIn(BaseModel):
    provider: str = Field(min_length=1, max_length=32)
    model: str | None = Field(default=None, max_length=80)
    voice: str | None = Field(default=None, max_length=80)
    endpoint: str | None = Field(default=None, max_length=255)
    api_key: str | None = Field(default=None, max_length=300)


def _check_purpose(purpose: str) -> None:
    if purpose not in store.PURPOSES:
        raise _fail(404, "unknown_purpose", "Purpose must be 'llm' or 'tts'.")


@router.get("/providers", dependencies=[Depends(require_hub_token)])
def list_providers(db: Annotated[Session, Depends(get_db)]) -> list[dict[str, Any]]:
    return store.list_public(db)


@router.put("/providers/{purpose}", dependencies=[Depends(require_hub_token)])
def save_provider(
    request: Request,
    purpose: str,
    body: ProviderIn,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    _check_purpose(purpose)
    try:
        row = store.upsert(
            db,
            request.app.state.settings,
            purpose,
            body.provider,
            body.model,
            body.voice,
            body.endpoint,
            body.api_key,
        )
    except crypto.SecretKeyError as exc:
        raise _fail(503, str(exc)) from exc
    except ValueError as exc:
        raise _fail(422, str(exc)) from exc
    return store.public_view(row)


@router.delete("/providers/{purpose}", status_code=204, dependencies=[Depends(require_hub_token)])
def delete_provider(purpose: str, db: Annotated[Session, Depends(get_db)]) -> Response:
    _check_purpose(purpose)
    store.delete(db, purpose)
    return Response(status_code=204)


@router.post("/providers/llm/test", dependencies=[Depends(require_hub_token)])
def test_llm(request: Request, db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    """Send a tiny request to the saved language model to check the key and model."""
    try:
        config = store.load_llm_config(db, request.app.state.settings)
    except crypto.SecretKeyError as exc:
        raise _fail(503, str(exc)) from exc
    if config is None:
        raise _fail(404, "llm_not_configured", "No language model is saved yet.")
    try:
        data = llm.complete_json(config, 'Reply with the JSON object {"ok": true}.', "ping")
    except llm.LlmError as exc:
        raise _fail(502, "llm_failed", str(exc)) from exc
    return {"ok": True, "answer": data}
