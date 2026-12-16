"""Deterministic Socratic practice: staged probes, explicit study, no credentials."""
import copy
import hashlib
import json
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from app.config import env
from app.errors import DomainError
from app.k12 import _text, _texts
from app.mentor import _is_finite_number
from app.services import require

CHECK_KINDS = {"diagnostic", "application", "reasoning", "recall", "edge_case", "teach_back", "final"}
PUBLIC_QUESTION_FIELDS = {"id", "skill_id", "check_kind", "difficulty", "independent_group", "type", "prompt", "choices", "unit", "minimum_characters"}
MAX_BANK_BYTES = 4 * 1024 * 1024
PRACTICE_SCOPE = "Original guided practice. Automatic checks verify numeric or selected answers only; reasoning and teach-back responses require human rubric review. Local progress is provisional, not an interview result, professional qualification, verified mastery or reward entitlement."
PHASES = [
    {"id": "diagnose", "title": "Try before studying", "description": "Attempt four starting questions to identify ideas to revisit. A guess or revealed answer is not evidence of independent understanding."},
    {"id": "reason", "title": "Explain one idea", "description": "Work one question at a time. An incorrect automatic answer receives progressively narrower questions before a worked solution."},
    {"id": "study", "title": "Study the gap", "description": "Open the concept notes or solution deliberately, then try a different question without looking back."},
    {"id": "revisit", "title": "Recall and transfer", "description": "Return after a delay, use an independent example, and ask a person to review your reasoning or teach-back."},
    {"id": "integrate", "title": "Defend the whole argument", "description": "Use the integrative prompt and its rubric for a human-reviewed discussion. The software cannot certify the argument."},
]
LEVELS = [
    {"level": 0, "title": "Not assessed", "criteria": "No independent practice evidence has been recorded."},
    {"level": 1, "title": "Exploring", "criteria": "A diagnostic or guided attempt has identified an idea to study."},
    {"level": 2, "title": "Foundation practice", "criteria": "At least two independent checks, including unprompted recall, support foundation practice. Revealed answers and assisted retries do not count."},
    {"level": 3, "title": "Application practice", "criteria": "At least two independent checks, including unprompted recall, support application practice. Assumptions and written reasoning still need human review."},
    {"level": 4, "title": "Recall and explanation", "criteria": "At least two independent checks include unprompted recall after any study delay, and a person has reviewed the written reasoning against its rubric."},
    {"level": 5, "title": "Transfer and teach-back", "criteria": "At least two independent checks include unprompted recall, with human rubric review of reasoning, an edge case and teach-back. This remains a local practice indicator."},
]


def _valid(condition, message):
    require(condition, "invalid_socratic_content", message, 503)


