"""Original quant mentoring content, transparent practice checks and planning."""
import copy
import json
import math
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MentorLesson, MentorTrack
from app.services import digest, require

TRACKS = ("statistics", "cfa", "cqf")
ANSWER_FIELDS = {"answer", "absolute_tolerance", "correct_choice_id", "model_answer", "explanation", "remediation"}


def _is_finite_number(value) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        # JSON integers can exceed the range accepted by floating-point grading.
        return False


def validate_tracks(tracks: list[dict]) -> list[dict]:
    require({track["id"] for track in tracks} == set(TRACKS) and len(tracks) == 3, "invalid_curriculum", "Statistics, CFA and CQF tracks are required", 422)
    lessons, knowledge_points, questions = {}, set(), set()
    for track in tracks:
        require(track.get("version") and track.get("scope") and track.get("description"), "invalid_curriculum", "Tracks need version, description and scope", 422)
        sources = {source["id"] for source in track["source_references"]}
        require(len(sources) == len(track["source_references"]) and bool(sources), "invalid_curriculum", "Distinct source references required", 422)
        for source in track["source_references"]:
            parsed = urlparse(source["url"])
            require(parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username, "invalid_curriculum", "References must use public HTTPS URLs", 422)
        sequences = set()
        for lesson in track["lessons"]:
            require(lesson["id"] not in lessons and lesson["order"] not in sequences, "invalid_curriculum", "Lesson IDs and sequence positions must be unique", 422)
            lessons[lesson["id"]] = lesson
            sequences.add(lesson["order"])
            require(set(lesson["source_ids"]).issubset(sources) and bool(lesson["source_ids"]), "invalid_curriculum", "Unknown lesson source", 422)
            require(lesson["estimated_minutes"] > 0 and lesson["objectives"] and lesson["mentor_prompt"], "invalid_curriculum", "Lesson objectives, time and mentor task required", 422)
            require(lesson["worked_example"]["steps"] and lesson["worked_example"]["interpretation"], "invalid_curriculum", "Worked examples need steps and interpretation", 422)
            points = {point["id"] for point in lesson["knowledge_points"]}
            require(len(points) == len(lesson["knowledge_points"]) and not points.intersection(knowledge_points), "invalid_curriculum", "Knowledge-point IDs must be unique", 422)
            knowledge_points.update(points)
            for point in lesson["knowledge_points"]:
                require(all(point.get(key) for key in ("title", "explanation", "assumptions", "common_mistake", "check_yourself")), "invalid_curriculum", "Every knowledge point needs an explanation, assumptions and misconception check", 422)
            assessed = set()
            for question in lesson["questions"]:
                require(question["id"] not in questions, "invalid_curriculum", "Question IDs must be unique", 422)
                questions.add(question["id"])
                covered = set(question["knowledge_point_ids"])
                require(covered and covered.issubset(points), "invalid_curriculum", "Question links to an unknown knowledge point", 422)
                assessed.update(covered)
                require(all(question.get(key) for key in ("prompt", "hint", "explanation", "remediation")), "invalid_curriculum", "Questions need prompts, hints, worked feedback and remediation", 422)
                if question["type"] == "numeric":
                    answer, tolerance = question["answer"], question["absolute_tolerance"]
                    require(_is_finite_number(answer) and _is_finite_number(tolerance) and tolerance >= 0, "invalid_curriculum", "Numeric answers/tolerances must be finite", 422)
                elif question["type"] == "multiple_choice":
                    choices = {choice["id"] for choice in question["choices"]}
                    require(len(choices) == len(question["choices"]) >= 2 and question["correct_choice_id"] in choices, "invalid_curriculum", "Invalid choice answer", 422)
                else:
                    require(question["type"] == "short_response" and question["rubric"] and question["model_answer"] and all(type(item["points"]) is int and item["points"] > 0 for item in question["rubric"]), "invalid_curriculum", "Written questions need a model answer and explicit scoring rubric", 422)
            require(assessed == points, "invalid_curriculum", "Every knowledge point must be tested", 422)
            require(lesson["review_schedule_days"] == [1, 7, 21], "invalid_curriculum", "Review schedule must be 1, 7 and 21 days", 422)
    # Verify every prerequisite resolves and the entire cross-track plan is acyclic.
    ordered, pending = [], dict(lessons)
    while pending:
        available = sorted((lesson for lesson in pending.values() if set(lesson["prerequisites"]).issubset({item["id"] for item in ordered})), key=lambda lesson: (lesson["id"].split("-")[0] != "stats", lesson["order"], lesson["id"]))
        require(bool(available), "invalid_curriculum", "Missing prerequisite or cyclic learning sequence", 422)
        for lesson in available:
            ordered.append(lesson)
            del pending[lesson["id"]]
    return ordered


