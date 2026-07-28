from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SKILL = Path(".agents/skills/candidate-evidence-manager")
SCRIPT = SKILL / "scripts" / "candidate_evidence.py"


def load_module():
    spec = importlib.util.spec_from_file_location("candidate_evidence", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def approved_pool() -> dict:
    records = [
        {
            "id": "E-CONTACT-001",
            "category": "identity_and_contact",
            "statement": "Candidate identity.",
            "source": {"source_id": "SRC-CV-001"},
            "approved": True,
        },
        {
            "id": "E-TECH-001",
            "category": "technical_skill",
            "statement": "SQL",
            "source": {"source_id": "SRC-CV-001"},
            "approved": True,
        },
    ]
    return {
        "schema_version": "1.0",
        "pool_id": "POOL-TEST",
        "profile_id": "PROFILE-TEST",
        "created_at": "2026-07-17",
        "updated_at": "2026-07-17",
        "latest_profile_version_id": "PROFILE-TEST-V001",
        "snapshot_sequence": 1,
        "latest_snapshot": {
            "derived_from_profile_version_id": None,
            "created_at": "2026-07-17",
            "approval": {
                "status": "approved",
                "approved_at": "2026-07-17",
                "approved_by": "candidate",
            },
        },
        "sources": [
            {
                "id": "SRC-CV-001",
                "type": "raw_cv",
                "captured_at": "2026-07-17",
            }
        ],
        "canonical_profile": {
            "candidate": {
                "name": "Candidate",
                "evidence_ids": ["E-CONTACT-001"],
            },
            "technical_skills": [
                {"text": "SQL", "evidence_ids": ["E-TECH-001"]}
            ],
            "open_questions": [],
        },
        "evidence": [
            {
                "id": record["id"],
                "status": "active",
                "current_revision": 1,
                "revisions": [{"revision": 1, "record": record}],
            }
            for record in records
        ],
        "change_history": [],
    }


def python_proposal() -> dict:
    return {
        "schema_version": "1.0",
        "proposal_id": "PROP-2026-001",
        "captured_at": "2026-07-17T12:00:00+02:00",
        "rationale": "Candidate clarified Python project experience.",
        "source": {
            "id": "SRC-USER-001",
            "type": "user_confirmation",
            "captured_at": "2026-07-17",
            "notes": "Candidate supplied project context.",
        },
        "evidence_changes": [
            {
                "action": "create",
                "evidence_id": "E-TECH-002",
                "record": {
                    "category": "technical_skill",
                    "statement": "Used Python for data preparation in a project.",
                    "source": {"source_ids": ["SRC-USER-001"]},
                    "approved": False,
                    "attributes": {
                        "tool": "Python",
                        "experience_type": "project",
                    },
                },
            }
        ],
        "projection_patches": [
            {
                "op": "add",
                "path": "/technical_skills/-",
                "value": {"text": "Python", "evidence_ids": ["E-TECH-002"]},
            }
        ],
    }


def role_profile(
    role_profile_id: str = "ROLE-BUSINESS-ANALYST",
    *,
    aliases: list[str] | None = None,
    fallback: bool = False,
    baseline: list[str] | None = None,
) -> dict:
    return {
        "schema_version": "1.0",
        "role_profile_id": role_profile_id,
        "role_profile_version_id": f"{role_profile_id}-V001",
        "display_name": role_profile_id.removeprefix("ROLE-").replace("-", " ").title(),
        "title_aliases": aliases if aliases is not None else ["Business Analyst"],
        "is_fallback": fallback,
        "approval": {
            "status": "approved",
            "approved_at": "2026-07-17",
            "approved_by": "candidate",
        },
        "baseline_evidence_ids": baseline or [],
        "section_order": ["summary", "experience", "education"],
    }


def test_pool_is_the_only_required_factual_source() -> None:
    module = load_module()
    pool = approved_pool()

    module.validate_pool(pool)
    assert pool["latest_profile_version_id"] == "PROFILE-TEST-V001"
    assert [item["id"] for item in pool["evidence"]] == [
        "E-CONTACT-001",
        "E-TECH-001",
    ]


def test_approved_proposal_updates_pool_without_generating_a_profile() -> None:
    module = load_module()
    projected, preview = module.project_approved_pool(
        approved_pool(),
        python_proposal(),
        "candidate",
        "2026-07-17T13:00:00+02:00",
    )

    assert projected["latest_profile_version_id"] == "PROFILE-TEST-V002"
    assert projected["canonical_profile"]["technical_skills"][-1] == {
        "text": "Python",
        "evidence_ids": ["E-TECH-002"],
    }
    assert module.current_records(projected)["E-TECH-002"]["approved"] is True
    assert preview["impact"]["projected_pool_version_id"] == "PROFILE-TEST-V002"
    assert "projected_profile" not in preview
    assert projected["change_history"][-1]["proposal_id"] == "PROP-2026-001"


def test_proposal_cannot_preapprove_or_reuse_evidence() -> None:
    module = load_module()
    proposal = python_proposal()
    proposal["evidence_changes"][0]["record"]["approved"] = True

    with pytest.raises(module.EvidenceError, match="must not be pre-approved"):
        module.project_approved_pool(
            approved_pool(),
            proposal,
            "candidate",
            "2026-07-17T13:00:00+02:00",
        )

    proposal = python_proposal()
    proposal["evidence_changes"][0]["evidence_id"] = "E-TECH-001"
    with pytest.raises(module.EvidenceError, match="Cannot create existing evidence"):
        module.project_approved_pool(
            approved_pool(),
            proposal,
            "candidate",
            "2026-07-17T13:00:00+02:00",
        )


def test_proposal_rejects_obsolete_profile_patches() -> None:
    module = load_module()
    proposal = python_proposal()
    proposal["profile_patches"] = proposal.pop("projection_patches")

    with pytest.raises(module.EvidenceError, match="obsolete profile_patches"):
        module.project_approved_pool(
            approved_pool(),
            proposal,
            "candidate",
            "2026-07-17T13:00:00+02:00",
        )


def test_cli_has_no_migration_or_full_profile_materialization() -> None:
    module = load_module()
    parser = module.build_parser()
    choices = parser._subparsers._group_actions[0].choices

    assert "migrate" not in choices
    assert "materialize" not in choices
    assert "materialize-context" in choices


def test_role_resolution_and_compact_context_materialization() -> None:
    module = load_module()
    pool = approved_pool()
    analyst = role_profile(baseline=["E-TECH-001"])
    fallback = role_profile("ROLE-GENERAL", aliases=[], fallback=True)

    selected = module.resolve_role_profile(
        "Senior Business Analyst - Data", [fallback, analyst], pool
    )
    assert selected["role_profile_id"] == "ROLE-BUSINESS-ANALYST"
    assert (
        module.resolve_role_profile("Customer Journey Expert", [analyst, fallback], pool)[
            "role_profile_id"
        ]
        == "ROLE-GENERAL"
    )

    context = module.materialize_context(
        pool, analyst, application_id="APP-2026-001"
    )
    assert context["context_type"] == "candidate_context"
    assert context["context_id"] == "CTX-APP-2026-001"
    assert context["pool_snapshot"] == {
        "pool_id": "POOL-TEST",
        "snapshot_sequence": 1,
        "version_id": "PROFILE-TEST-V001",
    }
    assert context["role_profile"]["role_profile_id"] == "ROLE-BUSINESS-ANALYST"
    assert {record["id"] for record in context["evidence"]} == {
        "E-CONTACT-001",
        "E-TECH-001",
    }
    assert "profile_id" not in context
    assert "profile_version_id" not in context
    assert "technical_skills" not in context


def test_role_profile_rejects_unavailable_evidence() -> None:
    module = load_module()
    invalid = role_profile(baseline=["E-NOT-AVAILABLE"])

    with pytest.raises(module.EvidenceError, match="unavailable evidence"):
        module.validate_role_profile(invalid, approved_pool())
