"""Public K–12 guidance and formative checks; no student records or awards."""
import copy
import hashlib
import json
import re
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.catalog_routes import course_view
from app.config import env
from app.curriculum import DEFAULT_RELEASE, JURISDICTIONS
from app.errors import DomainError
from app.mentor import ANSWER_FIELDS, _is_finite_number
from app.models import CatalogCourse, CurriculumJurisdiction
from app.services import require

SUBJECTS = {"math": "Mathematics", "ela": "English language arts", "science": "Science", "social-studies": "Social studies"}
ASSESSMENT_SCOPE = "Original sample checkpoints for practice and conversation. These are not comprehensive grade-level tests, placement decisions, official school assessments or evidence of graduation eligibility. Written responses need an adult or teacher rubric review."
PLAN_SCOPE = "Suggested study arrangement for the selected interests and pace. Confirm course availability, prerequisites, accommodations and graduation requirements with your school. The national catalog is a classification reference, not every district's actual offerings."


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _texts(value, minimum=1):
    return isinstance(value, list) and len(value) >= minimum and all(_text(item) for item in value)


def _valid(condition, message):
    require(condition, "invalid_k12_content", message, 503)


def validate_guidance(bundle: dict) -> None:
    """Reject incomplete or ambiguous publisher content before it reaches readers."""
    _valid(isinstance(bundle, dict), "K–12 guidance must be an object")
    _valid(all(_text(bundle.get(key)) for key in ("version", "title", "scope")), "K–12 content needs a version, title and scope")
    sources = bundle.get("source_references")
    _valid(isinstance(sources, list) and bool(sources), "K–12 sources are required")
    source_ids = set()
    for source in sources:
        _valid(isinstance(source, dict) and all(_text(source.get(key)) for key in ("id", "title", "url")), "Invalid K–12 source reference")
        url = urlparse(source["url"])
        _valid(url.scheme == "https" and bool(url.hostname) and not url.username and not url.password, "K–12 references require public HTTPS URLs")
        _valid(source["id"] not in source_ids, "K–12 source IDs must be unique")
        source_ids.add(source["id"])
    grades = bundle.get("grades")
    _valid(isinstance(grades, list) and len(grades) == 13, "Guidance must cover kindergarten through grade 12")
    _valid(all(isinstance(item, dict) and type(item.get("grade")) is int for item in grades), "Grade values must be integers")
    _valid({item["grade"] for item in grades} == set(range(13)), "Every K–12 grade must occur exactly once")
    for item in grades:
        _valid(all(_text(item.get(key)) for key in ("label", "stage", "summary", "student_goal", "counselor_note")), "Grade guidance is incomplete")
    units = bundle.get("units")
    _valid(isinstance(units, list) and len(units) == 52, "Each grade needs four core-subject guidance units")
    unit_ids, pairs, question_ids = set(), set(), set()
    for unit in units:
        _valid(isinstance(unit, dict) and type(unit.get("grade")) is int and unit["grade"] in range(13) and unit.get("subject") in SUBJECTS, "Invalid guidance unit grade or subject")
        pair = (unit["grade"], unit["subject"])
        _valid(unit.get("id") == f"g{unit['grade']}-{unit['subject']}" and pair not in pairs and unit["id"] not in unit_ids, "Guidance unit IDs and grade/subject pairs must be unique")
        pairs.add(pair)
        unit_ids.add(unit["id"])
        _valid(all(_text(unit.get(key)) for key in ("title", "next_step", "placement_note")), "Guidance units need a title, next step and placement note")
        _valid(_texts(unit.get("focus"), 3) and _texts(unit.get("readiness"), 2) and _texts(unit.get("activities"), 3), "Guidance needs clear focus, readiness and practice activities")
        codes = unit.get("course_codes")
        _valid(_texts(codes) and len(set(codes)) == len(codes) and all(re.fullmatch(r"[0-9]{5}", code) for code in codes), "Guidance course references must be distinct five-digit SCED codes")
        refs = unit.get("source_ids")
        _valid(_texts(refs) and set(refs).issubset(source_ids), "Guidance unit references an unknown source")
        questions = unit.get("questions")
        _valid(isinstance(questions, list) and len(questions) == 3, "Each guidance unit needs three checkpoint questions")
        automatic = written = 0
        for question in questions:
            _valid(isinstance(question, dict) and all(_text(question.get(key)) for key in ("id", "type", "prompt", "hint", "explanation", "remediation")), "Checkpoint question is incomplete")
            _valid(question["id"] not in question_ids, "Checkpoint question IDs must be globally unique")
            question_ids.add(question["id"])
            kind = question["type"]
            if kind == "numeric":
                automatic += 1
                _valid(_is_finite_number(question.get("answer")) and _is_finite_number(question.get("absolute_tolerance")) and question["absolute_tolerance"] >= 0 and _text(question.get("unit")), "Numeric checkpoint needs a finite answer, tolerance and unit")
            elif kind == "multiple_choice":
                automatic += 1
                choices = question.get("choices")
                _valid(isinstance(choices, list) and 2 <= len(choices) <= 8 and all(isinstance(choice, dict) and _text(choice.get("id")) and _text(choice.get("text")) for choice in choices), "Invalid checkpoint choices")
                choices_ids = {choice["id"] for choice in choices}
                _valid(len(choices_ids) == len(choices) and question.get("correct_choice_id") in choices_ids, "Checkpoint choice key is invalid")
            else:
                written += 1
                rubric = question.get("rubric")
                _valid(kind == "short_response" and _text(question.get("model_answer")) and isinstance(rubric, list) and bool(rubric), "Written checkpoints need a model answer and rubric")
                _valid(all(isinstance(item, dict) and _text(item.get("criterion")) and type(item.get("points")) is int and item["points"] > 0 for item in rubric), "Written rubric criteria must have positive integer points")
                _valid(type(question.get("minimum_characters")) is int and 1 <= question["minimum_characters"] <= 20, "Written checkpoint minimum must support the intended age group")
        _valid((automatic, written) == (2, 1), "Each checkpoint needs two automatic questions and one rubric-reviewed response")


