from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth import get_current_user, public_user, require_roles
from app.ceg_adapter import CEGSnapshotError, validate_ceg_snapshot
from app.db import get_db
from app.errors import DomainError
from app.models import (
    AuditEvent,
    AuthSession,
    Challenge,
    Course,
    Enrollment,
    IdempotencyRecord,
    Lesson,
    Review,
    RewardPolicy,
    RewardTransaction,
    User,
    Work,
    now,
)
from app.rewards import REWARD_AMOUNTS, audit_ledger, balance
from app.schemas import (
    ChallengeInput,
    ContributionInput,
    CourseInput,
    DecisionInput,
    LearningInput,
    LessonInput,
    ReviewInput,
    UserUpdate,
)
from app.services import (
    CHALLENGE_SECONDS,
    audit,
    conflicts,
    digest,
    get_or_404,
    lock_work,
    require,
    review_work,
    settle_work,
)

router = APIRouter(prefix="/v1")
DB = Annotated[Session, Depends(get_db, scope="function")]
Actor = Annotated[User, Depends(get_current_user)]
Teacher = Annotated[User, Depends(require_roles("teacher"))]
Reviewer = Annotated[User, Depends(require_roles("reviewer"))]
Admin = Annotated[User, Depends(require_roles("admin"))]
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=100, pattern=r"^[A-Za-z0-9._:-]+$")]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=100000)]


def row(value, *fields):
    return {field: getattr(value, field) for field in fields}


def course_view(course):
    return row(course, "id", "teacher_id", "title", "description", "domain", "status", "created_at")


def lesson_view(lesson):
    return row(lesson, "id", "course_id", "title", "content", "assessment_prompt", "rubric", "position", "content_hash")


def work_view(work):
    return row(work, "id", "author_id", "kind", "lesson_id", "title", "body", "evidence", "content_hash", "status", "eligible_at", "settled_at", "created_at", "policy_id")


def idempotent(db: Session, actor: User, key: str, action: str, payload: dict, operation):
    # Serializes a user's create operations on PostgreSQL. SQLite transactions
    # acquire BEGIN IMMEDIATE, and the unique key is a final backstop.
    db.execute(update(User).where(User.id == actor.id).values(is_active=User.is_active))
    fingerprint = digest({"action": action, "payload": payload})
    previous = db.scalar(select(IdempotencyRecord).where(IdempotencyRecord.user_id == actor.id, IdempotencyRecord.key == key))
    if previous:
        require(previous.request_hash == fingerprint, "idempotency_conflict", "Idempotency key was already used for a different request")
        return previous.response
    response = operation()
    db.add(IdempotencyRecord(user_id=actor.id, key=key, request_hash=fingerprint, response=response))
    db.flush()
    return response


@router.get("/policy", tags=["Rewards"])
def policy(db: DB):
    value = get_or_404(db, RewardPolicy, "education-v1")
    return {**row(value, "id", "total_cap", "daily_cap", "issued"), "rewards": REWARD_AMOUNTS,
            "unit": "in_app_credit", "redeemable": False, "transferable": False,
            "independent_reviews_required": 2, "challenge_seconds": CHALLENGE_SECONDS}


@router.get("/courses", tags=["Education"])
def courses(db: DB, limit: Limit = 20, offset: Offset = 0):
    return {"items": [course_view(c) for c in db.scalars(select(Course).where(Course.status == "published").order_by(Course.created_at, Course.id).limit(limit).offset(offset))]}


@router.post("/courses", status_code=201, tags=["Education"])
def create_course(payload: CourseInput, actor: Teacher, db: DB, key: Key):
    def create():
        course = Course(teacher_id=actor.id, **payload.model_dump())
        db.add(course)
        db.flush()
        audit(db, actor, "course.created", course.id)
        return course_view(course)
    return idempotent(db, actor, key, "create_course", payload.model_dump(), create)


@router.get("/courses/{course_id}", tags=["Education"])
def course(course_id: str, actor: Actor, db: DB):
    value = get_or_404(db, Course, course_id)
    require(value.status == "published" or value.teacher_id == actor.id or "admin" in actor.roles, "not_found", "Course not found", 404)
    return {**course_view(value), "lessons": [lesson_view(lesson) for lesson in db.scalars(select(Lesson).where(Lesson.course_id == value.id).order_by(Lesson.position))]}


