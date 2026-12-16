"""Relational application records. All timestamps are UTC Unix seconds."""
import time
import uuid
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def new_id() -> str:
    return str(uuid.uuid4())


def now() -> int:
    return int(time.time())


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    display_name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(512))
    roles: Mapped[list[str]] = mapped_column(JSON, default=lambda: ["learner"])
    organization: Mapped[str | None] = mapped_column(String(200), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[int] = mapped_column(BigInteger, default=now)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)
    revoked_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[int] = mapped_column(BigInteger, default=now)


class CommunityGrant(Base):
    __tablename__ = "community_grants"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    label: Mapped[str] = mapped_column(String(80))
    material_ids: Mapped[list[str]] = mapped_column(JSON)
    activity: Mapped[dict[str, str] | None] = mapped_column(JSON(none_as_null=True))
    expires_at: Mapped[int] = mapped_column(BigInteger)
    revoked_at: Mapped[int | None] = mapped_column(BigInteger)


class RateLimitBucket(Base):
    __tablename__ = "rate_limit_buckets"
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    window_start: Mapped[int] = mapped_column(BigInteger)
    count: Mapped[int] = mapped_column(Integer)


class Course(Base):
    __tablename__ = "courses"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    teacher_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    domain: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    created_at: Mapped[int] = mapped_column(BigInteger, default=now)


class Lesson(Base):
    __tablename__ = "lessons"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    assessment_prompt: Mapped[str] = mapped_column(Text)
    rubric: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer)
    content_hash: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("course_id", "position"),)


class Enrollment(Base):
    __tablename__ = "enrollments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[int] = mapped_column(BigInteger, default=now)
    __table_args__ = (UniqueConstraint("course_id", "user_id"),)


class Work(Base):
    __tablename__ = "works"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    author_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)
    lesson_id: Mapped[str | None] = mapped_column(ForeignKey("lessons.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON)
    content_hash: Mapped[str] = mapped_column(String(64))
    reward_key: Mapped[str] = mapped_column(String(200), index=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey("reward_policies.id"), default="education-v1")
    status: Mapped[str] = mapped_column(String(20), default="submitted", index=True)
    eligible_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    settled_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[int] = mapped_column(BigInteger, default=now, index=True)

    __table_args__ = (Index("uq_rewardable_work", "reward_key", unique=True,
                           sqlite_where=text("status != 'rejected'"),
                           postgresql_where=text("status != 'rejected'")),)


class Review(Base):
    __tablename__ = "reviews"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    work_id: Mapped[str] = mapped_column(ForeignKey("works.id"), index=True)
    reviewer_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    organization: Mapped[str] = mapped_column(String(200))
    verdict: Mapped[str] = mapped_column(String(20))
    rationale: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[int] = mapped_column(BigInteger, default=now)
    __table_args__ = (UniqueConstraint("work_id", "reviewer_id"), UniqueConstraint("work_id", "organization"))


class Challenge(Base):
    __tablename__ = "challenges"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    work_id: Mapped[str] = mapped_column(ForeignKey("works.id"), index=True)
    challenger_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(Text)
    evidence_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="open")
    decided_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[int] = mapped_column(BigInteger, default=now)


class RewardPolicy(Base):
    __tablename__ = "reward_policies"
    id: Mapped[str] = mapped_column(String(50), primary_key=True, default="education-v1")
    total_cap: Mapped[int] = mapped_column(BigInteger, default=21000000)
    daily_cap: Mapped[int] = mapped_column(BigInteger, default=10000)
    issued: Mapped[int] = mapped_column(BigInteger, default=0)
    __table_args__ = (CheckConstraint("issued >= 0 AND issued <= total_cap", name="supply_cap"),)


class RewardDailyBudget(Base):
    __tablename__ = "reward_daily_budgets"
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    issued: Mapped[int] = mapped_column(BigInteger, default=0)
    __table_args__ = (CheckConstraint("issued >= 0", name="daily_nonnegative"),)


class RewardTransaction(Base):
    __tablename__ = "reward_transactions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    source_key: Mapped[str] = mapped_column(String(250), unique=True)
    beneficiary_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    amount: Mapped[int] = mapped_column(BigInteger)
    policy_id: Mapped[str] = mapped_column(ForeignKey("reward_policies.id"))
    details: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[int] = mapped_column(BigInteger, default=now)
    __table_args__ = (CheckConstraint("amount > 0", name="positive_reward"),)


class RewardPosting(Base):
    __tablename__ = "reward_postings"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    transaction_id: Mapped[str] = mapped_column(ForeignKey("reward_transactions.id"), index=True)
    account: Mapped[str] = mapped_column(String(50), index=True)
    amount: Mapped[int] = mapped_column(BigInteger)
    __table_args__ = (UniqueConstraint("transaction_id", "account"), CheckConstraint("amount != 0", name="nonzero_posting"))


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    key: Mapped[str] = mapped_column(String(100))
    request_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[int] = mapped_column(BigInteger, default=now)
    __table_args__ = (UniqueConstraint("user_id", "key"),)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(100), index=True)
    resource_id: Mapped[str] = mapped_column(String(200))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[int] = mapped_column(BigInteger, default=now, index=True)


