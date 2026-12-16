"""Anonymous, stateless one-question-at-a-time guided practice."""
from typing import Annotated, Any

from fastapi import APIRouter, Path
from pydantic import BaseModel, ConfigDict, Field

from app.socratic import check_answer, load_bank, public_map, public_question, public_skill

router = APIRouter(prefix="/v1/socratic", tags=["Socratic practice"])
QuestionID = Annotated[str, Path(pattern=r"^ov-(?:0[1-8]-q[1-7]|capstone)$")]


class CheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    answer: Any = None
    failed_attempts: int = Field(default=0, ge=0, le=3, strict=True)
    show_solution: bool = Field(default=False, strict=True)


@router.get("/map")
def guidance_map():
    return public_map(load_bank())


@router.get("/skills/{skill_id}")
def skill(skill_id: Annotated[str, Path(pattern=r"^ov-0[1-8]$")]):
    return public_skill(load_bank(), skill_id)


@router.get("/questions/{question_id}")
def question(question_id: QuestionID):
    return public_question(load_bank(), question_id)


@router.post("/questions/{question_id}/check")
def check(question_id: QuestionID, payload: CheckRequest):
    return check_answer(load_bank(), question_id, payload.content_hash, payload.answer, payload.failed_attempts, payload.show_solution)
