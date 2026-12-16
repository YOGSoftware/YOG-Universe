"""Operator-only, resumable catalog export through CEG's public facade.

No remote content is fetched and no CEG internals are mutated. Use a dedicated
graph and one coordinated CEG writer. A claim records catalog classification;
it does not establish a school's offerings, teaching quality, or learning.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from collections.abc import Callable, Iterable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

FORMAT = "howgwartz.curriculum-ceg-reference.v1"
SCOPE = "Published course classification only; not a school or state course-offering inventory, mandated curriculum, or approval of educational quality."
_NOTE_PREFIX = "Howgwartz curriculum import v1; immutable plan SHA-256 "
_CONTEXT_LABEL = "Source-pinned United States course classification"
_DEFINITIONS = {
    "catalog_source_id": "Stable catalog release identifier from the imported source manifest.",
    "catalog_version": "Publisher's classification release version, not a curriculum adoption date.",
    "source_url": "Original publisher source locator; this exporter performs no network requests.",
    "source_sha256": "SHA-256 of the exact source file retained by the catalog importer.",
    "catalog_record_sha256": "SHA-256 of the complete normalized catalog record, including the full description where present.",
    "scope": "Limits of this catalog-classification statement; local course availability is not asserted.",
    "subject_area_code": "Publisher subject-area code, preserved as a zero-padded string.",
    "course_code": "Publisher course-classification code, preserved as a zero-padded string.",
    "source_row": "One-based row in the source worksheet identified by the catalog manifest.",
}


class CurriculumGraphError(ValueError):
    """Invalid catalog input, conflicting graph history, or unavailable CEG."""


def _canonical(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    except (TypeError, ValueError, RecursionError) as error:
        raise CurriculumGraphError("Catalog records must contain finite JSON data") from error


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _text(value: Any, name: str, limit: int = 800) -> str:
    if not isinstance(value, str) or not value or value != value.strip() or len(value) > limit:
        raise CurriculumGraphError(f"Invalid {name}: expected bounded, trimmed text")
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise CurriculumGraphError(f"Invalid {name}: control characters are not allowed")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as error:
        raise CurriculumGraphError(f"Invalid {name}: Unicode encoding") from error
    return value


def _source(value: Mapping[str, Any]) -> dict[str, str]:
    if not isinstance(value, Mapping):
        raise CurriculumGraphError("A source manifest is required")
    result = {key: _text(value.get(key), f"source {key}", 120 if key in {"id", "version"} else 800)
              for key in ("id", "version", "url", "sha256", "title", "publisher")}
    parsed = urlparse(result["url"])
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise CurriculumGraphError("Source URL must identify an HTTPS publisher document")
    if not re.fullmatch(r"[0-9a-f]{64}", result["sha256"]):
        raise CurriculumGraphError("Source sha256 must be the lowercase SHA-256 of the retained source file")
    return result


@dataclass(frozen=True)
class _Plan:
    kind: str
    code: str
    claim_id: str
    subject: str
    predicate: str
    object: str
    dimensions: dict[str, str]
    note: str
    observation: str
    dependency_id: str | None = None


def _claim_id(source: Mapping[str, str], kind: str, code: str) -> str:
    identity = {"source": source["id"], "version": source["version"], "kind": kind, "code": code}
    return f"howgwartz:curriculum:v1:{kind}:" + _digest(identity)


def _plan(source: dict[str, str], kind: str, code: str, row: dict[str, Any]) -> _Plan:
    area_code, area_title = row["subject_area_code"], row["subject_area_title"]
    row_hash = _digest(row)
    dimensions = {
        "catalog_source_id": source["id"], "catalog_version": source["version"],
        "source_url": source["url"], "source_sha256": source["sha256"],
        "catalog_record_sha256": row_hash, "scope": SCOPE,
        "subject_area_code": area_code,
    }
    if kind == "course":
        dimensions["course_code"] = code
        if "source_row" in row:
            dimensions["source_row"] = str(row["source_row"])
        subject = f"{source['title']} course {code}: {row['title']}"
        predicate, object_label = "classifies this course in subject area", f"{area_code}: {area_title}"
        observation = f"Catalog row records course {code} titled {row['title']} in subject area {area_code}; full normalized row SHA-256 {row_hash}."
        dependency_id = _claim_id(source, "subject_area", area_code)
    else:
        subject, predicate, object_label = source["title"], "defines subject area", f"{area_code}: {area_title}"
        observation = f"Catalog source groups courses under subject area {area_code} titled {area_title}; normalized subject-area record SHA-256 {row_hash}."
        dependency_id = None
    for value, name in [(subject, "claim subject"), (object_label, "claim object"), (observation, "observation")]:
        _text(value, name, 1024)
    note = _NOTE_PREFIX + _digest({"source": source, "kind": kind, "record": row, "scope": SCOPE})
    return _Plan(kind, code, _claim_id(source, kind, code), subject, predicate, object_label,
                 dimensions, note, observation, dependency_id)


def _plans(rows: Iterable[Mapping[str, Any]], source: dict[str, str]) -> tuple[list[_Plan], list[_Plan]]:
    courses, areas, seen = [], {}, set()
    for incoming in rows:
        if not isinstance(incoming, Mapping):
            raise CurriculumGraphError("Every catalog row must be an object")
        encoded = _canonical(dict(incoming))
        if len(encoded.encode()) > 100_000:
            raise CurriculumGraphError("A catalog row exceeds 100 KiB")
        row = json.loads(encoded)
        code = _text(row.get("code"), "course code", 5)
        area_code = _text(row.get("subject_area_code"), "subject-area code", 2)
        if not re.fullmatch(r"\d{5}", code, flags=re.ASCII) or not re.fullmatch(r"\d{2}", area_code, flags=re.ASCII):
            raise CurriculumGraphError("Expected five-digit SCED course codes and two-digit subject-area codes")
        if code[:2] != area_code or code in seen:
            raise CurriculumGraphError("Duplicate course code or inconsistent subject-area prefix")
        seen.add(code)
        _text(row.get("title"), "course title", 700)
        _text(row.get("subject_area_title"), "subject-area title", 700)
        if not isinstance(row.get("description"), str) or not row["description"].strip():
            raise CurriculumGraphError("Every course requires its full source description")
        if "version" in row and row["version"] != source["version"]:
            raise CurriculumGraphError("Course version does not match the source manifest")
        if "source_url" in row and row["source_url"] != source["url"]:
            raise CurriculumGraphError("Course source URL does not match the source manifest")
        if "source_row" in row and (type(row["source_row"]) is not int or not 1 <= row["source_row"] <= 1_000_000):
            raise CurriculumGraphError("Source row must be a positive worksheet row number")
        area = {"subject_area_code": area_code, "subject_area_title": row["subject_area_title"]}
        if area_code in areas and areas[area_code] != area:
            raise CurriculumGraphError("One subject-area code has conflicting titles")
        areas[area_code] = area
        courses.append(_plan(source, "course", code, row))
        if len(courses) > 20_000:
            raise CurriculumGraphError("Catalog exceeds the 20000-course operator import limit")
    if not courses:
        raise CurriculumGraphError("Catalog must contain at least one course")
    return ([_plan(source, "subject_area", code, areas[code]) for code in sorted(areas)],
            sorted(courses, key=lambda item: item.code))


def _version(value: Any) -> dict[str, Any]:
    return {"major": value.major, "minor": value.minor, "patch": value.patch, "prerelease": value.prerelease}


def _ref(value: Any) -> dict[str, Any]:
    return {"id": value.id.value, "version": _version(value.version)}


def _verify_existing(graph: Any, plan: _Plan, current: Any, source: dict[str, str]) -> int:
    """Accept only an exact prefix of the import's immutable revision sequence."""
    history = graph.claim_history(plan.claim_id)
    last_stage = 3 if plan.dependency_id else 2
    if len(history) > last_stage + 1:
        raise CurriculumGraphError(f"Catalog claim {plan.code} has unexpected later revisions")
    for stage, claim in enumerate(history):
        if _version(claim.version) != {"major": 1, "minor": 0, "patch": stage, "prerelease": None}:
            raise CurriculumGraphError(f"Catalog claim {plan.code} has an unexpected revision sequence")
        if (claim.subject, claim.predicate, claim.object) != (plan.subject, plan.predicate, plan.object):
            raise CurriculumGraphError(f"Catalog claim {plan.code} conflicts with the source statement")
        anchors = graph.provenance_of(claim).anchors
        if not anchors or anchors[0].label != plan.note:
            raise CurriculumGraphError(f"Catalog claim {plan.code} has incompatible source provenance")
        if stage == 0:
            if claim.context is not None:
                raise CurriculumGraphError(f"Catalog claim {plan.code} has an unexpected initial context")
        else:
            context = claim.context
            dimensions = {dimension.property.label: dimension.value for dimension in context.dimensions} if context else {}
            definitions = {dimension.property.label: dimension.definition.text if dimension.definition else None for dimension in context.dimensions} if context else {}
            if (context is None or context.label != _CONTEXT_LABEL or dimensions != plan.dimensions
                    or definitions != {key: _DEFINITIONS[key] for key in plan.dimensions}):
                raise CurriculumGraphError(f"Catalog claim {plan.code} has incompatible source context")
        expected_evidence = 1 if stage >= 2 else 0
        if len(claim.evidence) != expected_evidence:
            raise CurriculumGraphError(f"Catalog claim {plan.code} has unexpected evidence")
        if expected_evidence:
            bundle = claim.evidence[0]
            if (bundle.source_label != source["url"] or bundle.observation.label != plan.observation
                    or bundle.evidence.direction.value != "support" or bundle.evidence.link.copies is not None):
                raise CurriculumGraphError(f"Catalog claim {plan.code} has incompatible source evidence")
        expected_dependencies = 1 if stage == 3 else 0
        if len(claim.dependencies) != expected_dependencies:
            raise CurriculumGraphError(f"Catalog claim {plan.code} has unexpected dependencies")
        if expected_dependencies:
            reference = claim.dependencies[0]
            if reference.id.value != plan.dependency_id or _version(reference.version) != {"major": 1, "minor": 0, "patch": 2, "prerelease": None}:
                raise CurriculumGraphError(f"Catalog claim {plan.code} has incompatible subject-area dependency")
    if current != history[-1]:
        raise CurriculumGraphError("CEG current revision does not match its immutable history")
    return len(history) - 1