@lru_cache(maxsize=8)
def _read_guidance(path: str, modified: int, size: int) -> dict:
    del modified
    _valid(0 < size <= 4 * 1024 * 1024, "Guidance file size is invalid")
    try:
        raw = Path(path).read_bytes()
        bundle = json.loads(raw)
    except (OSError, ValueError) as exc:
        raise DomainError(503, "k12_unavailable", "K–12 guidance could not be loaded; check the installed content bundle") from exc
    try:
        validate_guidance(bundle)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise DomainError(503, "invalid_k12_content", "K–12 guidance has invalid publisher metadata; validate the installed content bundle") from exc
    return {**bundle, "content_hash": hashlib.sha256(raw).hexdigest()}


def load_guidance(directory: Path | None = None) -> dict:
    directory = directory or Path(env("CONTENT_DIRECTORY", "data"))
    path = (directory / "k12" / "guidance.json").resolve()
    try:
        stat = path.stat()
    except OSError as exc:
        raise DomainError(503, "k12_unavailable", "K–12 guidance is not installed; check YOG_UNIVERSE_CONTENT_DIRECTORY") from exc
    # File identity invalidates the process-local cache after a content deployment.
    return _read_guidance(str(path), stat.st_mtime_ns, stat.st_size)


def validate_catalog_links(db: Session, bundle: dict) -> dict[str, CatalogCourse]:
    codes = {code for unit in bundle["units"] for code in unit["course_codes"]}
    rows = {row.code: row for row in db.scalars(select(CatalogCourse).where(CatalogCourse.release_id == DEFAULT_RELEASE, CatalogCourse.code.in_(codes)))}
    require(set(rows) == codes, "catalog_unavailable", "The public course catalog is incomplete or a guidance reference is unavailable; the operator should run make seed and validate the guidance bundle", 503)
    return rows


def _unit_summary(unit: dict, courses: dict[str, CatalogCourse]) -> dict:
    return {key: copy.deepcopy(value) for key, value in unit.items() if key != "questions"} | {
        "courses": [course_view(courses[code]) for code in unit["course_codes"]],
        "previous_unit_id": f"g{unit['grade'] - 1}-{unit['subject']}" if unit["grade"] else None,
        "next_unit_id": f"g{unit['grade'] + 1}-{unit['subject']}" if unit["grade"] < 12 else None,
        "placement_kind": "suggested_guidance_not_official_placement",
    }


