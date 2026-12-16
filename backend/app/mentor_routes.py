from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.mentor import assess, learning_plan, lesson_public
from app.models import MentorAttempt, MentorGraphRecord, MentorLesson, MentorTrack
from app.routes import Actor, Key, idempotent
from app.services import get_or_404

router = APIRouter(prefix="/v1/mentor", tags=["Quant mentoring"])
DB = Annotated[Session, Depends(get_db, scope="function")]


class Answers(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    answers: dict[str, Any] = Field(min_length=1, max_length=20)


@router.get("/plan")
def plan(db: DB):
    return learning_plan(db)


@router.get("/tracks")
def tracks(db: DB):
    return {"items": [{"id": track.id, "title": track.title, "description": track.description, "version": track.version, "scope": track.scope, "source_references": track.source_references} for track in db.scalars(select(MentorTrack).order_by(MentorTrack.id))]}


@router.get("/lessons/{lesson_id}")
def lesson(lesson_id: str, db: DB):
    stored = get_or_404(db, MentorLesson, lesson_id)
    track = get_or_404(db, MentorTrack, stored.track_id)
    graph = db.get(MentorGraphRecord, lesson_id)
    return {**lesson_public(stored), "source_references": [source for source in track.source_references if source["id"] in stored.body["source_ids"]],
            "ceg_knowledge_points": graph.knowledge_points if graph else []}


@router.post("/lessons/{lesson_id}/check")
def check(lesson_id: str, payload: Answers, db: DB):
    """Anonymous formative feedback; no response text is saved."""
    return assess(get_or_404(db, MentorLesson, lesson_id), payload.answers, payload.content_hash)


@router.post("/lessons/{lesson_id}/attempts", status_code=201)
def save_attempt(lesson_id: str, payload: Answers, actor: Actor, db: DB, key: Key):
    def save():
        stored = get_or_404(db, MentorLesson, lesson_id)
        result = assess(stored, payload.answers, payload.content_hash)
        attempt = MentorAttempt(user_id=actor.id, lesson_id=lesson_id, content_hash=stored.content_hash, answers=payload.answers, result=result)
        db.add(attempt)
        db.flush()
        return {"attempt_id": attempt.id, "created_at": attempt.created_at, **result}
    return idempotent(db, actor, key, "mentor_attempt:" + lesson_id, payload.model_dump(), save)


@router.get("/progress")
def progress(actor: Actor, db: DB, limit: Annotated[int, Query(ge=1, le=100)] = 50,
             offset: Annotated[int, Query(ge=0, le=100000)] = 0):
    attempts = list(db.scalars(select(MentorAttempt).where(MentorAttempt.user_id == actor.id).order_by(MentorAttempt.created_at.desc(), MentorAttempt.id.desc()).limit(limit).offset(offset)))
    return {"items": [{"attempt_id": attempt.id, "lesson_id": attempt.lesson_id, "created_at": attempt.created_at,
                       "result": attempt.result, "review_at": [attempt.created_at + days * 86400 for days in (1, 7, 21)]} for attempt in attempts],
            "limit": limit, "offset": offset, "scope": "Private practice history; not a credential or independently verified mastery."}