@router.post("/courses/{course_id}/lessons", status_code=201, tags=["Education"])
def add_lesson(course_id: str, payload: LessonInput, actor: Teacher, db: DB, key: Key):
    def create():
        value = db.scalar(select(Course).where(Course.id == course_id).with_for_update())
        require(value is not None, "not_found", "Course not found", 404)
        require(value.teacher_id == actor.id, "forbidden", "Only the course teacher may add lessons", 403)
        require(value.status == "draft", "immutable_course", "Published courses are immutable; create a new course for a revised edition")
        lesson = Lesson(course_id=course_id, content_hash=digest(payload.model_dump()), **payload.model_dump())
        db.add(lesson)
        db.flush()
        audit(db, actor, "lesson.created", lesson.id, content_hash=lesson.content_hash)
        return lesson_view(lesson)
    return idempotent(db, actor, key, "add_lesson:" + course_id, payload.model_dump(), create)


@router.post("/courses/{course_id}/publish", tags=["Education"])
def publish_course(course_id: str, actor: Admin, db: DB):
    value = db.scalar(select(Course).where(Course.id == course_id).with_for_update())
    require(value is not None, "not_found", "Course not found", 404)
    require(value.teacher_id != actor.id, "self_publication", "An independent administrator must publish the course", 403)
    teacher = get_or_404(db, User, value.teacher_id)
    require(teacher.is_active and bool(teacher.organization) and "teacher" in teacher.roles,
            "unverified_teacher", "Course teacher must be active and operator verified")
    require(db.scalar(select(Lesson.id).where(Lesson.course_id == course_id)) is not None, "empty_course", "Add at least one lesson before publication")
    if value.status != "published":
        value.status = "published"
        audit(db, actor, "course.published", value.id)
    return course_view(value)


@router.post("/courses/{course_id}/enroll", status_code=201, tags=["Education"])
def enroll(course_id: str, actor: Actor, db: DB, key: Key):
    def create():
        value = get_or_404(db, Course, course_id)
        require(value.status == "published", "unpublished", "Only published courses accept enrollments")
        require(value.teacher_id != actor.id, "own_course", "A teacher cannot enroll for rewards in their own course")
        enrollment = db.scalar(select(Enrollment).where(Enrollment.course_id == course_id, Enrollment.user_id == actor.id))
        if enrollment is None:
            enrollment = Enrollment(course_id=course_id, user_id=actor.id)
            db.add(enrollment)
            db.flush()
            audit(db, actor, "course.enrolled", course_id)
        return row(enrollment, "id", "course_id", "user_id", "created_at")
    return idempotent(db, actor, key, "enroll:" + course_id, {}, create)


@router.post("/lessons/{lesson_id}/submissions", status_code=201, tags=["Learning"])
def submit_learning(lesson_id: str, payload: LearningInput, actor: Actor, db: DB, key: Key):
    def create():
        lesson = get_or_404(db, Lesson, lesson_id)
        require(db.scalar(select(Enrollment.id).where(Enrollment.course_id == lesson.course_id, Enrollment.user_id == actor.id)) is not None, "not_enrolled", "Enroll in this course before submitting", 403)
        evidence = {"artifact_sha256": payload.artifact_sha256, "lesson_content_hash": lesson.content_hash}
        work = Work(author_id=actor.id, lesson_id=lesson.id, kind="learning", title=lesson.title,
                    body=payload.response, evidence=evidence,
                    content_hash=digest({"author_id": actor.id, "lesson_id": lesson.id, "response": payload.response, "evidence": evidence}),
                    reward_key=f"learning:{actor.id}:{lesson.id}")
        db.add(work)
        db.flush()
        audit(db, actor, "learning.submitted", work.id, content_hash=work.content_hash)
        return work_view(work)
    return idempotent(db, actor, key, "submit_learning:" + lesson_id, payload.model_dump(), create)