def public_map(db: Session, bundle: dict) -> dict:
    validate_catalog_links(db, bundle)
    return {"version": bundle["version"], "content_hash": bundle["content_hash"], "title": bundle["title"], "scope": bundle["scope"],
            "grades": [{**grade, "unit_ids": [f"g{grade['grade']}-{subject}" for subject in SUBJECTS]} for grade in sorted(bundle["grades"], key=lambda item: item["grade"])],
            "subjects": [{"id": key, "title": value} for key, value in SUBJECTS.items()], "source_references": bundle["source_references"],
            "coverage": {"grades": 13, "core_subjects": 4, "guidance_units": len(bundle["units"]), "checkpoint_questions": sum(len(unit["questions"]) for unit in bundle["units"]),
                         "catalog_courses": db.scalar(select(func.count()).select_from(CatalogCourse).where(CatalogCourse.release_id == DEFAULT_RELEASE)),
                         "complete_curriculum": False, "district_offerings_verified": False, "official_standards_alignment": "not_mapped"},
            "assessment_scope": ASSESSMENT_SCOPE}


def public_grade(db: Session, bundle: dict, grade: int) -> dict:
    courses = validate_catalog_links(db, bundle)
    units = []
    for subject in SUBJECTS:
        unit = next(item for item in bundle["units"] if item["grade"] == grade and item["subject"] == subject)
        public = _unit_summary(unit, courses)
        public["questions"] = [{key: copy.deepcopy(value) for key, value in question.items() if key not in ANSWER_FIELDS} for question in unit["questions"]]
        public["source_references"] = [source for source in bundle["source_references"] if source["id"] in unit["source_ids"]]
        units.append(public)
    return {"version": bundle["version"], "content_hash": bundle["content_hash"], "grade": next(item for item in bundle["grades"] if item["grade"] == grade),
            "units": units, "source_references": bundle["source_references"], "scope": bundle["scope"], "assessment_scope": ASSESSMENT_SCOPE}


def check_unit(bundle: dict, unit_id: str, answers: dict, expected_hash: str) -> dict:
    require(expected_hash == bundle["content_hash"], "stale_guidance", "Reload the current guidance before checking answers")
    unit = next((item for item in bundle["units"] if item["id"] == unit_id), None)
    require(unit is not None, "not_found", "Guidance unit was not found", 404)
    require(set(answers) == {question["id"] for question in unit["questions"]}, "invalid_answers", "Answer every checkpoint question exactly once using its question ID", 422)
    feedback, correct, total = [], 0, 0
    for question in unit["questions"]:
        answer = answers[question["id"]]
        item = {key: question[key] for key in ("id", "type", "explanation", "remediation")}
        if question["type"] == "numeric":
            require(_is_finite_number(answer), "invalid_answer", "Numeric answers must be finite numbers in the requested unit", 422)
            passed = abs(answer - question["answer"]) <= question["absolute_tolerance"]
            total += 1
            correct += int(passed)
            item.update(correct=passed, expected_answer=question["answer"], absolute_tolerance=question["absolute_tolerance"], unit=question["unit"])
        elif question["type"] == "multiple_choice":
            require(type(answer) is str and answer in {choice["id"] for choice in question["choices"]}, "invalid_answer", "Choose one listed answer ID", 422)
            passed = answer == question["correct_choice_id"]
            total += 1
            correct += int(passed)
            item.update(correct=passed, correct_choice_id=question["correct_choice_id"])
        else:
            minimum = question["minimum_characters"]
            require(type(answer) is str and minimum <= len(answer.strip()) <= 10000, "invalid_answer", f"Record a response of {minimum}–10,000 characters; an adult may transcribe a younger learner's explanation", 422)
            item.update(correct=None, status="needs_rubric_review", rubric=question["rubric"], model_answer=question["model_answer"])
        feedback.append(item)
    return {"unit_id": unit_id, "content_hash": bundle["content_hash"], "automated_correct": correct, "automated_total": total,
            "automated_score_percent": round(correct * 100 / total), "status": "ready_for_rubric_review" if correct == total else "review_and_retry",
            "feedback": feedback, "review_schedule_days": [1, 7, 21], "assessment_scope": ASSESSMENT_SCOPE,
            "reward_credits_issued": 0, "credential_awarded": False, "responses_saved": False}


