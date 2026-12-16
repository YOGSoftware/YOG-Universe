"""Public learning projections in one CEG; private learner data never enters it.

Suggested sequence relationships are claims about authored study guidance, not
scientific entailment or learner achievement. Content revisions get new claim
identities so old evidence continues to reference the exact published content.
"""
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from app.curriculum_graph import _preflight_file, _writer_lock
from app.models import PathwayGraphRecord, now
from app.pathways import SCOPE, _reference, _source_nodes
from app.services import digest, require

VERSION = {"major": 1, "minor": 0, "patch": 2}
PREFIX = "howgwartz:pathway:v1:"


@dataclass(frozen=True)
class Projection:
    claim_id: str
    subject: str
    predicate: str
    object: str
    context: dict[str, str]
    source: str
    observation: str
    dependencies: tuple[str, ...] = ()

    @property
    def note(self):
        return "Howgwartz public learning projection; plan " + digest(self.__dict__)


def _plans(nodes: list[dict]) -> list[Projection]:
    by_id = {node["id"]: node for node in nodes}
    plans = []
    for node in nodes:
        claim_id, record_hash = _reference(node)
        description = node["description"]
        if len(description) > 950:
            description = description[:850].rsplit(" ", 1)[0] + "… [Full content is retained in the hash-pinned learning source.]"
        plans.append(Projection(claim_id, node["title"], "has authored learning guidance", description,
            {"node_id": node["id"], "app": node["app"], "source_id": node["source_id"],
             "source_kind": node["kind"], "track": node["track"], "record_sha256": record_hash,
             "source_content_sha256": node["content_hash"], "scope": SCOPE,
             "privacy": "Public authored content only. No account identities, answers, plans, practice events or credit balances.",
             "scientific_approval": "not_assessed"},
            f"howgwartz:learning:{node['id']}",
            f"Published guidance node SHA-256 {record_hash}; complete learning source SHA-256 {node['content_hash']}."))
    for node in nodes:
        for prerequisite in node["prerequisites"]:
            source_claim = _reference(by_id[prerequisite])[0]
            target_claim = _reference(node)[0]
            relation = {"source": prerequisite, "target": node["id"], "source_claim": source_claim,
                        "target_claim": target_claim, "kind": "suggested_prerequisite", "required": False}
            relationship_hash = digest(relation)
            plans.append(Projection(PREFIX + "edge:" + relationship_hash, node["id"],
                "has suggested prior learning node", prerequisite,
                {"relationship_sha256": relationship_hash, "source_node_id": prerequisite,
                 "target_node_id": node["id"], "source_claim_id": source_claim, "target_claim_id": target_claim,
                 "relationship_kind": "suggested_prerequisite", "required": "false", "scope": SCOPE,
                 "dependency_meaning": "This sequence suggestion references the two exact public content records. It does not assert scientific entailment or a mandatory prerequisite.",
                 "scientific_approval": "not_assessed"},
                f"howgwartz:learning:{node['id']}#suggested-prerequisites",
                "Authored suggested learning sequence SHA-256 " + relationship_hash + ".",
                (source_claim, target_claim)))
    return plans


def _validate_existing(graph, current, plan: Projection) -> int:
    if current is None:
        return -1
    history = graph.claim_history(current)
    maximum = 3 + len(plan.dependencies)
    require(1 <= len(history) <= maximum and current == history[-1], "graph_conflict", "Learning projection has unexpected later revisions")
    definitions = {key: "Public learning projection metadata: " + key for key in plan.context}
    for stage, revision in enumerate(history):
        version = revision.version
        require((version.major, version.minor, version.patch, version.prerelease) == (1, 0, stage, None),
                "graph_conflict", "Learning projection revision sequence differs")
        require((revision.subject, revision.predicate, revision.object) == (plan.subject, plan.predicate, plan.object),
                "graph_conflict", "Learning projection claim content differs")
        require(revision.subject_entity is None and revision.object_entity is None,
                "graph_conflict", "Learning projection contains unexpected entity links")
        anchors = graph.provenance_of(revision).anchors
        require(bool(anchors) and anchors[0].label == plan.note, "graph_conflict", "Learning projection provenance differs")
        if stage == 0:
            require(revision.context is None, "graph_conflict", "Learning projection initial context differs")
        else:
            context = revision.context
            values = {item.property.label: item.value for item in context.dimensions} if context else {}
            stored_definitions = {item.property.label: item.definition.text if item.definition else None for item in context.dimensions} if context else {}
            require(context is not None and context.label is None and values == plan.context and stored_definitions == definitions,
                    "graph_conflict", "Learning projection context differs")
        require(len(revision.evidence) == (1 if stage >= 2 else 0), "graph_conflict", "Learning projection evidence count differs")
        if stage >= 2:
            bundle = revision.evidence[0]
            require(bundle.source_label == plan.source and bundle.observation.label == plan.observation
                    and bundle.evidence.label == plan.observation and bundle.evidence.direction is not None
                    and bundle.evidence.direction.value == "support" and bundle.evidence.link.copies is None
                    and bundle.evidence.link.copies_version is None,
                    "graph_conflict", "Learning projection source evidence differs")
        expected = plan.dependencies[:max(0, stage - 2)]
        actual = tuple(reference.id.value for reference in revision.dependencies)
        require(actual == expected and all((r.version.major, r.version.minor, r.version.patch, r.version.prerelease) == (1, 0, 2, None) for r in revision.dependencies),
                "graph_conflict", "Learning projection content dependencies differ")
    return len(history) - 1


