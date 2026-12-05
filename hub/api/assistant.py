"""Voice and text assistant endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from hub.api.deps import get_db, require_hub_token
from hub.assistant import habits, service

router = APIRouter()


class UtteranceIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    session_id: str | None = Field(default=None, max_length=64)


@router.post("/assistant/utterance", dependencies=[Depends(require_hub_token)])
def utterance(
    request: Request, body: UtteranceIn, db: Annotated[Session, Depends(get_db)]
) -> dict[str, Any]:
    """Understand a sentence, run any commands in it and return the reply for the orb."""
    return service.handle_utterance(
        db,
        request.app.state.settings,
        body.text,
        body.session_id or "default",
        getattr(request.app.state, "broadcast", None),
    )


@router.get("/assistant/suggestions", dependencies=[Depends(require_hub_token)])
def suggestions(request: Request, db: Annotated[Session, Depends(get_db)]) -> list[dict[str, Any]]:
    """Routine ideas based on what the owner repeats at the same time of day."""
    return habits.suggest_routines(db, request.app.state.settings)
