"""Manage a revisioned evidence pool, role profiles, and candidate contexts."""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import tempfile
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any


class EvidenceError(RuntimeError):
    """Raised when evidence data violates the pool contract."""


def load_object(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise EvidenceError(f"Cannot read valid JSON from {path}: {error}") from error
    if not isinstance(payload, dict):
        raise EvidenceError(f"Expected a JSON object in {path}")
    return payload


def write_object_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, delete=False, newline="\n"
        ) as handle:
            temporary_name = handle.name
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    finally:
        if temporary_name and Path(temporary_name).exists():
            Path(temporary_name).unlink()


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def require_string(payload: dict[str, Any], key: str, context: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise EvidenceError(f"{context}.{key} must be a non-empty string")
    return value


def evidence_references(value: Any) -> set[str]:
    references: set[str] = set()
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "evidence_ids":
                if not isinstance(child, list) or not all(isinstance(item, str) for item in child):
                    raise EvidenceError("Every evidence_ids value must be a list of strings")
                references.update(child)
            else:
                references.update(evidence_references(child))
    elif isinstance(value, list):
        for child in value:
            references.update(evidence_references(child))
    return references


def source_ids(record: dict[str, Any]) -> set[str]:
    source = record.get("source")
    if not isinstance(source, dict):
        raise EvidenceError(f"Evidence {record.get('id')} must contain a source object")
    identifiers: set[str] = set()
    singular = source.get("source_id")
    plural = source.get("source_ids")
    if isinstance(singular, str):
        identifiers.add(singular)
    if isinstance(plural, list) and all(isinstance(item, str) for item in plural):
        identifiers.update(plural)
    if not identifiers:
        raise EvidenceError(f"Evidence {record.get('id')} must cite at least one source ID")
    return identifiers


def validate_evidence_record(record: dict[str, Any], known_sources: set[str]) -> None:
    evidence_id = require_string(record, "id", "evidence")
    require_string(record, "category", evidence_id)
    require_string(record, "statement", evidence_id)
    missing_sources = source_ids(record) - known_sources
    if missing_sources:
        raise EvidenceError(
            f"Evidence {evidence_id} cites unknown sources: {sorted(missing_sources)}"
        )
    if not isinstance(record.get("approved"), bool):
        raise EvidenceError(f"Evidence {evidence_id}.approved must be boolean")
    attributes = record.get("attributes")
    if attributes is not None and not isinstance(attributes, dict):
        raise EvidenceError(f"Evidence {evidence_id}.attributes must be an object when present")


def validate_context(context: dict[str, Any]) -> None:
    if context.get("schema_version") != "1.0":
        raise EvidenceError("Candidate context schema_version must be '1.0'")
    if context.get("context_type") != "candidate_context":
        raise EvidenceError("Candidate context_type must be 'candidate_context'")
    require_string(context, "context_id", "context")
    pool_snapshot = context.get("pool_snapshot")
    if not isinstance(pool_snapshot, dict):
        raise EvidenceError("Candidate context pool_snapshot must be an object")
    require_string(pool_snapshot, "pool_id", "context.pool_snapshot")
    require_string(pool_snapshot, "version_id", "context.pool_snapshot")
    approval = context.get("approval")
    if not isinstance(approval, dict) or approval.get("status") != "approved":
        raise EvidenceError("Candidate context must be approved")
    candidate = context.get("candidate")
    if not isinstance(candidate, dict):
        raise EvidenceError("Candidate context candidate must be an object")
    sources = context.get("sources")
    evidence = context.get("evidence")
    if not isinstance(sources, list) or not isinstance(evidence, list):
        raise EvidenceError("Candidate context sources and evidence must be arrays")
    known_sources = {require_string(item, "id", "source") for item in sources}
    if len(known_sources) != len(sources):
        raise EvidenceError("Candidate context source IDs must be unique")
    records: dict[str, dict[str, Any]] = {}
    for item in evidence:
        if not isinstance(item, dict):
            raise EvidenceError("Candidate context evidence items must be objects")
        validate_evidence_record(item, known_sources)
        evidence_id = item["id"]
        if evidence_id in records:
            raise EvidenceError(f"Duplicate evidence ID: {evidence_id}")
        records[evidence_id] = item
    approved_ids = {
        evidence_id for evidence_id, record in records.items() if record["approved"]
    }
    unresolved = evidence_references(candidate) - approved_ids
    if unresolved:
        raise EvidenceError(
            f"Candidate context references unavailable evidence: {sorted(unresolved)}"
        )


def profile_sequence(profile_version_id: str) -> int:
    match = re.fullmatch(r".+-V(?P<sequence>\d+)", profile_version_id)
    if not match:
        raise EvidenceError(f"Unsupported profile version ID: {profile_version_id}")
    return int(match.group("sequence"))


def next_profile_version(profile_version_id: str) -> str:
    match = re.fullmatch(r"(?P<prefix>.+-V)(?P<sequence>\d+)", profile_version_id)
    if not match:
        raise EvidenceError(f"Unsupported profile version ID: {profile_version_id}")
    width = len(match.group("sequence"))
    return f"{match.group('prefix')}{int(match.group('sequence')) + 1:0{width}d}"


def current_records(pool: dict[str, Any], *, active_only: bool = True) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for item in pool["evidence"]:
        if active_only and item["status"] != "active":
            continue
        current = item["current_revision"]
        revision = next(
            (entry for entry in item["revisions"] if entry["revision"] == current), None
        )
        if revision is None:
            raise EvidenceError(f"Evidence {item['id']} has no current revision {current}")
        records[item["id"]] = revision["record"]
    return records


def validate_pool(pool: dict[str, Any]) -> None:
    if pool.get("schema_version") != "1.0":
        raise EvidenceError("Evidence pool schema_version must be '1.0'")
    for key in ("pool_id", "profile_id", "latest_profile_version_id"):
        require_string(pool, key, "pool")
    if not isinstance(pool.get("snapshot_sequence"), int):
        raise EvidenceError("pool.snapshot_sequence must be an integer")
    if pool["snapshot_sequence"] != profile_sequence(pool["latest_profile_version_id"]):
        raise EvidenceError("snapshot_sequence does not match latest_profile_version_id")
    for key in ("latest_snapshot", "canonical_profile"):
        if not isinstance(pool.get(key), dict):
            raise EvidenceError(f"pool.{key} must be an object")
    for key in ("sources", "evidence", "change_history"):
        if not isinstance(pool.get(key), list):
            raise EvidenceError(f"pool.{key} must be an array")
    known_sources = {require_string(item, "id", "source") for item in pool["sources"]}
    if len(known_sources) != len(pool["sources"]):
        raise EvidenceError("Pool source IDs must be unique")
    evidence_ids: set[str] = set()
    active_approved: set[str] = set()
    for item in pool["evidence"]:
        if not isinstance(item, dict):
            raise EvidenceError("Pool evidence items must be objects")
        evidence_id = require_string(item, "id", "pool evidence")
        if evidence_id in evidence_ids:
            raise EvidenceError(f"Duplicate pool evidence ID: {evidence_id}")
        evidence_ids.add(evidence_id)
        if item.get("status") not in {"active", "superseded", "revoked"}:
            raise EvidenceError(f"Unsupported lifecycle status for {evidence_id}")
        revisions = item.get("revisions")
        if not isinstance(revisions, list) or not revisions:
            raise EvidenceError(f"Evidence {evidence_id} must have revisions")
        revision_numbers: set[int] = set()
        for revision in revisions:
            if not isinstance(revision, dict) or not isinstance(revision.get("revision"), int):
                raise EvidenceError(f"Evidence {evidence_id} contains an invalid revision")
            if revision["revision"] in revision_numbers:
                raise EvidenceError(f"Evidence {evidence_id} has duplicate revision numbers")
            revision_numbers.add(revision["revision"])
            record = revision.get("record")
            if not isinstance(record, dict) or record.get("id") != evidence_id:
                raise EvidenceError(f"Evidence {evidence_id} revision record ID must match")
            validate_evidence_record(record, known_sources)
        if item.get("current_revision") not in revision_numbers:
            raise EvidenceError(f"Evidence {evidence_id} current revision is unavailable")
        current = next(
            revision["record"]
            for revision in revisions
            if revision["revision"] == item["current_revision"]
        )
        if item["status"] == "active":
            if current.get("approved") is not True:
                raise EvidenceError(f"Active evidence {evidence_id} must be approved")
            active_approved.add(evidence_id)
        if item["status"] == "superseded" and not isinstance(item.get("superseded_by"), str):
            raise EvidenceError(f"Superseded evidence {evidence_id} needs superseded_by")
    unresolved = evidence_references(pool["canonical_profile"]) - active_approved
    if unresolved:
        raise EvidenceError(
            f"Canonical profile references unavailable evidence: {sorted(unresolved)}"
        )


def validate_role_profile(
    role_profile: dict[str, Any], pool: dict[str, Any] | None = None
) -> None:
    """Validate a lightweight, evidence-referencing role profile."""
    if role_profile.get("schema_version") != "1.0":
        raise EvidenceError("Role profile schema_version must be '1.0'")
    role_profile_id = require_string(role_profile, "role_profile_id", "role profile")
    require_string(role_profile, "role_profile_version_id", role_profile_id)
    require_string(role_profile, "display_name", role_profile_id)
    aliases = role_profile.get("title_aliases")
    if not isinstance(aliases, list) or not all(
        isinstance(alias, str) and alias.strip() for alias in aliases
    ):
        raise EvidenceError(f"{role_profile_id}.title_aliases must be an array of strings")
    if len({normalize_title(alias) for alias in aliases}) != len(aliases):
        raise EvidenceError(f"{role_profile_id}.title_aliases must be unique")
    fallback = role_profile.get("is_fallback", False)
    if not isinstance(fallback, bool):
        raise EvidenceError(f"{role_profile_id}.is_fallback must be boolean")
    if not aliases and not fallback:
        raise EvidenceError(f"{role_profile_id} needs a title alias or is_fallback=true")
    approval = role_profile.get("approval")
    if not isinstance(approval, dict) or approval.get("status") != "approved":
        raise EvidenceError(f"{role_profile_id} must be approved")
    baseline = role_profile.get("baseline_evidence_ids")
    if not isinstance(baseline, list) or not all(
        isinstance(evidence_id, str) and evidence_id for evidence_id in baseline
    ):
        raise EvidenceError(
            f"{role_profile_id}.baseline_evidence_ids must be an array of strings"
        )
    if len(set(baseline)) != len(baseline):
        raise EvidenceError(f"{role_profile_id}.baseline_evidence_ids must be unique")
    section_order = role_profile.get("section_order", [])
    if not isinstance(section_order, list) or not all(
        isinstance(section, str) and section for section in section_order
    ):
        raise EvidenceError(f"{role_profile_id}.section_order must be an array of strings")
    if pool is not None:
        validate_pool(pool)
        unavailable = set(baseline) - set(current_records(pool))
        if unavailable:
            raise EvidenceError(
                f"{role_profile_id} references unavailable evidence: {sorted(unavailable)}"
            )


def normalize_title(value: str) -> str:
    """Normalize a role title for portable alias matching."""
    normalized = unicodedata.normalize("NFKC", value).casefold()
    normalized = re.sub(r"[^\w]+", " ", normalized, flags=re.UNICODE)
    return " ".join(normalized.split())


def resolve_role_profile(
    title: str, role_profiles: list[dict[str, Any]], pool: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Resolve one role profile by longest whole-alias match, with one fallback."""
    normalized_title = normalize_title(title)
    if not normalized_title:
        raise EvidenceError("Job title must be a non-empty string")
    matches: list[tuple[int, dict[str, Any]]] = []
    fallbacks: list[dict[str, Any]] = []
    for role_profile in role_profiles:
        validate_role_profile(role_profile, pool)
        if role_profile.get("is_fallback"):
            fallbacks.append(role_profile)
        for alias in role_profile["title_aliases"]:
            normalized_alias = normalize_title(alias)
            padded_title = f" {normalized_title} "
            if normalized_alias and f" {normalized_alias} " in padded_title:
                exact_bonus = 10_000 if normalized_alias == normalized_title else 0
                matches.append((exact_bonus + len(normalized_alias), role_profile))
    if matches:
        best_score = max(score for score, _ in matches)
        best = {
            profile["role_profile_id"]: profile
            for score, profile in matches
            if score == best_score
        }
        if len(best) != 1:
            raise EvidenceError(
                f"Ambiguous role profile for {title!r}: {sorted(best)}"
            )
        return next(iter(best.values()))
    if len(fallbacks) != 1:
        raise EvidenceError(
            "Role profiles require exactly one fallback when no title alias matches"
        )
    return fallbacks[0]


def collect_evidence_ids(value: Any) -> set[str]:
    """Collect candidate evidence references from an evidence map or writer artifact."""
    identifiers: set[str] = set()
    if isinstance(value, dict):
        for key, child in value.items():
            if key in {"evidence_ids", "candidate_evidence_ids"}:
                if not isinstance(child, list) or not all(
                    isinstance(item, str) for item in child
                ):
                    raise EvidenceError(f"{key} must be an array of strings")
                identifiers.update(child)
            else:
                identifiers.update(collect_evidence_ids(child))
    elif isinstance(value, list):
        for child in value:
            identifiers.update(collect_evidence_ids(child))
    return identifiers


def materialize_context(
    pool: dict[str, Any],
    role_profile: dict[str, Any],
    *,
    application_id: str | None = None,
    extra_evidence_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Build a compact application context from a pool and role profile."""
    validate_pool(pool)
    validate_role_profile(role_profile, pool)
    records = current_records(pool)
    candidate = pool["canonical_profile"].get("candidate")
    if not isinstance(candidate, dict):
        raise EvidenceError("pool.canonical_profile.candidate must be an object")
    selected = set(role_profile["baseline_evidence_ids"])
    selected.update(evidence_references(candidate))
    selected.update(extra_evidence_ids or set())
    unavailable = selected - set(records)
    if unavailable:
        raise EvidenceError(
            f"Candidate context references unavailable evidence: {sorted(unavailable)}"
        )
    selected_records = [
        copy.deepcopy(records[item["id"]])
        for item in pool["evidence"]
        if item["id"] in selected
    ]
    selected_sources: set[str] = set()
    for record in selected_records:
        selected_sources.update(source_ids(record))
    snapshot = pool["latest_snapshot"]
    context: dict[str, Any] = {
        "schema_version": "1.0",
        "context_type": "candidate_context",
        "context_id": (
            f"CTX-{application_id}"
            if application_id
            else f"CTX-{role_profile['role_profile_id']}"
        ),
        "created_at": snapshot["created_at"],
        "approval": copy.deepcopy(snapshot["approval"]),
        "pool_snapshot": {
            "pool_id": pool["pool_id"],
            "snapshot_sequence": pool["snapshot_sequence"],
            "version_id": pool["latest_profile_version_id"],
        },
        "role_profile": {
            "role_profile_id": role_profile["role_profile_id"],
            "role_profile_version_id": role_profile["role_profile_version_id"],
            "display_name": role_profile["display_name"],
            "section_order": copy.deepcopy(role_profile.get("section_order", [])),
        },
        "sources": [
            copy.deepcopy(source)
            for source in pool["sources"]
            if source["id"] in selected_sources
        ],
        "candidate": copy.deepcopy(candidate),
        "evidence": selected_records,
    }
    if application_id:
        context["application_id"] = application_id
    validate_context(context)
    return context


def decode_pointer(path: str) -> list[str]:
    if not path.startswith("/"):
        raise EvidenceError(f"JSON pointer must start with '/': {path}")
    return [part.replace("~1", "/").replace("~0", "~") for part in path[1:].split("/")]


def apply_projection_patch(document: dict[str, Any], patch: dict[str, Any]) -> None:
    operation = patch.get("op")
    path = patch.get("path")
    if operation not in {"add", "replace", "remove"} or not isinstance(path, str):
        raise EvidenceError("Projection patches require add, replace, or remove and a path")
    parts = decode_pointer(path)
    if not parts:
        raise EvidenceError("Projection patches cannot replace the canonical projection root")
    parent: Any = document
    for part in parts[:-1]:
        if isinstance(parent, dict) and part in parent:
            parent = parent[part]
        elif isinstance(parent, list) and part.isdigit() and int(part) < len(parent):
            parent = parent[int(part)]
        else:
            raise EvidenceError(f"Projection patch path does not exist: {path}")
    final = parts[-1]
    if isinstance(parent, list):
        if operation == "add" and final == "-":
            parent.append(copy.deepcopy(patch.get("value")))
            return
        if not final.isdigit() or int(final) >= len(parent):
            raise EvidenceError(f"Projection patch list index is unavailable: {path}")
        index = int(final)
        if operation == "add":
            parent.insert(index, copy.deepcopy(patch.get("value")))
        elif operation == "replace":
            if "value" not in patch:
                raise EvidenceError(f"Replace patch requires value: {path}")
            parent[index] = copy.deepcopy(patch["value"])
        else:
            parent.pop(index)
        return
    if not isinstance(parent, dict):
        raise EvidenceError(f"Projection patch parent is not a container: {path}")
    if operation == "add":
        if "value" not in patch:
            raise EvidenceError(f"Add patch requires value: {path}")
        parent[final] = copy.deepcopy(patch["value"])
    elif operation == "replace":
        if final not in parent or "value" not in patch:
            raise EvidenceError(f"Replace patch target or value is unavailable: {path}")
        parent[final] = copy.deepcopy(patch["value"])
    else:
        if final not in parent:
            raise EvidenceError(f"Remove patch target is unavailable: {path}")
        del parent[final]


def validate_proposal_shape(pool: dict[str, Any], proposal: dict[str, Any]) -> None:
    validate_pool(pool)
    if proposal.get("schema_version") != "1.0":
        raise EvidenceError("Proposal schema_version must be '1.0'")
    if "profile_patches" in proposal:
        raise EvidenceError(
            "Proposal uses obsolete profile_patches; use projection_patches"
        )
    proposal_id = require_string(proposal, "proposal_id", "proposal")
    require_string(proposal, "captured_at", proposal_id)
    source = proposal.get("source")
    if not isinstance(source, dict):
        raise EvidenceError("Proposal source must be an object")
    source_id = require_string(source, "id", "proposal source")
    if source.get("type") != "user_confirmation":
        raise EvidenceError("Proposal source type must be user_confirmation")
    if source_id in {item["id"] for item in pool["sources"]}:
        raise EvidenceError(f"Proposal source already exists: {source_id}")
    if any(item.get("proposal_id") == proposal_id for item in pool["change_history"]):
        raise EvidenceError(f"Proposal was already applied: {proposal_id}")
    changes = proposal.get("evidence_changes")
    patches = proposal.get("projection_patches", [])
    if not isinstance(changes, list) or not changes:
        raise EvidenceError("Proposal must contain at least one evidence change")
    if not isinstance(patches, list):
        raise EvidenceError("Proposal projection_patches must be an array")


def project_approved_pool(
    pool: dict[str, Any], proposal: dict[str, Any], approved_by: str, approved_at: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    validate_proposal_shape(pool, proposal)
    projected = copy.deepcopy(pool)
    projected["sources"].append(copy.deepcopy(proposal["source"]))
    by_id = {item["id"]: item for item in projected["evidence"]}
    created_ids: set[str] = set()
    changed_ids: list[str] = []
    for change in proposal["evidence_changes"]:
        if not isinstance(change, dict):
            raise EvidenceError("Evidence changes must be objects")
        action = change.get("action")
        evidence_id = require_string(change, "evidence_id", "evidence change")
        if evidence_id in changed_ids:
            raise EvidenceError(f"Proposal changes evidence more than once: {evidence_id}")
        changed_ids.append(evidence_id)
        if action in {"create", "revise"}:
            record = change.get("record")
            if not isinstance(record, dict):
                raise EvidenceError(f"{action} change for {evidence_id} needs a record")
            record = copy.deepcopy(record)
            record["id"] = evidence_id
            if record.get("approved") not in {None, False}:
                raise EvidenceError(f"Proposed evidence {evidence_id} must not be pre-approved")
            record["approved"] = True
            if proposal["source"]["id"] not in source_ids(record):
                raise EvidenceError(
                    f"Proposed evidence {evidence_id} must cite the proposal source"
                )
            validate_evidence_record(record, {item["id"] for item in projected["sources"]})
            if action == "create":
                if evidence_id in by_id:
                    raise EvidenceError(f"Cannot create existing evidence: {evidence_id}")
                item = {
                    "id": evidence_id,
                    "status": "active",
                    "current_revision": 1,
                    "revisions": [{"revision": 1, "record": record}],
                }
                projected["evidence"].append(item)
                by_id[evidence_id] = item
                created_ids.add(evidence_id)
            else:
                if evidence_id not in by_id or by_id[evidence_id]["status"] != "active":
                    raise EvidenceError(f"Cannot revise unavailable evidence: {evidence_id}")
                item = by_id[evidence_id]
                revision_number = max(entry["revision"] for entry in item["revisions"]) + 1
                item["revisions"].append({"revision": revision_number, "record": record})
                item["current_revision"] = revision_number
        elif action == "revoke":
            if evidence_id not in by_id or by_id[evidence_id]["status"] != "active":
                raise EvidenceError(f"Cannot revoke unavailable evidence: {evidence_id}")
            by_id[evidence_id]["status"] = "revoked"
            by_id[evidence_id]["revoked_at"] = approved_at
        elif action == "supersede":
            superseded_by = require_string(change, "superseded_by", evidence_id)
            if evidence_id not in by_id or by_id[evidence_id]["status"] != "active":
                raise EvidenceError(f"Cannot supersede unavailable evidence: {evidence_id}")
            by_id[evidence_id]["status"] = "superseded"
            by_id[evidence_id]["superseded_by"] = superseded_by
            by_id[evidence_id]["superseded_at"] = approved_at
        else:
            raise EvidenceError(f"Unsupported evidence action for {evidence_id}: {action}")
    for patch in proposal.get("projection_patches", []):
        if not isinstance(patch, dict):
            raise EvidenceError("Projection patches must be objects")
        apply_projection_patch(projected["canonical_profile"], patch)
    for item in projected["evidence"]:
        replacement = item.get("superseded_by")
        if item["status"] == "superseded" and (
            replacement not in by_id or by_id[replacement]["status"] != "active"
        ):
            raise EvidenceError(f"Evidence {item['id']} has unavailable replacement {replacement}")
    previous_version = pool["latest_profile_version_id"]
    new_version = next_profile_version(previous_version)
    projected["updated_at"] = approved_at
    projected["latest_profile_version_id"] = new_version
    projected["snapshot_sequence"] += 1
    projected["latest_snapshot"] = {
        "derived_from_profile_version_id": previous_version,
        "created_at": approved_at,
        "approval": {
            "status": "approved",
            "approved_at": approved_at,
            "approved_by": approved_by,
        },
    }
    projected["change_history"].append(
        {
            "type": "approved_proposal",
            "proposal_id": proposal["proposal_id"],
            "source_id": proposal["source"]["id"],
            "previous_pool_version_id": previous_version,
            "pool_version_id": new_version,
            "evidence_ids": changed_ids,
            "approved_at": approved_at,
            "approved_by": approved_by,
            "rationale": proposal.get("rationale"),
        }
    )
    validate_pool(projected)
    impact = {
        "proposal_id": proposal["proposal_id"],
        "previous_pool_version_id": previous_version,
        "projected_pool_version_id": new_version,
        "source_id": proposal["source"]["id"],
        "evidence_changes": [
            {
                "action": change["action"],
                "evidence_id": change["evidence_id"],
                "statement": change.get("record", {}).get("statement"),
            }
            for change in proposal["evidence_changes"]
        ],
        "projection_patches": copy.deepcopy(proposal.get("projection_patches", [])),
        "created_evidence_ids": sorted(created_ids),
    }
    return projected, {"impact": impact}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate = subparsers.add_parser("validate-pool")
    validate.add_argument("pool", type=Path)
    proposal = subparsers.add_parser("validate-proposal")
    proposal.add_argument("pool", type=Path)
    proposal.add_argument("proposal", type=Path)
    preview = subparsers.add_parser("preview")
    preview.add_argument("pool", type=Path)
    preview.add_argument("proposal", type=Path)
    preview.add_argument("output", type=Path)
    validate_role = subparsers.add_parser("validate-role-profile")
    validate_role.add_argument("pool", type=Path)
    validate_role.add_argument("role_profile", type=Path)
    resolve_role = subparsers.add_parser("resolve-role-profile")
    resolve_role.add_argument("pool", type=Path)
    resolve_role.add_argument("role_profiles", type=Path)
    resolve_role.add_argument("title")
    materialize_role = subparsers.add_parser("materialize-context")
    materialize_role.add_argument("pool", type=Path)
    materialize_role.add_argument("role_profile", type=Path)
    materialize_role.add_argument("output", type=Path)
    materialize_role.add_argument("--application-id")
    materialize_role.add_argument(
        "--evidence-source",
        action="append",
        default=[],
        type=Path,
        help="Evidence map or writer JSON whose candidate evidence references are included",
    )
    approve = subparsers.add_parser("approve")
    approve.add_argument("pool", type=Path)
    approve.add_argument("proposal", type=Path)
    approve.add_argument("--approved-by", required=True)
    approve.add_argument("--approved-at")
    return parser


def run(args: argparse.Namespace) -> int:
    if args.command == "validate-pool":
        pool = load_object(args.pool)
        validate_pool(pool)
        print(f"Valid pool: {pool['latest_profile_version_id']}")
    elif args.command == "validate-proposal":
        pool = load_object(args.pool)
        proposal = load_object(args.proposal)
        project_approved_pool(pool, proposal, "candidate-preview", proposal["captured_at"])
        print(f"Valid proposal: {proposal['proposal_id']}")
    elif args.command == "preview":
        pool = load_object(args.pool)
        proposal = load_object(args.proposal)
        _, preview = project_approved_pool(
            pool, proposal, "candidate-preview", proposal["captured_at"]
        )
        write_object_atomic(args.output, preview)
        print(f"Wrote proposal preview: {args.output}")
    elif args.command == "validate-role-profile":
        pool = load_object(args.pool)
        role_profile = load_object(args.role_profile)
        validate_role_profile(role_profile, pool)
        print(f"Valid role profile: {role_profile['role_profile_version_id']}")
    elif args.command == "resolve-role-profile":
        pool = load_object(args.pool)
        paths = sorted(args.role_profiles.glob("*.json"))
        if not paths:
            raise EvidenceError(f"No role profiles found in {args.role_profiles}")
        selected = resolve_role_profile(
            args.title, [load_object(path) for path in paths], pool
        )
        print(selected["role_profile_id"])
    elif args.command == "materialize-context":
        pool = load_object(args.pool)
        role_profile = load_object(args.role_profile)
        extra_evidence_ids: set[str] = set()
        for source_path in args.evidence_source:
            extra_evidence_ids.update(collect_evidence_ids(load_object(source_path)))
        context = materialize_context(
            pool,
            role_profile,
            application_id=args.application_id,
            extra_evidence_ids=extra_evidence_ids,
        )
        write_object_atomic(args.output, context)
        print(
            f"Materialized {context['context_id']} with "
            f"{len(context['evidence'])} evidence records to {args.output}"
        )
    elif args.command == "approve":
        pool = load_object(args.pool)
        proposal = load_object(args.proposal)
        approved_at = args.approved_at or now_iso()
        projected, _ = project_approved_pool(
            pool, proposal, args.approved_by, approved_at
        )
        write_object_atomic(args.pool, projected)
        print(
            f"Approved {proposal['proposal_id']}; updated pool to "
            f"{projected['latest_profile_version_id']}"
        )
    else:  # pragma: no cover
        raise EvidenceError(f"Unhandled command: {args.command}")
    return 0


def main() -> int:
    parser = build_parser()
    try:
        return run(parser.parse_args())
    except EvidenceError as error:
        parser.exit(2, f"error: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
