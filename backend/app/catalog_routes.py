"""Public curriculum reference endpoints; no account or wallet required."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.curriculum import DEFAULT_RELEASE, coverage
from app.db import get_db
from app.models import (
    CatalogCourse,
    CurriculumGraphRecord,
    CurriculumJurisdiction,
    CurriculumRelease,
)
from app.services import get_or_404, require

router = APIRouter(prefix="/v1/catalog", tags=["Public curriculum"])
DB = Annotated[Session, Depends(get_db, scope="function")]


def course_view(course: CatalogCourse):
    return {"id": course.id, "release_id": course.release_id, "code": course.code, "title": course.title,
            "description": course.description, "subject_code": course.subject_code, "subject": course.subject_title,
            "grade_min": course.grade_min, "grade_max": course.grade_max, "grade_basis": course.grade_basis,
            "source_row": course.source_row, "record_hash": course.record_hash,
            "reference_only": True, "school_offering_verified": False, "reward_eligible": False}


@router.get("/coverage")
def catalog_coverage(db: DB, release: str = DEFAULT_RELEASE):
    get_or_404(db, CurriculumRelease, release)
    return coverage(db, release)


@router.get("/subjects")
def subjects(db: DB, release: str = DEFAULT_RELEASE):
    get_or_404(db, CurriculumRelease, release)
    query = select(CatalogCourse.subject_code, CatalogCourse.subject_title, func.count()).where(CatalogCourse.release_id == release).group_by(CatalogCourse.subject_code, CatalogCourse.subject_title).order_by(CatalogCourse.subject_code)
    return {"release_id": release, "items": [{"code": code, "title": title, "courses": count} for code, title, count in db.execute(query)]}


@router.get("/courses")
def courses(request: Request, db: DB, q: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
            subject: Annotated[str | None, Query(pattern=r"^[0-9]{2}$")] = None,
            grade: Annotated[int | None, Query(ge=0, le=12)] = None,
            limit: Annotated[int, Query(ge=1, le=100)] = 25,
            offset: Annotated[int, Query(ge=0, le=100000)] = 0,
            release: str = DEFAULT_RELEASE):
    # Preserve JSON for API clients while making existing browser bookmarks useful.
    if "text/html" in request.headers.get("accept", "") and "application/json" not in request.headers.get("accept", ""):
        query = str(request.query_params)
        return RedirectResponse("/catalog/" + ("?" + query if query else ""), status_code=307)
    get_or_404(db, CurriculumRelease, release)
    conditions = [CatalogCourse.release_id == release]
    if q:
        query = q.strip()
        require(bool(query), "invalid_query", "Search text cannot be blank", 422)
        conditions.append(or_(CatalogCourse.code == query, CatalogCourse.title.icontains(query, autoescape=True), CatalogCourse.description.icontains(query, autoescape=True)))
    if subject:
        conditions.append(CatalogCourse.subject_code == subject)
    if grade is not None:
        conditions.extend([CatalogCourse.grade_min <= grade, CatalogCourse.grade_max >= grade])
    total = db.scalar(select(func.count()).select_from(CatalogCourse).where(*conditions))
    items = db.scalars(select(CatalogCourse).where(*conditions).order_by(CatalogCourse.code).limit(limit).offset(offset))
    return {"release_id": release, "total": total, "limit": limit, "offset": offset,
            "grade_filter_scope": "explicit_source_title_only" if grade is not None else None,
            "items": [course_view(course) for course in items]}


@router.get("/courses/{code}")
def course(code: str, db: DB, release: str = DEFAULT_RELEASE):
    value = get_or_404(db, CatalogCourse, f"{release}:{code}")
    source = get_or_404(db, CurriculumRelease, release)
    graph = db.get(CurriculumGraphRecord, value.id)
    return {**course_view(value), "source": {"publisher": source.publisher, "version": source.version,
            "url": source.source_url, "page": source.source_page, "sha256": source.source_sha256, "retrieved_at": source.retrieved_at},
            "ceg": {"claim_id": graph.claim_id, "version": graph.version, "record_sha256": graph.record_sha256} if graph else None,
            "state_alignment": "not_mapped", "classification_scope": "Prior-to-secondary and secondary course classification; local schools determine their offerings."}


@router.get("/courses/{code}/graph")
def course_graph(code: str, db: DB, release: str = DEFAULT_RELEASE):
    get_or_404(db, CatalogCourse, f"{release}:{code}")
    graph = get_or_404(db, CurriculumGraphRecord, f"{release}:{code}")
    return {"claim_id": graph.claim_id, "version": graph.version, "record": graph.reference,
            "record_sha256": graph.record_sha256, "synced_at": graph.synced_at,
            "scientific_approval": "not_assessed", "claim_scope": "source-backed_course_classification"}


@router.get("/states")
def states(db: DB):
    items = list(db.scalars(select(CurriculumJurisdiction).order_by(CurriculumJurisdiction.name)))
    return {"total": len(items), "alignment_status": "not_mapped", "items": [state.details for state in items]}


@router.get("/states/{code}")
def state(code: str, db: DB):
    value = get_or_404(db, CurriculumJurisdiction, code.upper())
    return {**value.details, "course_offerings_verified": False,
            "note": "This links the state's official standards directory. Course-by-course alignment and local school offerings have not been imported."}
