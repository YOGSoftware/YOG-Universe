"""Shared maps and private practice. Visits never establish mastery or credits."""
import copy

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.k12 import load_guidance
from app.models import (
    MentorLesson,
    MentorTrack,
    PathwayEvidence,
    PathwayGraphRecord,
    PathwayPlan,
    PathwayPractice,
    User,
    Work,
    now,
)
from app.rewards import balance
from app.services import audit, digest, require
from app.socratic import load_bank

APPS = {"k12", "quant"}
SCOPE = "Authored learning suggestions. Connections are not mandatory prerequisites, verified mastery, school placement, accreditation, or scientific entailment."


def _reference(node: dict) -> tuple[str, str]:
    record_hash = digest(node)
    return "howgwartz:pathway:v1:" + record_hash, record_hash


def _source_nodes(db: Session, app: str) -> list[dict]:
    require(app in APPS, "not_found", "Learning app was not found", 404)
    nodes = []
    if app == "k12":
        bundle = load_guidance()
        for unit in sorted(bundle["units"], key=lambda u: (u["grade"], u["subject"])):
            node_id = "k12:" + unit["id"]
            nodes.append({"id": node_id, "app": app, "source_id": unit["id"], "kind": "k12_unit",
                          "title": unit["title"], "description": " ".join(unit["focus"]),
                          "track": unit["subject"], "grade": unit["grade"], "order": unit["grade"] + 1,
                          "content_hash": bundle["content_hash"],
                          "concepts": [{"id": node_id + f"#focus-{i+1}", "title": point} for i, point in enumerate(unit["focus"])],
                          "prerequisites": [f"k12:g{unit['grade']-1}-{unit['subject']}"] if unit["grade"] else []})
    else:
        lessons = list(db.scalars(select(MentorLesson).order_by(MentorLesson.track_id, MentorLesson.sequence)))
        require(bool(lessons), "pathways_unavailable", "Import the quant mentoring library before opening its map", 503)
        for lesson in lessons:
            node_id = "quant:" + lesson.id
            nodes.append({"id": node_id, "app": app, "source_id": lesson.id, "kind": "mentor_lesson",
                          "title": lesson.title, "description": " ".join(lesson.body["objectives"]),
                          "track": lesson.track_id, "grade": None, "order": lesson.sequence,
                          "content_hash": lesson.content_hash,
                          "concepts": [{"id": node_id + "#" + p["id"], "title": p["title"]} for p in lesson.body["knowledge_points"]],
                          "prerequisites": ["quant:" + key for key in lesson.prerequisites]})
        bank = load_bank()
        for skill in sorted(bank["skills"], key=lambda s: s["order"]):
            node_id = "quant:" + skill["id"]
            nodes.append({"id": node_id, "app": app, "source_id": skill["id"], "kind": "socratic_skill",
                          "title": skill["title"], "description": skill["description"],
                          "track": "options", "grade": None, "order": skill["order"], "content_hash": bank["content_hash"],
                          "concepts": [{"id": node_id + f"#concept-{i+1}", "title": c["title"]} for i, c in enumerate(skill["concepts"])],
                          "prerequisites": ["quant:" + key for key in skill["prerequisites"]]})
    ids = {n["id"] for n in nodes}
    require(all(set(n["prerequisites"]).issubset(ids) for n in nodes), "pathways_unavailable", "The learning map contains an unresolved prerequisite", 503)
    return nodes


def learning_map(db: Session, app: str) -> dict:
    nodes = _source_nodes(db, app)
    edges = [{"source": p, "target": n["id"], "kind": "suggested_prerequisite", "required": False}
             for n in nodes for p in n["prerequisites"]]
    content_hash = digest({"app": app, "nodes": nodes, "edges": edges})
    stored = {r.node_id: r for r in db.scalars(select(PathwayGraphRecord).where(PathwayGraphRecord.node_id.in_([n["id"] for n in nodes])))}
    for node in nodes:
        claim_id, record_hash = _reference(node)
        reference = stored.get(node["id"])
        current = reference is not None and reference.claim_id == claim_id and reference.record_hash == record_hash
        node["ceg"] = {"claim_id": claim_id, "sync_status": "synced" if current else "stale" if reference else "not_synced",
                       "version": reference.claim_version if current else None}
    return {"app": app, "version": "1.0.0", "content_hash": content_hash, "nodes": nodes, "edges": edges, "scope": SCOPE,
            "progress_scope": "Account-private practice and review records. Practice is self-reported and is not rewarded automatically."}


def resolve_node(db: Session, app: str, node_id: str, content_hash: str | None = None) -> dict:
    node = next((n for n in learning_map(db, app)["nodes"] if n["id"] == node_id), None)
    require(node is not None, "not_found", "Choose a node from this app's current learning map", 404)
    if content_hash is not None:
        require(node["content_hash"] == content_hash, "stale_pathway", "Reload this learning node before saving evidence")
    return node