def study_plan(db: Session, bundle: dict, config: dict) -> dict:
    require(config.get("content_hash") in (None, bundle["content_hash"]), "stale_guidance", "Reload the current guidance before planning")
    state_code = config.get("state")
    state = None
    if state_code:
        require(state_code in JURISDICTIONS, "invalid_state", "Select a U.S. state or the District of Columbia", 422)
        record = db.get(CurriculumJurisdiction, state_code)
        require(record is not None, "catalog_unavailable", "The state reference directory has not been imported; the operator should run make seed", 503)
        state = {**record.details, "course_offerings_verified": False, "graduation_requirements_verified": False}
    courses = validate_catalog_links(db, bundle)
    units = [next(item for item in bundle["units"] if item["grade"] == config["grade"] and item["subject"] == subject) for subject in config["subjects"]]
    beginning = config["start_date"]
    if isinstance(beginning, str):
        beginning = date.fromisoformat(beginning)
    weeks, seen, encounters = [], set(), {unit["id"]: 0 for unit in units}
    for index in range(config["weeks"]):
        week_start = beginning + timedelta(days=index * 7)
        sessions, assessments, practiced = [], [], []
        for day in range(config["days_per_week"]):
            unit = units[(index * config["days_per_week"] + day) % len(units)]
            session_date = week_start + timedelta(days=day)
            activity_index = encounters[unit["id"]] % len(unit["activities"])
            sessions.append({"date": session_date.isoformat(), "weekday": session_date.strftime("%A"), "unit_id": unit["id"], "subject": unit["subject"],
                             "title": unit["title"], "minutes": config["minutes_per_day"], "activity": unit["activities"][activity_index], "focus": unit["focus"][activity_index % len(unit["focus"])]})
            encounters[unit["id"]] += 1
            if unit["id"] not in practiced:
                practiced.append(unit["id"])
            if unit["id"] not in seen:
                assessments.append({"kind": "diagnostic", "date": session_date.isoformat(), "unit_ids": [unit["id"]],
                                    "instructions": "Before guided practice, try the sample checkpoint to notice what feels familiar. An adult may read or record responses; this does not place you in a grade."})
                seen.add(unit["id"])
        final = index + 1 == config["weeks"]
        cumulative = (index + 1) % 4 == 0
        kind = "final_review" if final else "cumulative_review" if cumulative else "weekly_check"
        assessments.append({"kind": kind, "date": sessions[-1]["date"], "unit_ids": [unit["id"] for unit in units if unit["id"] in seen] if final or cumulative else practiced,
                            "instructions": "Use part of the study session to revisit the sample checkpoint, explain corrections, and ask an adult or teacher for a fresh example or transfer task. Repeated answers alone do not establish mastery."})
        weeks.append({"number": index + 1, "start_date": week_start.isoformat(), "end_date": (week_start + timedelta(days=6)).isoformat(),
                      "weekly_goal": "Explain the selected ideas, practice them, and discuss evidence of understanding before choosing the next step.",
                      "study_minutes": config["minutes_per_day"] * config["days_per_week"], "sessions": sessions, "assessments": assessments})
    clean_config = {key: value for key, value in config.items() if key != "content_hash"}
    clean_config["start_date"] = beginning.isoformat()
    return {"version": bundle["version"], "content_hash": bundle["content_hash"], "configuration": clean_config,
            "grade": next(item for item in bundle["grades"] if item["grade"] == config["grade"]), "state": state,
            "units": [_unit_summary(unit, courses) for unit in units], "weeks": weeks, "review_schedule_days": [1, 7, 21],
            "scope": PLAN_SCOPE, "assessment_scope": ASSESSMENT_SCOPE, "responses_saved": False,
            "pacing_note": "Study days start on your selected date and occupy the first selected number of days each week. Checkpoints use part of those sessions. Activities and questions repeat for retrieval practice; ask for new examples as understanding grows."}