def _sync_one(graph: Any, plan: _Plan, current: Any | None, source: dict[str, str]) -> tuple[Any, str]:
    if current is None:
        current = graph.submit_claim(subject=plan.subject, predicate=plan.predicate, object=plan.object,
                                     claim_id=plan.claim_id, provenance_note=plan.note)
        stage, outcome = 0, "created"
    else:
        stage = _verify_existing(graph, plan, current, source)
        outcome = "unchanged" if stage == (3 if plan.dependency_id else 2) else "resumed"
    if stage < 1:
        current = graph.add_context(current, plan.dimensions, definitions={key: _DEFINITIONS[key] for key in plan.dimensions},
                                    label=_CONTEXT_LABEL, provenance_note=plan.note)
    if stage < 2:
        graph.add_evidence(current, source=source["url"], observation=plan.observation,
                           direction="support", provenance_note=plan.note)
        current = graph.get_claim(plan.claim_id)
    if plan.dependency_id and stage < 3:
        current = graph.link_claims(current, plan.dependency_id, provenance_note=plan.note)
    return current, outcome


def _reference(graph: Any, claim: Any, plan: _Plan, source: dict[str, str]) -> dict[str, Any]:
    context = claim.context
    reference = {
        "format": FORMAT, "kind": plan.kind,
        "claim": {**_ref(claim), "subject": claim.subject, "predicate": claim.predicate, "object": claim.object,
                  "recorded_at": claim.timestamp.isoformat(), "provenance_ref": claim.provenance.record.value},
        "context": {**_ref(context), "label": context.label, "provenance_ref": context.provenance.record.value,
                    "dimensions": [{"name": dimension.property.label, "property_id": dimension.property.id.value,
                                    "value": dimension.value, "definition": dimension.definition.text}
                                   for dimension in context.dimensions]},
        "evidence_references": [
            {**_ref(bundle.evidence), "provenance_ref": bundle.evidence.provenance.record.value,
             "observation_ref": _ref(bundle.observation), "observation": bundle.observation.label,
             "source_id": bundle.evidence.link.source.value, "source_url": bundle.source_label,
             "direction_declared": bundle.evidence.direction.value}
            for bundle in claim.evidence
        ],
        "dependency_references": [_ref(dependency) for dependency in claim.dependencies],
        "provenance": [{"id": anchor.id.value, "label": anchor.label} for anchor in graph.provenance_of(claim).anchors],
        "source": source,
        "limitations": [SCOPE, "Source-file and record hashes establish integrity, not scientific approval or school adoption.",
                        "This is a saved immutable CEG revision; later graph changes require a new operator sync."],
    }
    return {"claim_id": claim.id.value, "version": _version(claim.version), "reference": reference,
            "record_sha256": _digest(reference)}


