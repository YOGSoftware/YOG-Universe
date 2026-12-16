"""Education policy; CEG knowledge judgments never depend on credit balances."""
import hashlib
import json
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.errors import DomainError
from app.models import AuditEvent, Challenge, Course, Lesson, Review, User, Work, now

CHALLENGE_SECONDS = 86400


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def audit(db: Session, actor: User, action: str, resource_id: str, **details) -> None:
    db.add(AuditEvent(actor_id=actor.id, action=action, resource_id=resource_id, details=details))


def require(condition: bool, code: str, message: str, status: int = 409) -> None:
    if not condition:
        raise DomainError(status, code, message)


def get_or_404(db: Session, model, key: str):
    value = db.get(model, key)
    if value is None:
        raise DomainError(404, "not_found", "Record not found")
    return value


def lock_work(db: Session, work_id: str) -> Work:
    result = db.execute(update(Work).where(Work.id == work_id).values(revision=Work.revision + 1))
    require(result.rowcount == 1, "not_found", "Work not found", 404)
    work = db.get(Work, work_id, populate_existing=True)
    return work


def teacher_for(db: Session, work: Work) -> User | None:
    if work.lesson_id:
        lesson = get_or_404(db, Lesson, work.lesson_id)
        return get_or_404(db, User, get_or_404(db, Course, lesson.course_id).teacher_id)
    return None


def conflicts(db: Session, work: Work, actor: User) -> bool:
    people = [get_or_404(db, User, work.author_id)]
    teacher = teacher_for(db, work)
    if teacher:
        people.append(teacher)
    return any(actor.id == person.id or (actor.organization and actor.organization == person.organization) for person in people)


def eligible_reviews(db: Session, work: Work) -> list[Review]:
    reviews = list(db.scalars(select(Review).where(Review.work_id == work.id)))
    accepted = []
    seen = set()
    for review in reviews:
        reviewer = get_or_404(db, User, review.reviewer_id)
        if (review.verdict == "approve" and reviewer.is_active and "reviewer" in reviewer.roles
                and reviewer.organization and reviewer.organization == review.organization
                and reviewer.organization not in seen and not conflicts(db, work, reviewer)
                and review.content_hash == work.content_hash):
            accepted.append(review)
            seen.add(reviewer.organization)
    return accepted


def review_work(db: Session, actor: User, work_id: str, payload) -> Work:
    work = lock_work(db, work_id)
    require(work.status == "submitted", "not_reviewable", "Only submitted work can be reviewed")
    require(bool(actor.organization), "unverified_reviewer", "Reviewer needs an operator-verified organization", 403)
    require(not conflicts(db, work, actor), "conflicted_review", "Authors, teachers and their organizations cannot review this work", 403)
    require(payload.content_hash == work.content_hash, "stale_review", "Review must refer to the exact submitted content")
    require(db.scalar(select(Review.id).where(Review.work_id == work.id, (Review.reviewer_id == actor.id) | (Review.organization == actor.organization))) is None,
            "duplicate_review", "A reviewer or organization may review a work only once")
    db.add(Review(work_id=work.id, reviewer_id=actor.id, organization=actor.organization,
                  verdict=payload.verdict, rationale=payload.rationale, content_hash=work.content_hash))
    db.flush()
    if payload.verdict == "reject":
        work.status = "rejected"
    elif len(eligible_reviews(db, work)) >= 2:
        work.status = "pending"
        work.eligible_at = now() + CHALLENGE_SECONDS
    audit(db, actor, "work.reviewed", work.id, verdict=payload.verdict, content_hash=work.content_hash)
    return work


def settle_work(db: Session, actor: User, work_id: str) -> Work:
    from app.rewards import award

    work = lock_work(db, work_id)
    require(actor.id == work.author_id or "admin" in actor.roles, "forbidden", "Only the author or an administrator may settle", 403)
    if work.status == "settled":
        return work
    require(work.status == "pending", "not_pending", "Work must have two approvals and no open challenges")
    require(work.eligible_at is not None and now() >= work.eligible_at, "challenge_window", "The challenge window has not elapsed")
    # Lock all eligibility identities in deterministic order, then refresh the
    # identity map. Permission changes must serialize with this settlement.
    participants = {work.author_id, *db.scalars(select(Review.reviewer_id).where(Review.work_id == work.id))}
    teacher = teacher_for(db, work)
    if teacher:
        participants.add(teacher.id)
    list(db.scalars(select(User).where(User.id.in_(participants)).order_by(User.id).with_for_update().execution_options(populate_existing=True)))
    author = get_or_404(db, User, work.author_id)
    require(author.is_active and bool(author.organization), "unverified_author", "Reward recipients need an active, operator-verified identity", 403)
    require(len(eligible_reviews(db, work)) >= 2, "review_no_longer_eligible", "Two independent current reviews are required")
    require(not db.scalar(select(Challenge.id).where(Challenge.work_id == work.id, Challenge.status == "open")), "open_challenge", "An open challenge blocks settlement")
    teacher = teacher_for(db, work)
    if teacher:
        require(teacher.is_active and "teacher" in teacher.roles and bool(teacher.organization), "ineligible_teacher", "Teacher eligibility must be current")
        require(teacher.id != author.id and teacher.organization != author.organization, "own_work_learning", "Learning rewards require an independent course author")
    metadata = {"work_id": work.id, "content_hash": work.content_hash, "policy": work.policy_id}
    award(db, source_key=work.reward_key + ":author", beneficiary_id=author.id, kind=work.kind,
          amount=10 if work.kind == "learning" else 50, metadata=metadata)
    if teacher:
        award(db, source_key=work.reward_key + ":teacher", beneficiary_id=teacher.id, kind="teaching", amount=5, metadata=metadata)
    work.status = "settled"
    work.settled_at = now()
    audit(db, actor, "work.settled", work.id, content_hash=work.content_hash)
    return work
