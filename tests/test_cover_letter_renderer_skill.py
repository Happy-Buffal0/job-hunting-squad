from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RENDERER = (
    ROOT
    / ".agents"
    / "skills"
    / "cover-letter-renderer"
    / "scripts"
    / "render_cover_letter.py"
)


def application_data() -> dict[str, object]:
    return {
        "application_id": "APP-TEST-001",
        "job": {"role": "Business Analyst \u2013 Platform", "employer": "Example Bank"},
    }


def context_data() -> dict[str, object]:
    return {
        "context_type": "candidate_context",
        "context_id": "CTX-APP-TEST-001",
        "approval": {"status": "approved"},
        "candidate": {
            "name": "Sean Li",
            "location": "Rotterdam, Netherlands",
            "email": "sean@example.com",
            "phone": None,
            "work_authorization": {"display_text": "No sponsorship required"},
            "links": [{"label": "LinkedIn", "url": "https://linkedin.com/in/example"}],
        },
        "evidence": [{"id": "E-TEST-001", "approved": True}],
    }


def cover_letter_data() -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "document_type": "cover_letter",
        "document_version_id": "CL-APP-TEST-001-V001",
        "application_id": "APP-TEST-001",
        "candidate_context_id": "CTX-APP-TEST-001",
        "status": "approved",
        "language": "en",
        "document_title": "MOTIVATIEBRIEF",
        "layout_id": "cover-letter-a4-reference-v1",
        "body": {
            "salutation": "Dear hiring team,",
            "paragraphs": [
                {
                    "id": "CL-P01",
                    "purpose": "motivation",
                    "text": (
                        "I am applying for the {{ application.job.role }} position at "
                        "{{ application.job.employer }} with business\u2013IT alignment."
                    ),
                }
            ],
            "closing": {
                "phrase": "Kind regards,",
                "name": "{{ context.candidate.name }}",
            },
        },
        "claim_support": [
            {
                "block_id": "CL-P01",
                "claim": "Role-specific motivation.",
                "candidate_evidence_ids": ["E-TEST-001"],
                "application_refs": ["job.role", "job.employer"],
                "job_fact_ids": [],
                "job_requirement_ids": [],
            }
        ],
        "signature": {"enabled": False, "asset": "candidate/assets/signature.png"},
        "review": {"status": "pass", "unsupported_claims": []},
    }


def write_inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    application = tmp_path / "application.json"
    context_dir = tmp_path / "candidate"
    context_dir.mkdir()
    context = context_dir / "candidate-context.json"
    letter = tmp_path / "cover-letter.json"
    application.write_text(json.dumps(application_data()), encoding="utf-8")
    context.write_text(json.dumps(context_data()), encoding="utf-8")
    letter.write_text(json.dumps(cover_letter_data()), encoding="utf-8")
    return letter, application, context


def test_renderer_joins_sources_and_emits_html_and_text(tmp_path: Path) -> None:
    letter, application, context = write_inputs(tmp_path)
    output_html = tmp_path / "motivatiebrief.html"
    output_text = tmp_path / "motivatiebrief.txt"

    result = subprocess.run(
        [
            sys.executable,
            str(RENDERER),
            str(letter),
            str(application),
            str(context),
            str(output_html),
            "--text",
            str(output_text),
        ],
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    html = output_html.read_text(encoding="utf-8")
    plain_text = output_text.read_text(encoding="utf-8")
    assert "Sean Li, applying for: Business Analyst - Platform" in html
    assert "position at Example Bank with business-IT alignment" in html
    assert "Business Analyst - Platform" in plain_text
    assert "business-IT alignment" in plain_text
    assert not any("\u2010" <= char <= "\u2015" for char in html)
    assert "body-spacious" in html
    assert "No sponsorship required" in html
    assert "E-TEST-001" not in html
    assert "Business Analyst" in plain_text
    assert "{{" not in plain_text


def test_renderer_rejects_unapproved_evidence(tmp_path: Path) -> None:
    letter, application, context = write_inputs(tmp_path)
    context_content = context_data()
    context_content["evidence"][0]["approved"] = False
    context.write_text(json.dumps(context_content), encoding="utf-8")
    output_html = tmp_path / "motivatiebrief.html"

    result = subprocess.run(
        [
            sys.executable,
            str(RENDERER),
            str(letter),
            str(application),
            str(context),
            str(output_html),
        ],
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode != 0
    assert "unapproved evidence ID" in result.stderr
    assert not output_html.exists()


def test_renderer_requires_review_pass_without_preview_flag(tmp_path: Path) -> None:
    letter, application, context = write_inputs(tmp_path)
    letter_content = cover_letter_data()
    letter_content["review"]["status"] = "not_reviewed"
    letter.write_text(json.dumps(letter_content), encoding="utf-8")
    output_html = tmp_path / "motivatiebrief.html"

    result = subprocess.run(
        [
            sys.executable,
            str(RENDERER),
            str(letter),
            str(application),
            str(context),
            str(output_html),
        ],
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode != 0
    assert "final rendering requires" in result.stderr
    assert not output_html.exists()


def test_renderer_rejects_non_context_candidate_input(tmp_path: Path) -> None:
    letter, application, context = write_inputs(tmp_path)
    invalid = context_data()
    invalid.pop("context_type")
    context.write_text(json.dumps(invalid), encoding="utf-8")
    output_html = tmp_path / "motivatiebrief.html"

    result = subprocess.run(
        [
            sys.executable,
            str(RENDERER),
            str(letter),
            str(application),
            str(context),
            str(output_html),
        ],
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode != 0
    assert "context.context_type" in result.stderr
    assert not output_html.exists()
