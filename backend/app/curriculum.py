"""Offline, repeatable public-reference imports. No rewards or learner data."""
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import DomainError
from app.models import (
    CatalogCourse,
    CurriculumGraphRecord,
    CurriculumJurisdiction,
    CurriculumRelease,
)
from app.services import digest

DEFAULT_RELEASE = "nces-sced-13.0"
JURISDICTIONS = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split())


def _require(value, message):
    if not value:
        raise DomainError(422, "invalid_curriculum", message)


def _url(value):
    parsed = urlparse(value)
    _require(parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username and not parsed.password, "Source references require public HTTPS URLs")


def load_bundle(directory: Path):
    """Read a local operator-selected release; never fetch client-supplied URLs."""
    manifest = json.loads((directory / "manifest.json").read_text())
    course_bytes = (directory / "courses.json").read_bytes()
    _require(hashlib.sha256(course_bytes).hexdigest() == manifest["normalized_sha256"], "Normalized course file hash does not match manifest")
    rows = json.loads(course_bytes)
    states = json.loads((directory / "states.json").read_text())
    _require(manifest["schema_version"] == 1 and isinstance(rows, list), "Unsupported curriculum bundle")
    _require(len(rows) == manifest["course_count"], "Course count does not match manifest")
    _require(bool(re.fullmatch(r"[a-z0-9.-]{1,100}", manifest["id"])), "Invalid release identity")
    _require(bool(re.fullmatch(r"[0-9a-f]{64}", manifest["source_sha256"])), "Missing source checksum")
    _url(manifest["source_url"])
    _url(manifest["source_page"])
    codes = set()
    for row in rows:
        _require(bool(re.fullmatch(r"[0-9]{5}", row["code"])) and row["code"] not in codes, "Duplicate or invalid course code")
        codes.add(row["code"])
        _require(row["subject_area_code"] == row["code"][:2], "Subject area does not match course code")
        _require(row["version"] == manifest["version"] and row["source_url"] == manifest["source_url"], "Course source/version differs from release")
        _require(isinstance(row["title"], str) and 1 <= len(row["title"]) <= 500, "Invalid course title")
        _require(isinstance(row["description"], str) and 1 <= len(row["description"]) <= 20000, "Invalid description")
        _require(type(row["source_row"]) is int and row["source_row"] > 0, "Source row is required")
        minimum, maximum = row.get("grade_min"), row.get("grade_max")
        _require((minimum is None and maximum is None) or (type(minimum) is int and type(maximum) is int and -1 <= minimum <= maximum <= 12), "Invalid explicit grade range")
    _require(len({r["subject_area_code"] for r in rows}) == manifest["subject_count"], "Subject count differs from manifest")
    jurisdictions = states["jurisdictions"]
    _require(len(jurisdictions) == 51 and {s["code"] for s in jurisdictions} == JURISDICTIONS, "State directory must contain all 50 states and DC exactly once")
    for state in jurisdictions:
        _url(state["official_url"])
        _url(state["standards_url"])
        _require(state["alignment_status"] == "not_mapped" and state["coverage_kind"] == "official_standards_directory", "Directory links must not assert course alignment or school offerings")
    return manifest, rows, jurisdictions


