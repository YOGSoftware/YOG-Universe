"""Bounded CEG references; rewards never determine scientific approval.

The portable published format is the existing KnowledgeFi education snapshot.
Optional local export reads a consistent SQLite backup through CEG's public API;
the network service never accepts client-supplied paths or fetches remote URLs.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import tempfile
from dataclasses import fields, is_dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

MAX_SNAPSHOT_BYTES = 262_144
SNAPSHOT_FORMAT = "knowledgefi.ceg-education-snapshot.v1"
RECORD_FORMAT = "knowledgefi.ceg-reference-record.v1"
PUBLICATION_SCOPE = "projected_claim_context_and_source_metadata"
LICENSES = {"CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0"}


class CEGSnapshotError(ValueError):
    """A reference is unavailable or its bounded publication envelope is invalid."""


def canonical(value: Any) -> str:
    try:
        result = json.dumps(
            value, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True, allow_nan=False,
        )
    except (TypeError, ValueError, RecursionError) as exc:
        raise CEGSnapshotError("Expected finite JSON content") from exc
    if len(result.encode("utf-8")) > MAX_SNAPSHOT_BYTES:
        raise CEGSnapshotError("CEG snapshot exceeds 256 KiB")
    return result


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def _object(value: Any, keys: set[str], name: str) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != keys:
        raise CEGSnapshotError(f"Invalid {name} fields")
    return value


def _text(value: Any, name: str, limit: int = 2_000) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise CEGSnapshotError(f"Invalid {name}")
    if any(ord(character) < 32 for character in value):
        raise CEGSnapshotError(f"Control characters are not permitted in {name}")
    return value


def _version(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) not in ({"major", "minor", "patch"}, {"major", "minor", "patch", "prerelease"}):
        raise CEGSnapshotError("Invalid claim version fields")
    result = value
    if any(type(result[key]) is not int or not 0 <= result[key] <= 1_000_000 for key in ("major", "minor", "patch")):
        raise CEGSnapshotError("Version must contain three bounded integers")
    prerelease = result.get("prerelease")
    if prerelease is not None and (not isinstance(prerelease, str) or not re.fullmatch(r"[A-Za-z0-9.-]{1,100}", prerelease)):
        raise CEGSnapshotError("Invalid version prerelease")
    return result


def _record(value: Any) -> dict[str, Any]:
    record = _object(value, {
        "format", "claim", "context", "evidence_references", "dependency_references",
    }, "CEG record")
    if record["format"] != RECORD_FORMAT:
        raise CEGSnapshotError("Unsupported CEG reference format")
    claim = _object(record["claim"], {
        "id", "version", "subject", "predicate", "object", "recorded_at", "provenance_ref",
    }, "claim")
    _text(claim["id"], "claim id", 500)
    _version(claim["version"])
    for name in ("subject", "predicate", "object", "recorded_at", "provenance_ref"):
        _text(claim[name], name, 20_000)
    if record["context"] is not None and not isinstance(record["context"], dict):
        raise CEGSnapshotError("Invalid claim context")
    for name in ("evidence_references", "dependency_references"):
        if not isinstance(record[name], list) or len(record[name]) > 256:
            raise CEGSnapshotError(f"Invalid {name}")
    for reference in record["dependency_references"]:
        _object(reference, {"id", "version"}, "dependency reference")
        _text(reference["id"], "dependency id", 500)
        _version(reference["version"])
    for reference in record["evidence_references"]:
        _object(reference, {
            "id", "version", "provenance_ref", "observation_ref",
            "observation_provenance_ref", "source_id", "source_label",
            "direction_declared", "copies_ref",
        }, "evidence reference")
        _text(reference["id"], "evidence id", 500)
        _version(reference["version"])
        _text(reference["source_id"], "source id")
        _text(reference["source_label"], "source label", 20_000)
        for name in ("provenance_ref", "observation_provenance_ref"):
            _text(reference[name], name)
        observation = _object(reference["observation_ref"], {"id", "version"}, "observation reference")
        _text(observation["id"], "observation id", 500)
        _version(observation["version"])
        copies = reference["copies_ref"]
        if copies is not None:
            _object(copies, {"id", "version"}, "copies reference")
            _text(copies["id"], "copies id", 500)
            _version(copies["version"])
        if reference["direction_declared"] not in (None, "support", "weaken", "neutral"):
            raise CEGSnapshotError("Invalid declared evidence direction")
    return record


def _publication(record: dict[str, Any], value: Any) -> dict[str, Any]:
    publication = _object(value, {
        "format", "scope", "record_sha256", "public_export_approved", "declared_by",
        "rights_holder", "license", "attribution", "rights_basis", "sources",
    }, "publication declaration")
    if (
        publication["format"] != "knowledgefi.publication-declaration.v1"
        or publication["scope"] != PUBLICATION_SCOPE
        or publication["record_sha256"] != digest(record)
        or publication["public_export_approved"] is not True
        or not isinstance(publication["license"], str)
        or publication["license"] not in LICENSES
    ):
        raise CEGSnapshotError("Explicit publication approval must bind the exact CEG record")
    for name in ("declared_by", "rights_holder", "attribution", "rights_basis"):
        value = _text(publication[name], name)
        if value.strip().lower() in {"unknown", "unspecified", "unverified", "private"}:
            raise CEGSnapshotError(f"Explicit {name} required")
    sources = publication["sources"]
    if not isinstance(sources, list) or len(sources) > 256:
        raise CEGSnapshotError("Invalid source publication allowlist")
    allowed = {"CC0-1.0"}
    if publication["license"] != "CC0-1.0":
        allowed.add("CC-BY-4.0")
    if publication["license"] == "CC-BY-SA-4.0":
        allowed.add("CC-BY-SA-4.0")
    seen: set[str] = set()
    for source in sources:
        _object(source, {"source_id", "license", "attribution", "public_export_approved"}, "source approval")
        identity = _text(source["source_id"], "source id")
        _text(source["attribution"], "source attribution")
        if identity in seen or not isinstance(source["license"], str) or source["license"] not in allowed or source["public_export_approved"] is not True:
            raise CEGSnapshotError("Sources require distinct compatible publication approvals")
        seen.add(identity)
    if seen != {item["source_id"] for item in record["evidence_references"]}:
        raise CEGSnapshotError("Source approvals must cover exactly the projected sources")
    return publication


def validate_ceg_snapshot(value: Any) -> dict[str, Any]:
    """Validate integrity/declared publication rights, never truth or authenticity.

    A caller can fabricate a new valid envelope. Such imports must be labelled
    submitted references, not server-authenticated CEG provenance or currentness.
    """
    canonical(value)
    snapshot = _object(value, {
        "format", "purpose", "exported_at", "record_sha256", "record", "publication", "status", "limitations",
    }, "CEG snapshot")
    if snapshot["format"] != SNAPSHOT_FORMAT or snapshot["purpose"] != "public_educational_reference":
        raise CEGSnapshotError("Unsupported CEG snapshot format")
    record = _record(snapshot["record"])
    if snapshot["record_sha256"] != digest(record):
        raise CEGSnapshotError("CEG record digest mismatch")
    _publication(record, snapshot["publication"])
    status = _object(snapshot["status"], {"scientific_approval", "current_freshness", "reasoning"}, "reference status")
    if status != {"scientific_approval": "not_assessed", "current_freshness": "not_checked", "reasoning": "not_exported"}:
        raise CEGSnapshotError("References cannot assert scientific approval or currentness")
    try:
        timestamp = datetime.fromisoformat(snapshot["exported_at"])
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("naive timestamp")
    except (TypeError, ValueError) as exc:
        raise CEGSnapshotError("exported_at requires an aware ISO timestamp") from exc
    if not isinstance(snapshot["limitations"], list) or not snapshot["limitations"] or len(snapshot["limitations"]) > 20:
        raise CEGSnapshotError("Reference limitations must be explicit")
    for limitation in snapshot["limitations"]:
        _text(limitation, "limitation", 5_000)
    return json.loads(canonical(snapshot))


def _plain(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if is_dataclass(value) and not isinstance(value, type):
        return {field.name: _plain(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    return value


def _reference(value: Any) -> dict[str, Any]:
    return {"id": value.id.value, "version": _plain(value.version)}


def snapshot_claim(database: str | Path, claim_id: str, version: str) -> dict[str, Any]:
    """Read one exact revision for private operator review, never publish it.

    Run with the existing CEG-configured Python environment. CEG may initialize
    provenance when opened, so only an isolated consistent backup is opened.
    """
    source_path = Path(database)
    if not source_path.is_file():
        raise CEGSnapshotError("An existing CEG database is required")
    _text(claim_id, "claim id", 500)
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise CEGSnapshotError("An exact major.minor.patch version is required")
    parts = _version(dict(zip(("major", "minor", "patch"), map(int, version.split(".")))))
    try:
        from ceg import CEG, ClaimRef
        from core import CoreError, Id, IdKind, Version
    except ImportError as exc:
        raise CEGSnapshotError("Run the exporter in the optional CEG-configured environment") from exc
    try:
        with tempfile.TemporaryDirectory(prefix="howgwartz-ceg-") as temporary:
            backup = Path(temporary) / "snapshot.sqlite3"
            with sqlite3.connect(source_path.resolve().as_uri() + "?mode=ro", uri=True) as source:
                with sqlite3.connect(backup) as target:
                    source.backup(target)
            with CEG(backup) as graph:
                claim = graph.get_claim_revision(ClaimRef(Id(IdKind.CLAIM, claim_id), Version(**parts)))
                evidence = []
                for bundle in claim.evidence:
                    item = bundle.evidence
                    evidence.append({
                        **_reference(item), "provenance_ref": item.provenance.record.value,
                        "observation_ref": _reference(bundle.observation),
                        "observation_provenance_ref": bundle.observation.provenance.record.value,
                        "source_id": item.link.source.value, "source_label": bundle.source_label,
                        "direction_declared": item.direction.value if item.direction else None,
                        "copies_ref": {"id": item.link.copies.value, "version": _plain(item.link.copies_version)} if item.link.copies else None,
                    })
                record = {
                    "format": RECORD_FORMAT,
                    "claim": {**_reference(claim), "subject": claim.subject, "predicate": claim.predicate,
                              "object": claim.object, "recorded_at": claim.timestamp.isoformat(),
                              "provenance_ref": claim.provenance.record.value},
                    "context": _plain(claim.context), "evidence_references": evidence,
                    "dependency_references": [_reference(reference) for reference in claim.dependencies],
                }
    except (CoreError, ValueError, KeyError, sqlite3.Error) as exc:
        raise CEGSnapshotError("Exact CEG revision unavailable; latest-version fallback is forbidden") from exc
    _record(record)
    return json.loads(canonical(record))


def export_ceg_snapshot(database: str | Path, claim_id: str, version: str, publication: dict[str, Any]) -> dict[str, Any]:
    """Export only projection explicitly approved by its exact record digest."""
    record = snapshot_claim(database, claim_id, version)
    return validate_ceg_snapshot({
        "format": SNAPSHOT_FORMAT, "purpose": "public_educational_reference",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "record_sha256": digest(record), "record": record, "publication": publication,
        "status": {"scientific_approval": "not_assessed", "current_freshness": "not_checked", "reasoning": "not_exported"},
        "limitations": [
            "Exact saved revision; current status and dependencies are not checked.",
            "Publication rights and evidence directions are declarations, not verified truth or ownership.",
            "The projection excludes raw observations, artifacts, provenance notes and reasoning outputs.",
            "A content hash detects changes but does not authenticate the author or exporter.",
        ],
    })
