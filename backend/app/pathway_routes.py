"""Two learning applications, one private journey and reviewed credit system."""
from typing import Annotated, Literal

from fastapi import APIRouter, Path
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.pathways import (
    learning_map,
    progress,
    record_practice,
    resolve_node,
    save_plan,
    submit_evidence,
)
from app.routes import DB, Actor, Key, idempotent

router = APIRouter(prefix="/v1/pathways", tags=["Learning pathways"])
App = Annotated[Literal["k12", "quant"], Path()]
NodeId = Annotated[str, Field(min_length=3, max_length=100, pattern=r"^(?:k12|quant):[a-z0-9-]+$")]


class PracticeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    node_id: NodeId
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class EvidenceInput(PracticeInput):
    response: str = Field(min_length=80, max_length=10000)

    @field_validator("response")
    @classmethod
    def response_text(cls, value):
        value = value.strip()
        if len(value) < 80 or any(ord(c) < 32 and c not in "\n\r\t" for c in value):
            raise ValueError("Explain your reasoning in at least 80 visible characters")
        value.encode("utf-8")
        return value


class PlanInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    node_ids: list[NodeId] = Field(max_length=20)

    @field_validator("node_ids")
    @classmethod
    def unique_ids(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("Choose each learning node once")
        return value


@router.get("/progress")
def private_progress(actor: Actor, db: DB):
    return progress(db, actor.id)


@router.get("/{app}/map")
def public_map(app: App, db: DB):
    return learning_map(db, app)


@router.post("/{app}/practice", status_code=201)
def practice(app: App, payload: PracticeInput, actor: Actor, db: DB, key: Key):
    def create():
        return record_practice(db, actor, resolve_node(db, app, payload.node_id, payload.content_hash))
    return idempotent(db, actor, key, "pathway_practice:" + app, payload.model_dump(), create)


@router.post("/{app}/plan")
def plan(app: App, payload: PlanInput, actor: Actor, db: DB, key: Key):
    return idempotent(db, actor, key, "pathway_plan:" + app, payload.model_dump(), lambda: save_plan(db, actor, app, payload.node_ids))


@router.post("/{app}/evidence", status_code=201)
def evidence(app: App, payload: EvidenceInput, actor: Actor, db: DB, key: Key):
    def create():
        return submit_evidence(db, actor, resolve_node(db, app, payload.node_id, payload.content_hash), payload.response)
    return idempotent(db, actor, key, "pathway_evidence:" + app, payload.model_dump(), create)
