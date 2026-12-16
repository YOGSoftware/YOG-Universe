"""Public CEG teaching-note records for each original knowledge point."""
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.curriculum_graph import _preflight_file, _writer_lock
from app.models import MentorGraphRecord, MentorLesson, MentorTrack
from app.services import digest, require


def _validate_existing(graph, current, point, explanation, context, note, source, observation) -> int:
    """Accept only an exact prefix of submit, context, evidence revisions."""
    if current is None:
        return -1
    history = graph.claim_history(current)
    require(1 <= len(history) <= 3 and current == history[-1], "graph_conflict", "Teaching note has unexpected later revisions")
    definitions = {key: "Original mentoring metadata: " + key for key in context}
    for stage, revision in enumerate(history):
        version = revision.version
        require((version.major, version.minor, version.patch, version.prerelease) == (1, 0, stage, None), "graph_conflict", "Teaching note has an unexpected revision sequence")
        require((revision.subject, revision.predicate, revision.object) == (point["title"], "has original instructional explanation", explanation), "graph_conflict", "Existing teaching note differs from original lesson")
        require(revision.subject_entity is None and revision.object_entity is None and not revision.dependencies, "graph_conflict", "Teaching note has unexpected entity or dependency links")
        anchors = graph.provenance_of(revision).anchors
        require(bool(anchors) and anchors[0].label == note, "graph_conflict", "Existing teaching note has different provenance")
        if stage == 0:
            require(revision.context is None, "graph_conflict", "Teaching note has an unexpected initial context")
        else:
            stored_context = revision.context
            dimensions = {item.property.label: item.value for item in stored_context.dimensions} if stored_context else {}
            stored_definitions = {item.property.label: item.definition.text if item.definition else None for item in stored_context.dimensions} if stored_context else {}
            require(stored_context is not None and stored_context.label is None and dimensions == context and stored_definitions == definitions,
                    "graph_conflict", "Teaching note context differs")
        require(len(revision.evidence) == (1 if stage == 2 else 0), "graph_conflict", "Teaching note has unexpected source evidence")
        if stage == 2:
            bundle = revision.evidence[0]
            require(bundle.source_label == source and bundle.observation.label == observation
                    and bundle.evidence.label == observation and bundle.evidence.direction is not None
                    and bundle.evidence.direction.value == "support" and bundle.evidence.link.copies is None
                    and bundle.evidence.link.copies_version is None,
                    "graph_conflict", "Teaching note source evidence differs")
    return len(history) - 1


def sync_mentoring_graph(db: Session, graph_database: Path) -> dict:
    from ceg import CEG

    path = graph_database.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    lessons = list(db.scalars(select(MentorLesson).order_by(MentorLesson.id)))
    require(bool(lessons), "missing_curriculum", "Import mentoring material before graph sync")
    plans = []
    by_lesson = {lesson.id: [] for lesson in lessons}
    for lesson in lessons:
        track = db.get(MentorTrack, lesson.track_id)
        for point in lesson.body["knowledge_points"]:
            point_hash = digest(point)
            claim_id = "howgwartz:mentor:v1:" + digest({"lesson_id": lesson.id, "lesson_hash": lesson.content_hash, "point_id": point["id"]})
            explanation = point["explanation"]
            if len(explanation) > 950:
                explanation = explanation[:850].rsplit(" ", 1)[0] + "… [Excerpt; the complete note is retained in the hash-pinned lesson.]"
            context = {"lesson_id": lesson.id, "lesson_sha256": lesson.content_hash, "knowledge_point_id": point["id"],
                       "knowledge_point_sha256": point_hash, "track": lesson.track_id, "version": track.version,
                       "scope": "Original instructional explanation for formative study. Not official CFA/CQF curriculum, accreditation, independently verified mastery, or a claim of institutional endorsement.",
                       "prerequisites": ", ".join(lesson.prerequisites) or "No lesson prerequisites; basic arithmetic and willingness to work examples."}
            note = "Howgwartz original mentoring note; plan " + digest({"context": context, "point": point})
            source = f"howgwartz:mentor:{lesson.id}#{point['id']}"
            observation = f"Original lesson content SHA-256 {lesson.content_hash}; knowledge point SHA-256 {point_hash}. The local lesson stores the explanation, assumptions, worked example and linked practice questions."
            plans.append((point, claim_id, explanation, context, note, source, observation))
            by_lesson[lesson.id].append({"knowledge_point_id": point["id"], "claim_id": claim_id,
                                       "version": {"major": 1, "minor": 0, "patch": 2},
                                       "knowledge_point_sha256": point_hash, "source": source,
                                       "scope": "original_teaching_note", "scientific_approval": "not_assessed"})
    # Application references are also part of the preflight, before durable CEG writes.
    for lesson in lessons:
        stored = db.get(MentorGraphRecord, lesson.id)
        require(stored is None or (stored.content_hash == lesson.content_hash and stored.knowledge_points == by_lesson[lesson.id]),
                "graph_conflict", "Stored teaching-note links differ from CEG")
    created, unchanged = 0, 0
    with _writer_lock(path):
        _preflight_file(path)
        with CEG(path, provenance_label="Howgwartz original quant mentoring") as graph:
            existing = {claim.id.value: claim for claim in graph.claims()}
            # Validate every complete history before the first durable mutation.
            stages = {claim_id: _validate_existing(graph, existing.get(claim_id), point, explanation, context, note, source, observation)
                      for point, claim_id, explanation, context, note, source, observation in plans}
            for point, claim_id, explanation, context, note, source, observation in plans:
                current = existing.get(claim_id)
                stage = stages[claim_id]
                if current is None:
                    current = graph.submit_claim(subject=point["title"], predicate="has original instructional explanation", object=explanation, claim_id=claim_id, provenance_note=note)
                    created += 1
                else:
                    unchanged += 1
                if stage < 1:
                    current = graph.add_context(current, context, definitions={key: "Original mentoring metadata: " + key for key in context}, provenance_note=note)
                if stage < 2:
                    graph.add_evidence(current, source=source, observation=observation, direction="support", provenance_note=note)
    for lesson in lessons:
        stored = db.get(MentorGraphRecord, lesson.id)
        if stored is None:
            db.add(MentorGraphRecord(lesson_id=lesson.id, content_hash=lesson.content_hash, knowledge_points=by_lesson[lesson.id]))
    db.flush()
    return {"lessons": len(lessons), "knowledge_point_claims": len(plans), "created": created, "existing": unchanged, "database": str(path)}