def import_mentoring(db: Session, directory: Path) -> dict:
    tracks = [json.loads((directory / f"{track}.json").read_text()) for track in TRACKS]
    ordered = validate_tracks(tracks)
    created = 0
    for track in tracks:
        content_hash = digest(track)
        stored = db.get(MentorTrack, track["id"])
        require(stored is None or stored.content_hash == content_hash, "immutable_curriculum", "Published track differs; use a versioned migration for content changes")
        if stored is None:
            db.add(MentorTrack(**{key: track[key] for key in ("id", "version", "title", "description", "scope", "source_references")}, content_hash=content_hash))
            db.flush()
        for lesson in track["lessons"]:
            stored_lesson = db.get(MentorLesson, lesson["id"])
            content_hash = digest(lesson)
            require(stored_lesson is None or stored_lesson.content_hash == content_hash, "immutable_curriculum", "Published lesson differs from imported version")
            if stored_lesson is None:
                db.add(MentorLesson(id=lesson["id"], track_id=track["id"], sequence=lesson["order"], title=lesson["title"], prerequisites=lesson["prerequisites"], body=lesson, content_hash=content_hash))
                created += 1
    db.flush()
    return {"tracks": len(tracks), "lessons_created": created, "lessons": len(ordered), "knowledge_points": sum(len(lesson["knowledge_points"]) for lesson in ordered), "questions": sum(len(lesson["questions"]) for lesson in ordered), "reward_credits_issued": 0}


def lesson_public(lesson: MentorLesson) -> dict:
    body = copy.deepcopy(lesson.body)
    body["questions"] = [{key: value for key, value in question.items() if key not in ANSWER_FIELDS} for question in body["questions"]]
    return {**body, "track_id": lesson.track_id, "content_hash": lesson.content_hash,
            "assessment_scope": "Formative practice; written answers require mentor or learner rubric review. No credential or credit is awarded."}


def assess(lesson: MentorLesson, answers: dict, expected_hash: str) -> dict:
    require(expected_hash == lesson.content_hash, "stale_lesson", "Reload the current lesson before submitting answers")
    question_ids = {question["id"] for question in lesson.body["questions"]}
    require(set(answers) == question_ids, "invalid_answers", "Submit one answer for every question and no unknown question IDs", 422)
    feedback, correct, graded = [], 0, 0
    for question in lesson.body["questions"]:
        answer = answers[question["id"]]
        base = {key: question[key] for key in ("id", "type", "knowledge_point_ids", "explanation", "remediation")}
        if question["type"] == "numeric":
            require(_is_finite_number(answer), "invalid_answer", "Numeric answers must be finite numbers in the requested unit", 422)
            passed = abs(answer - question["answer"]) <= question["absolute_tolerance"]
            graded += 1
            correct += int(passed)
            base.update(correct=passed, expected_answer=question["answer"], absolute_tolerance=question["absolute_tolerance"], unit=question["unit"])
        elif question["type"] == "multiple_choice":
            require(type(answer) is str and answer in {choice["id"] for choice in question["choices"]}, "invalid_answer", "Choose one listed choice ID", 422)
            passed = answer == question["correct_choice_id"]
            graded += 1
            correct += int(passed)
            base.update(correct=passed, correct_choice_id=question["correct_choice_id"])
        else:
            require(type(answer) is str and 20 <= len(answer.strip()) <= 10000, "invalid_answer", "Written answers must contain 20–10,000 characters", 422)
            base.update(correct=None, status="needs_rubric_review", rubric=question["rubric"], model_answer=question["model_answer"])
        feedback.append(base)
    return {"lesson_id": lesson.id, "content_hash": lesson.content_hash, "automated_correct": correct,
            "automated_total": graded, "automated_score_percent": round(100 * correct / graded) if graded else None,
            "status": "ready_for_mentor_review" if graded and correct == graded else "review_and_retry",
            "feedback": feedback, "review_schedule_days": lesson.body["review_schedule_days"],
            "reward_credits_issued": 0, "credential_awarded": False}


def learning_plan(db: Session) -> dict:
    track_order = {track_id: index for index, track_id in enumerate(TRACKS)}
    tracks = sorted(db.scalars(select(MentorTrack)), key=lambda track: track_order.get(track.id, len(TRACKS)))
    lessons = list(db.scalars(select(MentorLesson).order_by(MentorLesson.sequence, MentorLesson.id)))
    entries = []
    for track in tracks:
        entries.append({"id": track.id, "title": track.title, "scope": track.scope,
                        "lessons": [{"id": lesson.id, "title": lesson.title, "order": lesson.sequence,
                                     "prerequisites": lesson.prerequisites, "stage": lesson.body["stage"],
                                     "estimated_minutes": lesson.body["estimated_minutes"]} for lesson in lessons if lesson.track_id == track.id]})
    return {"tracks": entries, "study_cycle": ["Recall the prerequisite without notes", "Explain each knowledge point in your own words", "Work the example before revealing its solution", "Attempt each question and inspect the rationale", "Write a transfer argument and review it against the rubric", "Revisit after 1, 7 and 21 days"],
            "pace": "One lesson per study session; allow extra sessions for prerequisites and projects.",
            "coverage": "Independent quant mentoring curriculum; CFA-oriented foundations and CQF-oriented bridges, not the complete official programs or their examination banks."}