def validate_bank(bank: dict) -> None:
    _valid(isinstance(bank, dict) and bank.get("id") == "options-volatility", "Unknown Socratic bank")
    _valid(all(_text(bank.get(key)) for key in ("version", "title", "scope")), "Socratic bank metadata is incomplete")
    sources = bank.get("source_references")
    _valid(isinstance(sources, list) and bool(sources), "Socratic source references are required")
    source_ids = set()
    for source in sources:
        _valid(isinstance(source, dict) and all(_text(source.get(key)) for key in ("id", "title", "url")), "Invalid source reference")
        url = urlparse(source["url"])
        _valid(url.scheme == "https" and bool(url.hostname) and not url.username and not url.password, "Sources must use public HTTPS URLs")
        _valid(source["id"] not in source_ids, "Source IDs must be unique")
        source_ids.add(source["id"])
    skills, questions = bank.get("skills"), bank.get("questions")
    _valid(isinstance(skills, list) and len(skills) == 8 and isinstance(questions, list) and len(questions) == 57, "The bank requires eight skills and 57 original questions")
    _valid(all(isinstance(skill, dict) and _text(skill.get("id")) for skill in skills), "Invalid skill record")
    skill_ids = {skill["id"] for skill in skills}
    _valid(skill_ids == {f"ov-{number:02d}" for number in range(1, 9)}, "Skill IDs must cover ov-01 through ov-08 exactly once")
    _valid(all(type(skill.get("order")) is int for skill in skills) and {skill["order"] for skill in skills} == set(range(1, 9)), "Skill order must be complete and unique")
    linked = set()
    for skill in skills:
        _valid(all(_text(skill.get(key)) for key in ("title", "description")), "Each skill needs a title and description")
        prerequisites = skill.get("prerequisites")
        _valid(_texts(prerequisites, minimum=0) and all(item in skill_ids for item in prerequisites) and len(prerequisites) == len(set(prerequisites)), "Unknown or duplicated prerequisite")
        refs = skill.get("source_ids")
        _valid(_texts(refs) and set(refs).issubset(source_ids), "Skill references an unknown source")
        concepts = skill.get("concepts")
        _valid(isinstance(concepts, list) and bool(concepts), "Skills need concept explanations")
        for concept in concepts:
            _valid(isinstance(concept, dict) and all(_text(concept.get(key)) for key in ("title", "explanation", "common_mistake")) and isinstance(concept.get("formula"), str) and _texts(concept.get("assumptions")), "Concept explanation, assumptions and misconception are required")
        example = skill.get("worked_example")
        _valid(isinstance(example, dict) and all(_text(example.get(key)) for key in ("prompt", "answer", "interpretation")) and _texts(example.get("steps")), "A worked example needs steps, result and interpretation")
        ids = skill.get("question_ids")
        _valid(_texts(ids) and len(ids) == len(set(ids)) == 7 and not linked.intersection(ids), "Each skill needs seven distinct question references")
        _valid(set(ids) == {f"{skill['id']}-q{number}" for number in range(1, 8)}, "Skill question IDs must use the published q1 through q7 routes")
        linked.update(ids)
    done, pending = set(), {skill["id"]: skill for skill in skills}
    while pending:
        available = [key for key, skill in pending.items() if set(skill["prerequisites"]).issubset(done)]
        _valid(bool(available), "Skill prerequisites contain a cycle")
        for key in available:
            done.add(key)
            del pending[key]
    question_ids = set()
    for question in questions:
        _valid(isinstance(question, dict) and all(_text(question.get(key)) for key in ("id", "skill_id", "check_kind", "independent_group", "type", "prompt", "explanation", "remediation", "retest_question_id")), "Question metadata is incomplete")
        _valid(question["id"] not in question_ids and question["skill_id"] in skill_ids, "Question IDs must be unique and reference a known skill")
        question_ids.add(question["id"])
        _valid(question["check_kind"] in CHECK_KINDS and type(question.get("difficulty")) is int and 1 <= question["difficulty"] <= 5, "Invalid question kind or difficulty")
        _valid(_texts(question.get("narrower_probes")) and len(question["narrower_probes"]) == 2, "Each question needs two narrower probes")
        kind = question["type"]
        if kind == "numeric":
            _valid(_is_finite_number(question.get("answer")) and _is_finite_number(question.get("absolute_tolerance")) and question["absolute_tolerance"] >= 0 and _text(question.get("unit")), "Numeric questions need finite keys, tolerances and units")
        elif kind == "multiple_choice":
            choices = question.get("choices")
            _valid(isinstance(choices, list) and 2 <= len(choices) <= 8 and all(isinstance(choice, dict) and _text(choice.get("id")) and _text(choice.get("text")) for choice in choices), "Invalid multiple-choice options")
            ids = {choice["id"] for choice in choices}
            _valid(len(ids) == len(choices) and _text(question.get("correct_choice_id")) and question["correct_choice_id"] in ids, "Invalid multiple-choice key")
        else:
            rubric = question.get("rubric")
            _valid(kind == "short_response" and _text(question.get("model_answer")) and question.get("minimum_characters") == 20 and isinstance(rubric, list) and bool(rubric), "Written questions require a rubric, model answer and 20-character minimum")
            _valid(all(isinstance(item, dict) and _text(item.get("criterion")) and type(item.get("points")) is int and item["points"] > 0 for item in rubric), "Written rubric criteria require positive integer points")
    capstone = bank.get("integrative_question_id")
    _valid(capstone == "ov-capstone" and question_ids == linked | {capstone}, "All questions must belong to their skill or the integrative prompt")
    by_id = {question["id"]: question for question in questions}
    for skill in skills:
        _valid(all(by_id[key]["skill_id"] == skill["id"] for key in skill["question_ids"]), "Question belongs to a different skill")
        _valid({by_id[key]["check_kind"] for key in skill["question_ids"]} == CHECK_KINDS, "Every skill needs all seven practice kinds")
    for question in questions:
        other = question["retest_question_id"]
        _valid(other in by_id and other != question["id"], "Retest must reference a different existing question")
        _valid(by_id[other]["skill_id"] == question["skill_id"], "Retests must revisit the same skill")
    diagnostic = bank.get("diagnostic_question_ids")
    _valid(_texts(diagnostic) and len(diagnostic) == len(set(diagnostic)) == 4 and set(diagnostic).issubset(question_ids), "Four distinct diagnostic questions are required")
    _valid(len({by_id[key]["skill_id"] for key in diagnostic}) == 4 and all(by_id[key]["check_kind"] == "diagnostic" for key in diagnostic), "Diagnostic questions must sample four skills")
    _valid(by_id[capstone]["type"] == "short_response" and by_id[capstone]["check_kind"] == "final", "The integrative prompt requires a written final assessment")