def sync_pathways_graph(db: Session, graph_database: Path) -> dict:
    """Preflight all records, resume interrupted writes, then store current refs."""
    from ceg import CEG

    nodes = _source_nodes(db, "k12") + _source_nodes(db, "quant")
    plans = _plans(nodes)
    path = graph_database.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    created = resumed = unchanged = 0
    with _writer_lock(path):
        _preflight_file(path)
        with CEG(path, provenance_label="Howgwartz shared School and Quant learning graph") as graph:
            existing = {claim.id.value: claim for claim in graph.claims()}
            stages = {plan.claim_id: _validate_existing(graph, existing.get(plan.claim_id), plan) for plan in plans}
            # Local pointers must refer to completed public records, including
            # previous content revisions, before any durable graph mutation.
            for node in nodes:
                stored = db.get(PathwayGraphRecord, node["id"])
                if stored is None:
                    continue
                old_claim = existing.get(stored.claim_id)
                context = old_claim.context if old_claim else None
                values = {item.property.label: item.value for item in context.dimensions} if context else {}
                require(stored.claim_id == PREFIX + stored.record_hash and stored.claim_version == VERSION
                        and old_claim is not None and (old_claim.version.major, old_claim.version.minor, old_claim.version.patch, old_claim.version.prerelease) == (1, 0, 2, None)
                        and values.get("node_id") == stored.node_id and values.get("record_sha256") == stored.record_hash
                        and values.get("source_content_sha256") == stored.content_hash,
                        "graph_conflict", "Stored learning links do not match this CEG database")
            for plan in plans:
                stage = stages[plan.claim_id]
                current = existing.get(plan.claim_id)
                if stage == -1:
                    current = graph.submit_claim(subject=plan.subject, predicate=plan.predicate, object=plan.object,
                                                 claim_id=plan.claim_id, provenance_note=plan.note)
                    created += 1
                elif stage < 2 + len(plan.dependencies):
                    resumed += 1
                else:
                    unchanged += 1
                if stage < 1:
                    current = graph.add_context(current, plan.context,
                        definitions={key: "Public learning projection metadata: " + key for key in plan.context}, provenance_note=plan.note)
                if stage < 2:
                    graph.add_evidence(current, source=plan.source, observation=plan.observation,
                                       direction="support", provenance_note=plan.note)
                    current = graph.get_claim(plan.claim_id)
                for index, dependency in enumerate(plan.dependencies):
                    if stage < index + 3:
                        current = graph.link_claims(current, dependency, provenance_note=plan.note)
    for node in nodes:
        claim_id, record_hash = _reference(node)
        stored = db.get(PathwayGraphRecord, node["id"])
        if stored is None:
            stored = PathwayGraphRecord(node_id=node["id"])
            db.add(stored)
        if stored.claim_id != claim_id or stored.record_hash != record_hash:
            stored.content_hash, stored.record_hash = node["content_hash"], record_hash
            stored.claim_id, stored.claim_version, stored.synced_at = claim_id, dict(VERSION), now()
    db.flush()
    return {"nodes": len(nodes), "relationships": len(plans) - len(nodes), "created": created,
            "resumed": resumed, "existing": unchanged, "database": str(path),
            "scope": SCOPE, "private_learner_records_published": 0}
