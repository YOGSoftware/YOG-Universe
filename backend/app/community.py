"""Operator-selected K–12 materials shared directly with invited peers."""
import re
import secrets
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.auth import require_roles
from app.db import get_db
from app.k12 import load_guidance
from app.models import AuditEvent, CommunityGrant, User
from app.security import token_hash, utc_now

router = APIRouter(prefix="/v1/community", tags=["Community materials"])
EXPORT_PATH = "/v1/community/materials"
GRANT_TTL = 7 * 24 * 60 * 60
_invitation = HTTPBearer(auto_error=False, scheme_name="CommunityInvitation")
_token_pattern = re.compile(r"yog_share_[A-Za-z0-9_-]{43}")
Admin = Annotated[User, Depends(require_roles("admin"))]
Database = Annotated[Session, Depends(get_db, scope="function")]
GradeID = Annotated[str, StringConstraints(pattern=r"^grade-(?:[0-9]|1[0-2])$")]


class CommunityCors:
    """Only the invitation-authenticated export accepts unknown browser origins."""
    def __init__(self, app, **school_options):
        self.school = CORSMiddleware(app, **school_options)
        self.export = CORSMiddleware(
            app, allow_origins=["*"], allow_methods=["GET"], allow_headers=["Authorization"],
            allow_credentials=False,
        )

    async def __call__(self, scope, receive, send):
        middleware = self.export if scope.get("path") == EXPORT_PATH else self.school
        await middleware(scope, receive, send)


class PublicActivity(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=2000)


class GrantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    label: str = Field(min_length=1, max_length=80)
    material_ids: list[GradeID] = Field(min_length=1, max_length=13)
    activity: PublicActivity | None = None

    @field_validator("material_ids")
    @classmethod
    def unique_packs(cls, ids: list[str]) -> list[str]:
        if len(ids) != len(set(ids)):
            raise ValueError("Select each grade once")
        return ids


def _grant_view(grant: CommunityGrant) -> dict:
    return {
        "id": grant.id, "label": grant.label, "material_ids": grant.material_ids,
        "expires_at": grant.expires_at, "revoked": grant.revoked_at is not None,
    }


@router.get("")
def sharing_settings(admin: Admin, db: Database):
    grades = sorted(load_guidance()["grades"], key=lambda grade: grade["grade"])
    grants = db.scalars(select(CommunityGrant).where(
        CommunityGrant.owner_id == admin.id, CommunityGrant.expires_at > utc_now(),
    ).order_by(CommunityGrant.expires_at.desc(), CommunityGrant.id))
    return {
        "materials": [{"id": f"grade-{grade['grade']}", "title": grade["label"]} for grade in grades],
        "grants": [_grant_view(grant) for grant in grants],
    }


@router.post("/grants", status_code=201)
def create_grant(payload: GrantRequest, admin: Admin, db: Database):
    now = utc_now()
    # Serialize issuance per owner so concurrent requests respect the active grant cap.
    db.execute(select(User.id).where(User.id == admin.id).with_for_update())
    db.execute(delete(CommunityGrant).where(
        CommunityGrant.owner_id == admin.id,
        (CommunityGrant.expires_at <= now) | CommunityGrant.revoked_at.is_not(None),
    ))
    count = db.scalar(select(func.count()).select_from(CommunityGrant).where(
        CommunityGrant.owner_id == admin.id,
    ))
    if count >= 64:
        raise HTTPException(409, "Revoke an invitation before creating another")
    token = "yog_share_" + secrets.token_urlsafe(32)
    grant = CommunityGrant(
        owner_id=admin.id, token_hash=token_hash(token), label=payload.label,
        material_ids=payload.material_ids, expires_at=now + GRANT_TTL,
        activity=payload.activity.model_dump() if payload.activity else None,
    )
    db.add(grant)
    db.flush()
    db.add(AuditEvent(actor_id=admin.id, action="community.grant",
                      resource_id=grant.id, details={"material_ids": grant.material_ids}))
    return {**_grant_view(grant), "token": token}


@router.post("/grants/{grant_id}/revoke", status_code=204)
def revoke_grant(grant_id: UUID, admin: Admin, db: Database) -> Response:
    grant = db.scalar(select(CommunityGrant).where(
        CommunityGrant.id == str(grant_id), CommunityGrant.owner_id == admin.id,
    ).with_for_update())
    if grant is None:
        raise HTTPException(404, "Invitation could not be found")
    if grant.revoked_at is None:
        grant.revoked_at = utc_now()
        db.add(AuditEvent(actor_id=admin.id, action="community.revoke",
                          resource_id=grant.id, details={}))
    return Response(status_code=204)


def _grade_material(guidance: dict, grade_id: str) -> dict:
    number = int(grade_id.removeprefix("grade-"))
    label = next(grade["label"] for grade in guidance["grades"] if grade["grade"] == number)
    lessons = [{
        "title": unit["title"],
        "body": "\n\n".join((
            "\n".join(unit["focus"]), "Practice\n" + "\n".join(unit["activities"]),
            unit["next_step"],
        )),
    } for unit in guidance["units"] if unit["grade"] == number]
    return {"id": grade_id, "title": label, "lessons": lessons}


@router.get("/materials")
def download_materials(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_invitation)], db: Database,
):
    unauthorized = HTTPException(401, "A current material invitation is required",
                                 headers={"WWW-Authenticate": "Bearer"})
    if credentials is None or not _token_pattern.fullmatch(credentials.credentials):
        raise unauthorized
    result = db.execute(select(CommunityGrant, User.roles).join(User).where(
        CommunityGrant.token_hash == token_hash(credentials.credentials),
        CommunityGrant.revoked_at.is_(None), CommunityGrant.expires_at > utc_now(),
        User.is_active.is_(True),
    )).one_or_none()
    if result is None or "admin" not in result.roles:
        raise unauthorized
    grant = result.CommunityGrant
    guidance = load_guidance()
    materials = [_grade_material(guidance, grade_id) for grade_id in grant.material_ids]
    if grant.activity:
        materials[0]["lessons"].insert(0, grant.activity)
    return {"format": "yog-universe.materials.v1", "materials": materials}