@lru_cache(maxsize=8)
def _read_bank(path: str, modified: int, size: int) -> dict:
    del modified
    _valid(0 < size <= MAX_BANK_BYTES, "Socratic bank size is invalid")
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(MAX_BANK_BYTES + 1)
        _valid(0 < len(raw) <= MAX_BANK_BYTES, "Socratic bank size is invalid")
        bank = json.loads(raw)
        validate_bank(bank)
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        raise DomainError(503, "socratic_unavailable", "The Socratic bank is unavailable or invalid; check the installed content bundle") from exc
    return {**bank, "content_hash": hashlib.sha256(raw).hexdigest()}


def load_bank(directory: Path | None = None) -> dict:
    directory = directory or Path(env("CONTENT_DIRECTORY", "data"))
    path = (directory / "quant" / "options_volatility.json").resolve()
    try:
        stat = path.stat()
    except OSError as exc:
        raise DomainError(503, "socratic_unavailable", "The options and volatility practice bank is not installed") from exc
    return _read_bank(str(path), stat.st_mtime_ns, stat.st_size)


def _question(bank: dict, question_id: str) -> dict:
    question = next((question for question in bank["questions"] if question["id"] == question_id), None)
    require(question is not None, "not_found", "Practice question was not found", 404)
    return question


def public_map(bank: dict) -> dict:
    metadata = {question["id"]: {key: question[key] for key in ("id", "skill_id", "check_kind", "difficulty", "independent_group", "type")} for question in bank["questions"]}
    return {key: copy.deepcopy(bank[key]) for key in ("id", "version", "title", "scope", "content_hash", "source_references", "diagnostic_question_ids", "integrative_question_id")} | {
        "skills": [{key: copy.deepcopy(skill[key]) for key in ("id", "order", "title", "description", "prerequisites", "question_ids")} | {"questions": [metadata[key] for key in skill["question_ids"]]} for skill in sorted(bank["skills"], key=lambda item: item["order"])],
        "integrative_question": metadata[bank["integrative_question_id"]], "phases": copy.deepcopy(PHASES), "level_descriptors": copy.deepcopy(LEVELS),
        "practice_scope": PRACTICE_SCOPE, "provisional_practice_only": True, "authoritative_levels": False,
    }


def public_skill(bank: dict, skill_id: str) -> dict:
    skill = next((item for item in bank["skills"] if item["id"] == skill_id), None)
    require(skill is not None, "not_found", "Practice skill was not found", 404)
    return {**copy.deepcopy(skill), "content_hash": bank["content_hash"], "version": bank["version"],
            "source_references": [copy.deepcopy(source) for source in bank["source_references"] if source["id"] in skill["source_ids"]],
            "study_mode": True, "practice_evidence_eligible": False, "practice_scope": PRACTICE_SCOPE}