@router.post("/contributions", status_code=201, tags=["Contributions"])
def submit_contribution(payload: ContributionInput, actor: Actor, db: DB, key: Key):
    def create():
        try:
            snapshot = validate_ceg_snapshot(payload.ceg_snapshot)
        except CEGSnapshotError as error:
            raise DomainError(422, "invalid_ceg_snapshot", str(error)) from error
        require(bool(snapshot["record"]["evidence_references"]), "missing_evidence", "Contribution must include a source-linked CEG evidence reference", 422)
        evidence = {"ceg_snapshot": snapshot, "prior_work": payload.prior_work, "artifact_sha256": payload.artifact_sha256,
                    "scientific_approval": "not_assessed", "provenance_authenticity": "not_verified", "freshness": "not_checked"}
        # One application award per exact CEG claim revision across all users.
        claim = snapshot["record"]["claim"]
        version = {part: claim["version"][part] for part in ("major", "minor", "patch")}
        version["prerelease"] = claim["version"].get("prerelease")
        reward_key = "contribution:" + digest({"id": claim["id"], "version": version})
        work = Work(author_id=actor.id, kind="contribution", title=payload.title, body=payload.summary,
                    evidence=evidence, reward_key=reward_key,
                    content_hash=digest({"author_id": actor.id, **payload.model_dump()}))
        db.add(work)
        db.flush()
        audit(db, actor, "contribution.submitted", work.id, content_hash=work.content_hash)
        return work_view(work)
    return idempotent(db, actor, key, "submit_contribution", payload.model_dump(), create)


@router.get("/works", tags=["Review"])
def works(actor: Actor, db: DB, limit: Limit = 20, offset: Offset = 0):
    query = select(Work).order_by(Work.created_at, Work.id)
    if not {"admin", "reviewer"}.intersection(actor.roles):
        query = query.where(Work.author_id == actor.id)
    return {"items": [work_view(w) for w in db.scalars(query.limit(limit).offset(offset))]}


@router.get("/works/{work_id}", tags=["Review"])
def work(work_id: str, actor: Actor, db: DB):
    value = get_or_404(db, Work, work_id)
    require(value.author_id == actor.id or bool({"admin", "reviewer"}.intersection(actor.roles)), "not_found", "Work not found", 404)
    lesson = None
    if value.kind == "learning" and value.lesson_id:
        # Resolve assessment criteria only after author/reviewer visibility is
        # established. Published lessons are immutable, so this is the exact
        # lesson against which the learner submitted their response.
        lesson = row(get_or_404(db, Lesson, value.lesson_id), "id", "course_id", "title", "content", "assessment_prompt", "rubric")
    return {**work_view(value), "lesson": lesson, "reviews": [row(r, "id", "reviewer_id", "organization", "verdict", "rationale", "content_hash", "created_at") for r in db.scalars(select(Review).where(Review.work_id == value.id))],
            "challenges": [row(c, "id", "challenger_id", "reason", "evidence_hash", "status", "decided_by", "decision_reason") for c in db.scalars(select(Challenge).where(Challenge.work_id == value.id))]}


@router.post("/works/{work_id}/reviews", tags=["Review"])
def review(work_id: str, payload: ReviewInput, actor: Reviewer, db: DB, key: Key):
    return idempotent(db, actor, key, "review:" + work_id, payload.model_dump(), lambda: work_view(review_work(db, actor, work_id, payload)))


@router.post("/works/{work_id}/settle", tags=["Rewards"])
def settle(work_id: str, actor: Actor, db: DB):
    return work_view(settle_work(db, actor, work_id))


@router.post("/works/{work_id}/challenges", status_code=201, tags=["Review"])
def challenge(work_id: str, payload: ChallengeInput, actor: Actor, db: DB, key: Key):
    def create():
        value = lock_work(db, work_id)
        require(value.author_id == actor.id or bool({"reviewer", "admin"}.intersection(actor.roles)), "forbidden", "Only the author or an authorized reviewer may challenge this private work", 403)
        require(value.status in {"pending", "challenged"}, "not_challengeable", "Only pending work can be challenged")
        record = Challenge(work_id=value.id, challenger_id=actor.id, **payload.model_dump())
        db.add(record)
        db.flush()
        value.status = "challenged"
        audit(db, actor, "work.challenged", value.id, challenge_id=record.id)
        return row(record, "id", "work_id", "status")
    return idempotent(db, actor, key, "challenge:" + work_id, payload.model_dump(), create)