class CurriculumRelease(Base):
    """Immutable, hash-pinned public reference dataset; not a school offering."""
    __tablename__ = "curriculum_releases"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    version: Mapped[str] = mapped_column(String(40))
    publisher: Mapped[str] = mapped_column(String(300))
    source_url: Mapped[str] = mapped_column(Text)
    source_page: Mapped[str] = mapped_column(Text)
    source_sha256: Mapped[str] = mapped_column(String(64))
    normalized_sha256: Mapped[str] = mapped_column(String(64))
    retrieved_at: Mapped[str] = mapped_column(String(50))
    details: Mapped[dict[str, Any]] = mapped_column(JSON)
    imported_at: Mapped[int] = mapped_column(BigInteger, default=now)


class CatalogCourse(Base):
    __tablename__ = "catalog_courses"
    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    release_id: Mapped[str] = mapped_column(ForeignKey("curriculum_releases.id"), index=True)
    code: Mapped[str] = mapped_column(String(5), index=True)
    title: Mapped[str] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(Text)
    subject_code: Mapped[str] = mapped_column(String(2), index=True)
    subject_title: Mapped[str] = mapped_column(String(300))
    grade_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    grade_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    grade_basis: Mapped[str] = mapped_column(String(100))
    source_row: Mapped[int] = mapped_column(Integer)
    record_hash: Mapped[str] = mapped_column(String(64))
    source_record: Mapped[dict[str, Any]] = mapped_column(JSON)
    __table_args__ = (UniqueConstraint("release_id", "code"),)


class CurriculumJurisdiction(Base):
    __tablename__ = "curriculum_jurisdictions"
    code: Mapped[str] = mapped_column(String(2), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    agency: Mapped[str] = mapped_column(String(300))
    official_url: Mapped[str] = mapped_column(Text)
    standards_url: Mapped[str] = mapped_column(Text)
    source_status: Mapped[str] = mapped_column(String(100))
    coverage_kind: Mapped[str] = mapped_column(String(100))
    alignment_status: Mapped[str] = mapped_column(String(100))
    retrieved_at: Mapped[str] = mapped_column(String(50))
    details: Mapped[dict[str, Any]] = mapped_column(JSON)


class CurriculumGraphRecord(Base):
    __tablename__ = "curriculum_graph_records"
    course_id: Mapped[str] = mapped_column(ForeignKey("catalog_courses.id"), primary_key=True)
    claim_id: Mapped[str] = mapped_column(String(300), unique=True)
    version: Mapped[dict[str, Any]] = mapped_column(JSON)
    reference: Mapped[dict[str, Any]] = mapped_column(JSON)
    record_sha256: Mapped[str] = mapped_column(String(64))
    synced_at: Mapped[int] = mapped_column(BigInteger, default=now)


class MentorTrack(Base):
    __tablename__ = "mentor_tracks"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    version: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text)
    scope: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    source_references: Mapped[list[dict[str, Any]]] = mapped_column(JSON)


class MentorLesson(Base):
    __tablename__ = "mentor_lessons"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    track_id: Mapped[str] = mapped_column(ForeignKey("mentor_tracks.id"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    prerequisites: Mapped[list[str]] = mapped_column(JSON)
    body: Mapped[dict[str, Any]] = mapped_column(JSON)
    content_hash: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("track_id", "sequence"),)


class MentorGraphRecord(Base):
    __tablename__ = "mentor_graph_records"
    lesson_id: Mapped[str] = mapped_column(ForeignKey("mentor_lessons.id"), primary_key=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    knowledge_points: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    synced_at: Mapped[int] = mapped_column(BigInteger, default=now)


class MentorAttempt(Base):
    __tablename__ = "mentor_attempts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    lesson_id: Mapped[str] = mapped_column(ForeignKey("mentor_lessons.id"), index=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    answers: Mapped[dict[str, Any]] = mapped_column(JSON)
    result: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[int] = mapped_column(BigInteger, default=now, index=True)


class PathwayPractice(Base):
    """Private self-reported practice, never a mastery or reward attestation."""
    __tablename__ = "pathway_practice"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    node_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    app: Mapped[str] = mapped_column(String(10))
    content_hash: Mapped[str] = mapped_column(String(64))
    practice_count: Mapped[int] = mapped_column(Integer, default=0)
    last_practiced_at: Mapped[int] = mapped_column(BigInteger, default=now)
    __table_args__ = (CheckConstraint("practice_count >= 0 AND practice_count <= 100000", name="pathway_practice_count"),)


class PathwayPlan(Base):
    __tablename__ = "pathway_plans"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    app: Mapped[str] = mapped_column(String(10), primary_key=True)
    node_ids: Mapped[list[str]] = mapped_column(JSON)
    updated_at: Mapped[int] = mapped_column(BigInteger, default=now)


class PathwayEvidence(Base):
    __tablename__ = "pathway_evidence"
    work_id: Mapped[str] = mapped_column(ForeignKey("works.id"), primary_key=True)
    node_id: Mapped[str] = mapped_column(String(100), index=True)
    app: Mapped[str] = mapped_column(String(10))
    content_hash: Mapped[str] = mapped_column(String(64))


class PathwayGraphRecord(Base):
    """Current public content projection; older immutable CEG claims remain in CEG."""
    __tablename__ = "pathway_graph_records"
    node_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    record_hash: Mapped[str] = mapped_column(String(64))
    claim_id: Mapped[str] = mapped_column(String(150))
    claim_version: Mapped[dict[str, Any]] = mapped_column(JSON)
    synced_at: Mapped[int] = mapped_column(BigInteger, default=now)