def evidence_context(db: Session, node: dict) -> dict:
    """Resolve immutable review criteria on the server, never from client metadata."""
    if node["kind"] == "k12_unit":
        bundle = load_guidance()
        unit = next(u for u in bundle["units"] if u["id"] == node["source_id"])
        context = {"objectives": unit["focus"], "prompts": [{"prompt": q["prompt"], "rubric": q["rubric"]}
                   for q in unit["questions"] if q["type"] == "short_response"],
                   "sources": [s for s in bundle["source_references"] if s["id"] in unit["source_ids"]]}
    elif node["kind"] == "mentor_lesson":
        lesson = db.get(MentorLesson, node["source_id"])
        track = db.get(MentorTrack, lesson.track_id)
        context = {"objectives": lesson.body["objectives"], "mentor_prompt": lesson.body["mentor_prompt"],
                   "prompts": [{"prompt": q["prompt"], "rubric": q["rubric"]} for q in lesson.body["questions"] if q["type"] == "short_response"],
                   "sources": [s for s in track.source_references if s["id"] in lesson.body["source_ids"]]}
    else:
        bundle = load_bank()
        skill = next(s for s in bundle["skills"] if s["id"] == node["source_id"])
        context = {"objectives": [c["title"] for c in skill["concepts"]],
                   "prompts": [{"prompt": q["prompt"], "rubric": q["rubric"]} for q in bundle["questions"]
                               if q["id"] in skill["question_ids"] and q["type"] == "short_response"],
                   "sources": [s for s in bundle["source_references"] if s["id"] in skill["source_ids"]]}
    return {"format": "howgwartz.pathway-learning-evidence.v1", "app": node["app"], "node_id": node["id"],
            "source_id": node["source_id"], "source_kind": node["kind"], "source_content_hash": node["content_hash"],
            "ceg": copy.deepcopy(node["ceg"]), "assessment": context,
            "review_scope": "Review the submitted explanation against the stated objectives and rubrics. A practice visit is self-reported, not a correctness check. Credits never establish scientific approval or a professional qualification.",
            "scientific_approval": "not_assessed", "automatic_mastery": False,
            "privacy": "Account-private evidence; not published to the public CEG content graph."}


def progress(db: Session, user_id: str) -> dict:
    practices = {p.node_id: p for p in db.scalars(select(PathwayPractice).where(PathwayPractice.user_id == user_id))}
    plans = {p.app: p.node_ids for p in db.scalars(select(PathwayPlan).where(PathwayPlan.user_id == user_id))}
    works = {}
    for link, work in db.execute(select(PathwayEvidence, Work).join(Work, Work.id == PathwayEvidence.work_id)
                                .where(Work.author_id == user_id).order_by(Work.created_at, Work.id)):
        old = works.get(link.node_id)
        # Prefer the unique active/settled work over rejected history, even when
        # two submissions share their second-resolution timestamp.
        if old is None or work.status != "rejected" or old[1].status == "rejected":
            works[link.node_id] = (link, work)
    ids = set(practices) | set(works) | {key for values in plans.values() for key in values}
    items = []
    for node_id in sorted(ids):
        practice, linked = practices.get(node_id), works.get(node_id)
        work = linked[1] if linked else None
        items.append({"node_id": node_id, "app": node_id.split(":", 1)[0],
                      "status": work.status if work else "practiced" if practice else "planned",
                      "practice_count": practice.practice_count if practice else 0,
                      "last_practiced_at": practice.last_practiced_at if practice else None,
                      "practice_content_hash": practice.content_hash if practice else None,
                      "work_id": work.id if work else None, "work_status": work.status if work else None,
                      "eligible_at": work.eligible_at if work else None, "settled_at": work.settled_at if work else None})
    return {"items": items, "plans": {app: plans.get(app, []) for app in sorted(APPS)},
            "balance": balance(db, user_id), "unit": "in_app_credit", "redeemable": False,
            "practice_scope": "Self-reported private practice; credits require independent review and settlement."}


def record_practice(db: Session, actor: User, node: dict) -> dict:
    value = db.get(PathwayPractice, (actor.id, node["id"]))
    if value is None:
        value = PathwayPractice(user_id=actor.id, node_id=node["id"], app=node["app"], content_hash=node["content_hash"], practice_count=0)
        db.add(value)
    value.practice_count = min(100000, value.practice_count + 1)
    value.content_hash = node["content_hash"]
    value.last_practiced_at = now()
    db.flush()
    audit(db, actor, "pathway.practiced", node["id"], content_hash=node["content_hash"], self_reported=True)
    return {"item": next(item for item in progress(db, actor.id)["items"] if item["node_id"] == node["id"]),
            "reward_credits_issued": 0, "self_reported": True}


def save_plan(db: Session, actor: User, app: str, node_ids: list[str]) -> dict:
    ids = {n["id"] for n in learning_map(db, app)["nodes"]}
    require(set(node_ids).issubset(ids), "invalid_plan", "Every planned node must belong to this app's current map", 422)
    value = db.get(PathwayPlan, (actor.id, app))
    if value is None:
        value = PathwayPlan(user_id=actor.id, app=app, node_ids=node_ids)
        db.add(value)
    value.node_ids, value.updated_at = list(node_ids), now()
    db.flush()
    return {"app": app, "node_ids": value.node_ids, "updated_at": value.updated_at}


def submit_evidence(db: Session, actor: User, node: dict, response: str) -> dict:
    from app.routes import work_view
    reward_key = f"learning:{actor.id}:pathway:{node['id']}"
    require(db.scalar(select(Work.id).where(Work.reward_key == reward_key, Work.status != "rejected")) is None,
            "evidence_already_submitted", "This node already has active or settled evidence; open its existing review")
    evidence = evidence_context(db, node)
    evidence["artifact_sha256"] = digest({"node_id": node["id"], "response": response, "source_content_hash": node["content_hash"]})
    work = Work(author_id=actor.id, kind="learning", lesson_id=None, title=node["title"][:200],
                body=response, evidence=evidence, reward_key=reward_key,
                content_hash=digest({"author_id": actor.id, "response": response, "evidence": evidence}))
    db.add(work)
    db.flush()
    db.add(PathwayEvidence(work_id=work.id, node_id=node["id"], app=node["app"], content_hash=node["content_hash"]))
    audit(db, actor, "pathway.evidence_submitted", work.id, node_id=node["id"], content_hash=work.content_hash)
    return {**work_view(work), "node_id": node["id"], "app": node["app"], "reward_credits_issued": 0}