def import_catalog(db: Session, directory: Path) -> dict:
    manifest, rows, states = load_bundle(directory)
    release = db.get(CurriculumRelease, manifest["id"])
    if release is not None:
        _require(release.details == manifest, "Existing release differs; import a new version instead of overwriting history")
    else:
        release = CurriculumRelease(**{key: manifest[key] for key in ("id", "title", "version", "publisher", "source_url", "source_page", "source_sha256", "normalized_sha256", "retrieved_at")}, details=manifest)
        db.add(release)
        db.flush()
    stored = {item.code: item for item in db.scalars(select(CatalogCourse).where(CatalogCourse.release_id == release.id))}
    _require(set(stored).issubset({row["code"] for row in rows}), "Database has unexpected records in this immutable release")
    created = 0
    for row in rows:
        record_hash = digest(row)
        if row["code"] in stored:
            _require(stored[row["code"]].record_hash == record_hash and stored[row["code"]].source_record == row, "Existing course differs from its pinned source")
            continue
        db.add(CatalogCourse(id=f"{release.id}:{row['code']}", release_id=release.id, code=row["code"], title=row["title"], description=row["description"], subject_code=row["subject_area_code"], subject_title=row["subject_area_title"], grade_min=row.get("grade_min"), grade_max=row.get("grade_max"), grade_basis=row.get("grade_basis", "not_specified"), source_row=row["source_row"], record_hash=record_hash, source_record=row))
        created += 1
    for row in states:
        existing = db.get(CurriculumJurisdiction, row["code"])
        values = {key: row[key] for key in ("code", "name", "agency", "official_url", "standards_url", "source_status", "coverage_kind", "alignment_status", "retrieved_at")}
        if existing:
            # Directory link metadata is refreshable; release/course history is not.
            for key, value in values.items():
                setattr(existing, key, value)
            existing.details = row
        else:
            db.add(CurriculumJurisdiction(**values, details=row))
    db.flush()
    return {"release_id": release.id, "courses_created": created, "courses_total": len(rows), "subject_areas": manifest["subject_count"], "jurisdictions": len(states), "reward_credits_issued": 0, "school_offerings_verified": False}


def sync_graph(db: Session, graph_database: Path, release_id: str = DEFAULT_RELEASE) -> dict:
    from app.curriculum_graph import sync_catalog_to_ceg

    release = db.get(CurriculumRelease, release_id)
    _require(release is not None, "Import the catalog before syncing CEG")
    courses = list(db.scalars(select(CatalogCourse).where(CatalogCourse.release_id == release_id).order_by(CatalogCourse.code)))
    source = {"id": release.id, "version": release.version, "url": release.source_url, "sha256": release.source_sha256, "title": release.title, "publisher": release.publisher}
    # CEG and SQL are separate transactions. CEG IDs are deterministic and the
    # exporter is resumable; SQL links publish only after the complete sync.
    report = sync_catalog_to_ceg([course.source_record for course in courses], graph_database, source=source)
    for course in courses:
        item = report["courses"][course.code]
        record = db.get(CurriculumGraphRecord, course.id)
        values = {key: item[key] for key in ("claim_id", "version", "reference", "record_sha256")}
        _require(digest(values["reference"]) == values["record_sha256"], "Graph projection digest is invalid")
        if record:
            _require(record.claim_id == item["claim_id"] and record.record_sha256 == item["record_sha256"], "Existing CEG reference differs from pinned graph")
        else:
            db.add(CurriculumGraphRecord(course_id=course.id, **values))
    db.flush()
    return {key: value for key, value in report.items() if key not in {"courses", "subject_areas"}}


def coverage(db: Session, release_id: str = DEFAULT_RELEASE) -> dict:
    release = db.get(CurriculumRelease, release_id)
    _require(release is not None, "Curriculum release has not been imported")
    total = db.scalar(select(func.count()).select_from(CatalogCourse).where(CatalogCourse.release_id == release_id))
    synced = db.scalar(select(func.count()).select_from(CurriculumGraphRecord).join(CatalogCourse).where(CatalogCourse.release_id == release_id))
    return {"release_id": release_id, "version": release.version, "courses": total, "ceg_course_references": synced,
            "jurisdictions": db.scalar(select(func.count()).select_from(CurriculumJurisdiction)),
            "coverage_kind": "national_course_classification", "state_course_alignment": "not_mapped",
            "school_offerings_verified": False, "complete_lesson_content": False,
            "grade_note": "K is 0. Grades are supplied only when explicit in a source title; unspecified placement is not inferred.",
            "source": release.details}
