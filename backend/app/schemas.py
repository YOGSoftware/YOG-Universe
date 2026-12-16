from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text100 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=20000)]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CourseInput(Input):
    title: Title
    description: LongText
    domain: Text100


class LessonInput(Input):
    title: Title
    content: LongText
    assessment_prompt: LongText
    rubric: LongText
    position: int = Field(ge=1, le=1000, strict=True)


class LearningInput(Input):
    response: LongText
    artifact_sha256: Sha256


class ContributionInput(Input):
    title: Title
    summary: LongText
    prior_work: LongText
    artifact_sha256: Sha256
    ceg_snapshot: dict[str, Any]


class ReviewInput(Input):
    verdict: Literal["approve", "reject"]
    rationale: LongText
    content_hash: Sha256
    independent: Literal[True]


class ChallengeInput(Input):
    reason: LongText
    evidence_hash: Sha256


class DecisionInput(Input):
    decision: Literal["uphold", "dismiss"]
    rationale: LongText


class UserUpdate(Input):
    roles: list[Literal["learner", "teacher", "reviewer", "admin"]] = Field(min_length=1, max_length=4)
    organization: Text100
    is_active: bool = True
    reason: LongText
