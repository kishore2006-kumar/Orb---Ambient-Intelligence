"""Speech output through an optional paid or free-tier voice service."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from hub.api.deps import get_db, require_hub_token
from hub.providers import crypto, store
from hub.providers.tts import TtsError, synthesize

router = APIRouter()


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


@router.post("/voice/speak", dependencies=[Depends(require_hub_token)])
def speak(request: Request, body: SpeakIn, db: Annotated[Session, Depends(get_db)]) -> Response:
    """Return audio for the text, or 404 so the browser can use its own free voice."""
    try:
        config = store.load_tts_config(db, request.app.state.settings)
    except crypto.SecretKeyError as exc:
        raise HTTPException(503, {"code": str(exc), "message": str(exc)}) from exc
    if config is None or config.provider == "browser":
        raise HTTPException(
            404, {"code": "tts_not_configured", "message": "Use the browser voice."}
        )
    try:
        audio, media_type = synthesize(config, body.text)
    except TtsError as exc:
        raise HTTPException(502, {"code": "tts_failed", "message": str(exc)}) from exc
    return Response(content=audio, media_type=media_type)
