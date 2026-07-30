from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RENDERER = ROOT / ".agents" / "skills" / "cv-renderer" / "scripts" / "render_cv.py"


def cv_data() -> dict[str, object]:
    return {
        "candidate": {
            "name": "Sean Li",
            "headline": "Business Analyst",
            "location": "Rotterdam, Netherlands",
            "email": "sean@example.com",
            "phone": None,
            "work_authorization": (
                "Authorized to work in the Netherlands \u2014 no sponsorship required"
            ),
            "links": [{"label": "LinkedIn", "url": "https://linkedin.com/in/example"}],
            "evidence_ids": ["E-CONTACT"],
        },
        "summary": [{"text": "Evidence-backed summary.", "evidence_ids": ["E-SUMMARY"]}],
        "skills": [{"text": "Business Analysis", "evidence_ids": ["E-SKILL"]}],
        "technical_skills": [{"text": "Databricks", "evidence_ids": ["E-TECH"]}],
        "experience": [
            {
                "title": "Business Analyst",
                "organization": "Example Bank",
                "engagement_via": "Example Consultancy",
                "location": "Amsterdam",
                "start": "May 2023",
                "end": "May 2024",
                "evidence_ids": ["E-ROLE"],
                "bullets": [
                    {"text": "Mapped business processes.", "evidence_ids": ["E-BULLET"]}
                ],
            }
        ],
        "education": [],
        "certifications": [
            {
                "text": "Example Certification, Example Institute",
                "issuer": "Example Institute",
                "url": "https://example.com/credential",
                "evidence_ids": ["E-CERT"],
            },
            {
                "text": "Second Certification",
                "issuer": "Second Institute",
                "url": "https://example.com/second-credential",
                "evidence_ids": ["E-CERT-2"],
            }
        ],
        "languages": [{"text": "English \u2014 Proficient", "evidence_ids": ["E-LANG"]}],
    }


def test_renderer_creates_linear_html_without_evidence_ids(tmp_path: Path) -> None:
    source = tmp_path / "cv.json"
    output = tmp_path / "cv.html"
    source.write_text(json.dumps(cv_data()), encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(RENDERER), str(source), str(output)],
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    html = output.read_text(encoding="utf-8")
    assert html.index("Professional Summary") < html.index("Area of Expertise")
    assert html.index("Area of Expertise") < html.index("Experience")
    assert html.index("Experience") < html.index("Additional Information")
    assert "Authorized to work in the Netherlands - no sponsorship required" in html
    assert "English - Proficient" in html
    assert "<time>May 2023</time> - <time>May 2024</time>" in html
    assert not any("\u2010" <= char <= "\u2015" for char in html)
    assert "tel:" not in html
    assert "expertise-grid" in html
    assert "Example Certification</a>;" in html
    assert "Second Certification</a>." in html
    assert "Example Institute" not in html
    assert "Second Institute" not in html
    assert "E-SUMMARY" not in html
    assert "page-number" not in html


def test_renderer_rejects_claim_without_evidence(tmp_path: Path) -> None:
    data = cv_data()
    data["summary"] = [{"text": "Unsupported summary.", "evidence_ids": []}]
    source = tmp_path / "cv.json"
    output = tmp_path / "cv.html"
    source.write_text(json.dumps(data), encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(RENDERER), str(source), str(output)],
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode != 0
    assert "approved evidence ID" in result.stderr
    assert not output.exists()


def test_renderer_embeds_optional_portrait(tmp_path: Path) -> None:
    data = cv_data()
    portrait = tmp_path / "portrait.png"
    portrait.write_bytes(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDAT\x08\xd7c\xf8"
        b"\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND"
        b"\xaeB`\x82"
    )
    data["candidate"]["photo"] = {"path": "portrait.png", "alt": "Candidate portrait"}
    source = tmp_path / "cv.json"
    output = tmp_path / "cv.html"
    source.write_text(json.dumps(data), encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(RENDERER), str(source), str(output)],
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    html = output.read_text(encoding="utf-8")
    assert 'class="portrait"' in html
    assert 'src="data:image/png;base64,' in html
    assert "Candidate portrait" in html
