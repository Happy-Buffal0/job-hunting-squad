from __future__ import annotations

import re
import tomllib
from pathlib import Path

SKILLS = Path(".agents/skills")


def test_skills_have_complete_frontmatter_and_metadata() -> None:
    assert {path.name for path in SKILLS.iterdir()} == {
        "application-tracker",
        "candidate-onboarding",
        "candidate-evidence-manager",
        "cover-letter-renderer",
        "cv-renderer",
        "job-application",
    }

    for skill_dir in SKILLS.iterdir():
        skill = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
        frontmatter = re.match(r"---\nname: ([^\n]+)\ndescription: ([^\n]+)\n---\n", skill)
        assert frontmatter, f"invalid frontmatter in {skill_dir}"
        assert frontmatter.group(1) == skill_dir.name
        assert frontmatter.group(2).strip()
        assert "TODO" not in skill

        metadata = (skill_dir / "agents" / "openai.yaml").read_text(encoding="utf-8")
        assert "display_name:" in metadata
        assert "short_description:" in metadata
        assert f"${skill_dir.name}" in metadata


def test_job_application_is_portable_and_contract_driven() -> None:
    skill = (SKILLS / "job-application" / "SKILL.md").read_text(encoding="utf-8")
    contracts = (SKILLS / "job-application" / "references" / "contracts.md").read_text(
        encoding="utf-8"
    )
    queue = (SKILLS / "job-application" / "references" / "queue.md").read_text(
        encoding="utf-8"
    )
    orchestration = (
        SKILLS / "job-application" / "references" / "orchestration.md"
    ).read_text(encoding="utf-8")

    assert "references/contracts.md" in skill
    assert "references/queue.md" in skill
    assert "references/orchestration.md" in skill
    assert "jobhunt setup" not in skill
    assert "jobhunt apply" not in skill
    assert "Candidate context" in contracts
    assert "Role profile" in contracts
    assert "Evidence map" in contracts
    assert "HR/ATS fit review" in contracts
    assert "Final review" in contracts
    assert "at most two fit-review iterations" in contracts
    assert "candidate-evidence-manager" in skill
    assert "Candidate evidence pool" in contracts
    assert "search every active evidence record" in skill
    assert "authoritative reusable evidence source" in contracts
    assert "remove repository-local temporary" in skill
    assert "Never delete the private application workspace" in skill
    assert "unverified/globbed path" in skill
    assert "At most one item may be active" in queue
    assert "application_reviewer" in orchestration
    assert "at most two iterations" in orchestration


def test_candidate_evidence_manager_is_pool_and_snapshot_driven() -> None:
    skill = (SKILLS / "candidate-evidence-manager" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    contracts = (
        SKILLS / "candidate-evidence-manager" / "references" / "contracts.md"
    ).read_text(encoding="utf-8")

    assert "explicit approval" in skill
    assert "Never rewrite" in skill
    assert "Evidence pool" in contracts
    assert "Materialized candidate context" in contracts
    assert "Role profile" in contracts
    assert "candidate-profile" not in skill
    assert "candidate_evidence.py migrate" not in skill
    assert "candidate_evidence.py materialize " not in skill


def test_candidate_onboarding_requires_preview_approval() -> None:
    skill = (SKILLS / "candidate-onboarding" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    contracts = (
        SKILLS / "candidate-onboarding" / "references" / "contracts.md"
    ).read_text(encoding="utf-8")

    assert "explicit approval" in skill
    assert "Stop if `candidate/candidate-evidence-pool.json` already exists" in skill
    assert "Never overwrite" in skill
    assert "SHA-256" in contracts
    assert "candidate-evidence-manager" in skill


def test_application_tracker_has_priority_for_registry_only_tasks() -> None:
    tracker = (SKILLS / "application-tracker" / "SKILL.md").read_text(encoding="utf-8")
    lifecycle = (
        SKILLS / "application-tracker" / "references" / "lifecycle.md"
    ).read_text(encoding="utf-8")
    job_application = (SKILLS / "job-application" / "SKILL.md").read_text(
        encoding="utf-8"
    )

    assert "takes priority over job-application" in tracker
    assert "set-status-bulk" in tracker
    assert "all-or-nothing" in lifecycle
    assert "handled by application-tracker" in job_application


def test_custom_agents_are_read_only_and_complete() -> None:
    expected = {
        "job_analyst",
        "evidence_matcher",
        "cv_writer",
        "cover_letter_writer",
        "outreach_writer",
        "hr_reviewer",
        "application_reviewer",
    }
    discovered: set[str] = set()
    for path in Path(".codex/agents").glob("*.toml"):
        config = tomllib.loads(path.read_text(encoding="utf-8"))
        discovered.add(config["name"])
        assert config["description"]
        assert config["developer_instructions"]
        assert config["sandbox_mode"] == "read-only"
    assert discovered == expected