@router.post("/challenges/{challenge_id}/decide", tags=["Review"])
def decide(challenge_id: str, payload: DecisionInput, actor: Admin, db: DB):
    record = get_or_404(db, Challenge, challenge_id)
    value = lock_work(db, record.work_id)
    db.refresh(record)
    require(record.status == "open", "challenge_closed", "This challenge has already been decided")
    require(not conflicts(db, value, actor) and record.challenger_id != actor.id, "conflicted_decision", "An independent administrator must decide the challenge", 403)
    reviewer_ids = set(db.scalars(select(Review.reviewer_id).where(Review.work_id == value.id)))
    challenger = get_or_404(db, User, record.challenger_id)
    reviewer_orgs = set(db.scalars(select(Review.organization).where(Review.work_id == value.id)))
    require(actor.id not in reviewer_ids and bool(actor.organization) and actor.organization != challenger.organization and actor.organization not in reviewer_orgs,
            "conflicted_decision", "Decision maker must be verified and independent of the review panel and challenger", 403)
    record.status = "upheld" if payload.decision == "uphold" else "dismissed"
    record.decided_by = actor.id
    record.decision_reason = payload.rationale
    db.flush()
    if payload.decision == "uphold":
        value.status = "rejected"
    elif value.status != "rejected" and not db.scalar(select(Challenge.id).where(Challenge.work_id == value.id, Challenge.status == "open")):
        value.status = "pending"
        value.eligible_at = now() + CHALLENGE_SECONDS
    audit(db, actor, "challenge.decided", record.id, decision=payload.decision)
    return work_view(value)


@router.get("/wallet", tags=["Rewards"])
def wallet(actor: Actor, db: DB):
    return {"user_id": actor.id, "balance": balance(db, actor.id), "unit": "in_app_credit", "redeemable": False}


@router.get("/wallet/transactions", tags=["Rewards"])
def transactions(actor: Actor, db: DB, limit: Limit = 20, offset: Offset = 0):
    return {"items": [row(t, "id", "kind", "amount", "source_key", "policy_id", "details", "created_at") for t in db.scalars(select(RewardTransaction).where(RewardTransaction.beneficiary_id == actor.id).order_by(RewardTransaction.created_at, RewardTransaction.id).limit(limit).offset(offset))]}


@router.get("/admin/users", tags=["Administration"])
def users(actor: Admin, db: DB, limit: Limit = 20, offset: Offset = 0):
    return {"items": [{**public_user(u), "is_active": u.is_active} for u in db.scalars(select(User).order_by(User.created_at, User.id).limit(limit).offset(offset))]}


@router.patch("/admin/users/{user_id}", tags=["Administration"])
def update_user(user_id: str, payload: UserUpdate, actor: Admin, db: DB):
    require(user_id != actor.id, "self_admin_change", "An administrator cannot change their own permissions", 403)
    user = get_or_404(db, User, user_id)
    user.roles = sorted(set(payload.roles))
    user.organization = payload.organization.strip().casefold()
    user.is_active = payload.is_active
    db.execute(update(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)).values(revoked_at=now()))
    audit(db, actor, "user.permissions_changed", user.id, roles=user.roles, organization=user.organization, is_active=user.is_active, reason=payload.reason)
    return public_user(user)


@router.get("/admin/audit", tags=["Administration"])
def events(actor: Admin, db: DB, limit: Limit = 20, offset: Offset = 0):
    return {"items": [row(e, "id", "actor_id", "action", "resource_id", "details", "created_at") for e in db.scalars(select(AuditEvent).order_by(AuditEvent.created_at, AuditEvent.id).limit(limit).offset(offset))]}


@router.get("/admin/ledger-audit", tags=["Administration"])
def ledger_audit(actor: Admin, db: DB):
    return audit_ledger(db)
