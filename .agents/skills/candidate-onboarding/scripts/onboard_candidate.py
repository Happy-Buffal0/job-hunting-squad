from __future__ import annotations

import argparse
import copy
import hashlib
import json
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class OnboardingError(ValueError):
    """Raised when onboarding input or private state is invalid."""


STRING_LIST_FIELDS = (
    "summary",
    "expertise",
    "technical_skills",
    "languages",
    "career_interests",
    "open_questions",
)
SECTION_ORDER = [
    "summary",
    "expertise",
    "technical_skills",
    "experience",
    "education",
    "certifications",
    "languages",
]


def load_object(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise OnboardingError(f"Cannot read valid JSON from {path}: {error}") from error
    if not isinstance(payload, dict):
        raise OnboardingError(f"Expected one JSON object in {path}")
    return payload


def write_object(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def require_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise OnboardingError(f"{label} must be a non-empty string")
    return value.strip()


def normalize_string_list(value: Any, label: str) -> list[str]:
    if not isinstance(value, list):
        raise OnboardingError(f"{label} must be an array")
    normalized = [require_text(item, f"{label} item") for item in value]
    if len(set(normalized)) != len(normalized):
        raise OnboardingError(f"{label} must not contain duplicates")
    return normalized


def normalize_candidate(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise OnboardingError("candidate must be an object")
    candidate = copy.deepcopy(value)
    candidate["name"] = require_text(candidate.get("name"), "candidate.name")
    links = candidate.get("links", [])
    if not isinstance(links, list) or not all(isinstance(item, dict) for item in links):
        raise OnboardingError("candidate.links must be an array of objects")
    for index, link in enumerate(links):
        require_text(link.get("label"), f"candidate.links[{index}].label")
        require_text(link.get("url"), f"candidate.links[{index}].url")
    candidate["links"] = links
    candidate.pop("evidence_ids", None)
    return candidate


def normalize_object_list(
    value: Any,
    label: str,
    required_fields: tuple[str, ...],
) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise OnboardingError(f"{label} must be an array")
    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise OnboardingError(f"{label}[{index}] must be an object")
        record = copy.deepcopy(item)
        for field in required_fields:
            record[field] = require_text(record.get(field), f"{label}[{index}].{field}")
        record.pop("evidence_ids", None)
        normalized.append(record)
    return normalized


def normalize_draft(draft: dict[str, Any]) -> dict[str, Any]:
    if draft.get("schema_version") != "1.0":
        raise OnboardingError("draft.schema_version must be '1.0'")
    normalized: dict[str, Any] = {
        "schema_version": "1.0",
        "candidate": normalize_candidate(draft.get("candidate")),
    }
    for field in STRING_LIST_FIELDS:
        normalized[field] = normalize_string_list(draft.get(field, []), field)

    normalized["experience"] = normalize_object_list(
        draft.get("experience", []),
        "experience",
        ("title", "organization"),
    )
    for index, experience in enumerate(normalized["experience"]):
        experience["bullets"] = normalize_string_list(
            experience.get("bullets", []),
            f"experience[{index}].bullets",
        )
    normalized["education"] = normalize_object_list(
        draft.get("education", []),
        "education",
        ("credential", "institution"),
    )
    normalized["certifications"] = normalize_object_list(
        draft.get("certifications", []),
        "certifications",
        ("text",),
    )
    return normalized


def json_hash(payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_preview(
    draft: dict[str, Any],
    source_cv: Path,
    created_at: str,
) -> dict[str, Any]:
    normalized = normalize_draft(draft)
    source = source_cv.expanduser().resolve()
    if not source.is_file():
        raise OnboardingError(f"Source CV does not exist: {source}")
    return {
        "schema_version": "1.0",
        "preview_type": "candidate_onboarding",
        "status": "candidate_approval_required",
        "created_at": created_at,
        "draft_hash": json_hash(normalized),
        "source": {
            "path": str(source),
            "filename": source.name,
            "sha256": file_hash(source),
        },
        "draft": normalized,
    }


def evidence_item(
    evidence_id: str,
    category: str,
    statement: str,
    attributes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "id": evidence_id,
        "category": category,
        "statement": statement,
        "source": {"source_id": "SRC-CV-001"},
        "approved": True,
    }
    if attributes:
        record["attributes"] = attributes
    return {
        "id": evidence_id,
        "status": "active",
        "current_revision": 1,
        "revisions": [{"revision": 1, "record": record}],
    }


def build_initial_files(
    preview: dict[str, Any],
    approved_by: str,
    approved_at: str,
    stored_source_path: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if preview.get("preview_type") != "candidate_onboarding":
        raise OnboardingError("Unsupported preview type")
    if preview.get("status") != "candidate_approval_required":
        raise OnboardingError("Preview is not awaiting candidate approval")
    if not isinstance(preview.get("draft"), dict):
        raise OnboardingError("Preview draft must be an object")
    draft = normalize_draft(preview["draft"])
    if preview.get("draft_hash") != json_hash(draft):
        raise OnboardingError("Preview draft changed after it was generated")

    evidence: list[dict[str, Any]] = []
    baseline: list[str] = []

    def add(
        evidence_id: str,
        category: str,
        statement: str,
        attributes: dict[str, Any] | None = None,
    ) -> str:
        evidence.append(evidence_item(evidence_id, category, statement, attributes))
        baseline.append(evidence_id)
        return evidence_id

    candidate = copy.deepcopy(draft["candidate"])
    candidate_id = add(
        "E-CONTACT-001",
        "identity_and_contact",
        f"Candidate identity and contact details for {candidate['name']}.",
        copy.deepcopy(candidate),
    )
    candidate["evidence_ids"] = [candidate_id]
    profile: dict[str, Any] = {"candidate": candidate}

    simple_fields = {
        "summary": ("E-SUMMARY", "professional_summary"),
        "expertise": ("E-EXPERTISE", "expertise"),
        "technical_skills": ("E-TECH", "technical_skill"),
        "languages": ("E-LANG", "language"),
        "career_interests": ("E-INTEREST", "career_preference"),
    }
    for field, (prefix, category) in simple_fields.items():
        values = []
        for index, text in enumerate(draft[field], start=1):
            evidence_id = add(f"{prefix}-{index:03d}", category, text, {"text": text})
            values.append({"text": text, "evidence_ids": [evidence_id]})
        profile[field] = values

    experiences = []
    achievement_number = 0
    for index, item in enumerate(draft["experience"], start=1):
        role = copy.deepcopy(item)
        bullets = role.pop("bullets")
        role_id = add(
            f"E-ROLE-{index:03d}",
            "experience_role",
            f"{role['title']} at {role['organization']}.",
            copy.deepcopy(role),
        )
        role["evidence_ids"] = [role_id]
        role["bullets"] = []
        for bullet in bullets:
            achievement_number += 1
            achievement_id = add(
                f"E-ACHIEVEMENT-{achievement_number:03d}",
                "experience_achievement",
                bullet,
                {"role_evidence_id": role_id},
            )
            role["bullets"].append(
                {"text": bullet, "evidence_ids": [achievement_id]}
            )
        experiences.append(role)
    profile["experience"] = experiences

    education = []
    for index, item in enumerate(draft["education"], start=1):
        record = copy.deepcopy(item)
        evidence_id = add(
            f"E-EDU-{index:03d}",
            "education",
            f"{record['credential']} at {record['institution']}.",
            copy.deepcopy(record),
        )
        record["evidence_ids"] = [evidence_id]
        education.append(record)
    profile["education"] = education

    certifications = []
    for index, item in enumerate(draft["certifications"], start=1):
        record = copy.deepcopy(item)
        evidence_id = add(
            f"E-CERT-{index:03d}",
            "certification",
            record["text"],
            copy.deepcopy(record),
        )
        record["evidence_ids"] = [evidence_id]
        certifications.append(record)
    profile["certifications"] = certifications
    profile["open_questions"] = copy.deepcopy(draft["open_questions"])

    approval = {
        "status": "approved",
        "approved_at": approved_at,
        "approved_by": approved_by,
    }
    source = preview.get("source")
    if not isinstance(source, dict):
        raise OnboardingError("Preview source must be an object")
    pool = {
        "schema_version": "1.0",
        "pool_id": "POOL-CANDIDATE-EVIDENCE",
        "profile_id": "PROFILE-CANDIDATE",
        "created_at": approved_at,
        "updated_at": approved_at,
        "latest_profile_version_id": "PROFILE-CANDIDATE-V001",
        "snapshot_sequence": 1,
        "latest_snapshot": {
            "derived_from_profile_version_id": None,
            "created_at": approved_at,
            "approval": approval,
        },
        "sources": [
            {
                "id": "SRC-CV-001",
                "type": "raw_cv",
                "captured_at": approved_at,
                "filename": source.get("filename"),
                "path": stored_source_path,
                "sha256": source.get("sha256"),
            }
        ],
        "canonical_profile": profile,
        "evidence": evidence,
        "change_history": [
            {
                "change_type": "candidate_onboarding",
                "approved_at": approved_at,
                "approved_by": approved_by,
                "source_id": "SRC-CV-001",
                "preview_draft_hash": preview["draft_hash"],
            }
        ],
    }
    role_profile = {
        "schema_version": "1.0",
        "role_profile_id": "ROLE-GENERAL",
        "role_profile_version_id": "ROLE-GENERAL-V001",
        "display_name": "General",
        "title_aliases": [],
        "is_fallback": True,
        "approval": approval,
        "baseline_evidence_ids": baseline,
        "section_order": SECTION_ORDER,
    }
    return pool, role_profile


def init_data_dir(data_dir: Path) -> None:
    root = data_dir.expanduser().resolve()
    if root.exists() and not root.is_dir():
        raise OnboardingError(f"Data path is not a directory: {root}")
    for relative in (
        "candidate/proposals",
        "candidate/role-profiles",
        "candidate/sources",
        "applications",
        "output",
    ):
        (root / relative).mkdir(parents=True, exist_ok=True)


def approve_preview(
    preview: dict[str, Any],
    data_dir: Path,
    approved_by: str,
    approved_at: str,
) -> tuple[Path, Path, Path]:
    root = data_dir.expanduser().resolve()
    candidate_dir = root / "candidate"
    pool_path = candidate_dir / "candidate-evidence-pool.json"
    role_path = candidate_dir / "role-profiles" / "general.json"
    source = preview.get("source")
    if not isinstance(source, dict):
        raise OnboardingError("Preview source must be an object")
    source_cv = Path(require_text(source.get("path"), "preview.source.path"))
    if not source_cv.is_file():
        raise OnboardingError(f"Source CV does not exist: {source_cv}")
    if file_hash(source_cv) != source.get("sha256"):
        raise OnboardingError("Source CV changed after the preview was generated")
    source_name = require_text(source.get("filename"), "preview.source.filename")
    if Path(source_name).name != source_name:
        raise OnboardingError("preview.source.filename must be a plain filename")
    source_path = candidate_dir / "sources" / source_name

    for path in (pool_path, role_path):
        if path.exists():
            raise OnboardingError(f"Refusing to overwrite existing onboarding data: {path}")
    if source_path.exists() and source_path.resolve() != source_cv.resolve():
        raise OnboardingError(f"Refusing to overwrite existing source CV: {source_path}")

    stored_source = source_path.relative_to(candidate_dir).as_posix()
    pool, role_profile = build_initial_files(
        preview,
        approved_by,
        approved_at,
        stored_source,
    )
    init_data_dir(root)
    if source_path.resolve() != source_cv.resolve():
        shutil.copy2(source_cv, source_path)
    write_object(role_path, role_profile)
    write_object(pool_path, pool)
    return pool_path, role_path, source_path


def now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Create the first approved candidate evidence pool from an existing CV."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init-data-dir")
    init_parser.add_argument("data_dir", type=Path)

    preview_parser = subparsers.add_parser("preview")
    preview_parser.add_argument("draft", type=Path)
    preview_parser.add_argument("source_cv", type=Path)
    preview_parser.add_argument("output", type=Path)
    preview_parser.add_argument("--created-at")

    approve_parser = subparsers.add_parser("approve")
    approve_parser.add_argument("preview", type=Path)
    approve_parser.add_argument("data_dir", type=Path)
    approve_parser.add_argument("--approved-by", required=True)
    approve_parser.add_argument("--approved-at")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "init-data-dir":
            init_data_dir(args.data_dir)
            print(f"Initialized private data directory: {args.data_dir.resolve()}")
        elif args.command == "preview":
            preview = create_preview(
                load_object(args.draft),
                args.source_cv,
                args.created_at or now_iso(),
            )
            write_object(args.output, preview)
            print(f"Candidate approval required: {args.output.resolve()}")
        elif args.command == "approve":
            pool, role, source = approve_preview(
                load_object(args.preview),
                args.data_dir,
                require_text(args.approved_by, "approved_by"),
                args.approved_at or now_iso(),
            )
            print(f"Created evidence pool: {pool}")
            print(f"Created fallback role profile: {role}")
            print(f"Stored source CV: {source}")
    except OnboardingError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
