from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SKILL = Path(".agents/skills/candidate-onboarding")
SCRIPT = SKILL / "scripts" / "onboard_candidate.py"
EVIDENCE_SCRIPT = Path(
    ".agents/skills/candidate-evidence-manager/scripts/candidate_evidence.py"
)


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def onboarding_draft() -> dict:
    return {
        "schema_version": "1.0",
        "candidate": {
            "name": "Candidate",
            "headline": "Business Analyst",
            "location": "Amsterdam",
            "email": "candidate@example.com",
            "phone": None,
            "work_authorization": None,
            "links": [],
        },
        "summary": ["Business analyst with delivery experience."],
        "expertise": ["Requirements analysis"],
        "technical_skills": ["SQL"],
        "experience": [
            {
                "title": "Business Analyst",
                "organization": "Example",
                "engagement_via": None,
                "location": "Amsterdam",
                "start": "2024-01",
                "end": "Present",
                "bullets": ["Translated needs into requirements."],
            }
        ],
        "education": [
            {
                "credential": "MSc",
                "institution": "Example University",
                "start": "2020",
                "end": "2022",
            }
        ],
        "certifications": [],
        "languages": ["English"],
        "career_interests": ["Business analysis"],
        "open_questions": ["Confirm work authorization."],
    }


def test_onboarding_creates_valid_pool_and_fallback_profile(tmp_path: Path) -> None:
    onboarding = load_module(SCRIPT, "candidate_onboarding")
    evidence = load_module(EVIDENCE_SCRIPT, "candidate_evidence_for_onboarding")
    data_dir = tmp_path / "private-data"
    source_cv = tmp_path / "existing-cv.txt"
    source_cv.write_text("Existing CV", encoding="utf-8")

    onboarding.init_data_dir(data_dir)
    preview = onboarding.create_preview(
        onboarding_draft(),
        source_cv,
        "2026-07-29T10:00:00+00:00",
    )
    pool_path, role_path, stored_source = onboarding.approve_preview(
        preview,
        data_dir,
        "candidate",
        "2026-07-29T11:00:00+00:00",
    )

    pool = onboarding.load_object(pool_path)
    role = onboarding.load_object(role_path)
    evidence.validate_pool(pool)
    evidence.validate_role_profile(role, pool)

    assert stored_source.read_text(encoding="utf-8") == "Existing CV"
    assert pool["latest_profile_version_id"] == "PROFILE-CANDIDATE-V001"
    assert role["is_fallback"] is True
    assert set(role["baseline_evidence_ids"]) == {
        item["id"] for item in pool["evidence"]
    }
    assert pool["canonical_profile"]["open_questions"] == [
        "Confirm work authorization."
    ]


def test_preview_locks_draft_and_source_before_approval(tmp_path: Path) -> None:
    onboarding = load_module(SCRIPT, "candidate_onboarding_locking")
    source_cv = tmp_path / "existing-cv.txt"
    source_cv.write_text("Existing CV", encoding="utf-8")
    preview = onboarding.create_preview(
        onboarding_draft(),
        source_cv,
        "2026-07-29T10:00:00+00:00",
    )

    preview["draft"]["technical_skills"].append("Python")
    with pytest.raises(onboarding.OnboardingError, match="draft changed"):
        onboarding.build_initial_files(
            preview,
            "candidate",
            "2026-07-29T11:00:00+00:00",
            "sources/existing-cv.txt",
        )

    preview = onboarding.create_preview(
        onboarding_draft(),
        source_cv,
        "2026-07-29T10:00:00+00:00",
    )
    source_cv.write_text("Changed CV", encoding="utf-8")
    with pytest.raises(onboarding.OnboardingError, match="Source CV changed"):
        onboarding.approve_preview(
            preview,
            tmp_path / "private-data",
            "candidate",
            "2026-07-29T11:00:00+00:00",
        )


def test_onboarding_refuses_to_overwrite_an_existing_pool(tmp_path: Path) -> None:
    onboarding = load_module(SCRIPT, "candidate_onboarding_overwrite")
    data_dir = tmp_path / "private-data"
    source_cv = tmp_path / "existing-cv.txt"
    source_cv.write_text("Existing CV", encoding="utf-8")
    preview = onboarding.create_preview(
        onboarding_draft(),
        source_cv,
        "2026-07-29T10:00:00+00:00",
    )
    onboarding.approve_preview(
        preview,
        data_dir,
        "candidate",
        "2026-07-29T11:00:00+00:00",
    )

    with pytest.raises(onboarding.OnboardingError, match="Refusing to overwrite"):
        onboarding.approve_preview(
            preview,
            data_dir,
            "candidate",
            "2026-07-29T11:00:00+00:00",
        )
