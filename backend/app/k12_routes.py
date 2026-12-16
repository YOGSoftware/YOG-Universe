"""Unauthenticated, non-persistent K–12 guidance and planning endpoints."""
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.db import get_db
from app.k12 import check_unit, load_guidance, public_grade, public_map, study_plan

router = APIRouter(prefix="/v1/k12", tags=["K–12 guidance"])
DB = Annotated[Session, Depends(get_db, scope="function")]
Subject = Literal["math", "ela", "science", "social-studies"]


class CheckAnswers(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    answers: dict[str, Any] = Field(min_length=3, max_length=3)


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grade: int = Field(ge=0, le=12, strict=True)
    state: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    subjects: list[Subject] = Field(min_length=1, max_length=4)
    start_date: date
    weeks: int = Field(default=8, ge=4, le=16, strict=True)
    minutes_per_day: int = Field(default=30, ge=15, le=120, strict=True)
    days_per_week: int = Field(default=4, ge=1, le=7, strict=True)
    content_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @field_validator("subjects")
    @classmethod
    def unique_subjects(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("Select each subject only once")
        return value

    @field_validator("state", mode="before")
    @classmethod
    def normalize_state(cls, value):
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("start_date")
    @classmethod
    def supported_date(cls, value):
        if not date(2000, 1, 1) <= value <= date(2100, 12, 31):
            raise ValueError("Study start dates must be between 2000 and 2100")
        return value


@router.get("/map")
def guidance_map(db: DB):
    return public_map(db, load_guidance())


@router.get("/grades/{grade}")
def guidance_grade(grade: Annotated[int, Path(ge=0, le=12)], db: DB):
    return public_grade(db, load_guidance(), grade)


@router.post("/units/{unit_id}/check")
def checkpoint(unit_id: Annotated[str, Path(pattern=r"^g(?:[0-9]|1[0-2])-(?:math|ela|science|social-studies)$")], payload: CheckAnswers):
    return check_unit(load_guidance(), unit_id, payload.answers, payload.content_hash)


@router.post("/plans")
def plan(payload: PlanRequest, db: DB):
    return study_plan(db, load_guidance(), payload.model_dump())