def _preflight_file(path: Path) -> None:
    if not path.exists():
        return
    if not path.is_file() or path.stat().st_size == 0:
        raise CurriculumGraphError("Existing graph destination must be a nonempty CEG SQLite database")
    try:
        with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as connection:
            names = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    except sqlite3.Error as error:
        raise CurriculumGraphError("Existing graph destination is not a readable CEG database") from error
    if not {"_ceg_migrations", "records", "events"}.issubset(names):
        raise CurriculumGraphError("Refusing to initialize CEG over an unrelated existing database")


@contextmanager
def _writer_lock(path: Path):
    # CEG's facade requires a coordinated writer. This lock coordinates imports;
    # unrelated CEG tools must still respect the dedicated-graph writer policy.
    try:
        import fcntl
    except ImportError as error:
        raise CurriculumGraphError("Catalog graph sync requires a POSIX operator host with advisory file locking") from error
    lock_path = path.with_name(path.name + ".curriculum-sync.lock")
    with lock_path.open("a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise CurriculumGraphError("Another catalog importer is writing this CEG database") from error
        try:
            yield
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def sync_catalog_to_ceg(
    rows: Iterable[Mapping[str, Any]],
    graph_database: str | Path,
    *,
    source: Mapping[str, Any],
    progress: Callable[[int, int, str], None] | None = None,
) -> dict[str, Any]:
    """Persist classification claims and return exact public graph references.

    All input and existing namespace history is checked before the first claim
    write. Each facade mutation is durable; rerun after interruption to complete
    its exact revision prefix without duplicating evidence. Use the optional
    locally configured CEG environment; this function never changes sys.path.
    """
    started = time.monotonic()
    manifest = _source(source)
    area_plans, course_plans = _plans(rows, manifest)
    try:
        from ceg import CEG
    except ImportError as error:
        raise CurriculumGraphError("CEG is optional: run graph sync in the locally configured CEG source environment") from error
    path = Path(graph_database).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    counts = {"created": 0, "resumed": 0, "unchanged": 0,
              "courses": len(course_plans), "subject_areas": len(area_plans)}
    result: dict[str, Any] = {"format": "howgwartz.curriculum-ceg-sync.v1", "source": manifest,
                              "database": str(path), "counts": counts, "courses": {}, "subject_areas": {}}
    with _writer_lock(path):
        _preflight_file(path)
        with CEG(path, provenance_label="Howgwartz source-pinned curriculum catalog") as graph:
            existing = {claim.id.value: claim for claim in graph.claims()}
            for plan in [*area_plans, *course_plans]:
                if plan.claim_id in existing:
                    _verify_existing(graph, plan, existing[plan.claim_id], manifest)
            for plan in area_plans:
                claim, outcome = _sync_one(graph, plan, existing.get(plan.claim_id), manifest)
                counts[outcome] += 1
                result["subject_areas"][plan.code] = _reference(graph, claim, plan, manifest)
            for index, plan in enumerate(course_plans, start=1):
                claim, outcome = _sync_one(graph, plan, existing.get(plan.claim_id), manifest)
                counts[outcome] += 1
                result["courses"][plan.code] = _reference(graph, claim, plan, manifest)
                if progress is not None:
                    progress(index, len(course_plans), plan.code)
    result["elapsed_seconds"] = round(time.monotonic() - started, 3)
    return result