def public_question(bank: dict, question_id: str) -> dict:
    question = _question(bank, question_id)
    return {key: copy.deepcopy(value) for key, value in question.items() if key in PUBLIC_QUESTION_FIELDS} | {
        "content_hash": bank["content_hash"], "version": bank["version"], "practice_scope": PRACTICE_SCOPE,
    }


def _solution(question: dict) -> dict:
    solution = {key: copy.deepcopy(question[key]) for key in ("explanation", "remediation")}
    if question["type"] == "numeric":
        solution.update(expected_answer=question["answer"], absolute_tolerance=question["absolute_tolerance"], unit=question["unit"])
    elif question["type"] == "multiple_choice":
        solution.update(correct_choice_id=question["correct_choice_id"], correct_choice_text=next(choice["text"] for choice in question["choices"] if choice["id"] == question["correct_choice_id"]))
    else:
        solution.update(model_answer=question["model_answer"], rubric=copy.deepcopy(question["rubric"]))
    return solution


def check_answer(bank: dict, question_id: str, content_hash: str, answer, failed_attempts: int = 0, show_solution: bool = False) -> dict:
    # The attempt count controls practice scaffolding, never authoritative progress.
    # Validate here as well as at the HTTP boundary for direct callers.
    require(type(failed_attempts) is int and 0 <= failed_attempts <= 3 and type(show_solution) is bool,
            "invalid_practice_stage", "Use a failed-attempt count from zero to three and a boolean solution flag", 422)
    require(content_hash == bank["content_hash"], "stale_practice", "Reload the current practice question before submitting")
    question = _question(bank, question_id)
    result = {"question_id": question_id, **{key: question[key] for key in ("skill_id", "check_kind", "difficulty", "independent_group")},
              "content_hash": bank["content_hash"], "correct": None, "answer_revealed": False, "hint_stage": 0,
              "provisional_practice_only": True, "practice_evidence_eligible": False, "reasoning_assessed": False,
              "reward_credits_issued": 0, "credential_awarded": False, "responses_saved": False, "practice_scope": PRACTICE_SCOPE}
    if show_solution:
        return {**result, "status": "study_and_retest", "answer_revealed": True, "hint_stage": 3,
                "solution": _solution(question), "retest_question_id": question["retest_question_id"]}
    kind = question["type"]
    if kind == "numeric":
        require(_is_finite_number(answer), "invalid_answer", "Enter a finite numeric answer in the requested unit", 422)
        correct = abs(answer - question["answer"]) <= question["absolute_tolerance"]
    elif kind == "multiple_choice":
        require(type(answer) is str and answer in {choice["id"] for choice in question["choices"]}, "invalid_answer", "Select one listed answer ID", 422)
        correct = answer == question["correct_choice_id"]
    else:
        require(type(answer) is str and 20 <= len(answer.strip()) <= 10000, "invalid_answer", "Explain your reasoning in 20–10,000 characters", 422)
        return {**result, "status": "needs_rubric_review", "rubric": copy.deepcopy(question["rubric"]),
                "next_probe": question["narrower_probes"][min(failed_attempts, 1)], "hint_stage": min(failed_attempts + 1, 2),
                "review_instruction": "Ask a person to review the reasoning against this rubric. Text length and confidence cannot establish correctness."}
    result["correct"] = correct
    if correct:
        return {**result, "status": "correct", "practice_evidence_eligible": failed_attempts == 0,
                "feedback": "The automatic answer matches. Explain the assumptions and reasoning before treating it as understanding."}
    if failed_attempts < 2:
        return {**result, "status": "probe", "next_probe": question["narrower_probes"][failed_attempts], "hint_stage": failed_attempts + 1}
    return {**result, "status": "study_and_retest", "answer_revealed": True, "hint_stage": 3,
            "solution": _solution(question), "retest_question_id": question["retest_question_id"]}
