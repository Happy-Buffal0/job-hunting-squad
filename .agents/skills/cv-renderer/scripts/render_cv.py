from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import re
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

SKILL_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = SKILL_DIR / "assets"
REQUIRED_SECTIONS = ("summary", "skills", "experience", "education", "certifications", "languages")
LONG_DASH = re.compile(r"[\u2010-\u2015]")


def polish_display_text(value: str) -> str:
    """Normalize long dash glyphs in polished CV output."""
    return LONG_DASH.sub("-", value)


def require_text(value: Any, path: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{path} must be a non-empty string")


def require_evidence(item: Any, path: str) -> None:
    if not isinstance(item, dict):
        raise ValueError(f"{path} must be an object")
    evidence_ids = item.get("evidence_ids")
    if not isinstance(evidence_ids, list) or not evidence_ids:
        raise ValueError(f"{path}.evidence_ids must contain at least one approved evidence ID")
    for index, evidence_id in enumerate(evidence_ids):
        require_text(evidence_id, f"{path}.evidence_ids[{index}]")


def optional_text(value: Any, path: str) -> None:
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{path} must be a string or null")


def prepare_photo(candidate: dict[str, Any], input_dir: Path) -> None:
    photo = candidate.get("photo")
    if photo is None:
        candidate["photo_data_uri"] = None
        return
    if not isinstance(photo, dict):
        raise ValueError("candidate.photo must be an object or null")
    require_text(photo.get("path"), "candidate.photo.path")
    optional_text(photo.get("alt"), "candidate.photo.alt")
    path = Path(photo["path"])
    if not path.is_absolute():
        path = input_dir / path
    if not path.is_file():
        raise ValueError(f"candidate.photo.path does not exist: {path}")
    media_type = mimetypes.guess_type(path.name)[0]
    if media_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise ValueError("candidate.photo.path must be a JPEG, PNG, or WebP image")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    candidate["photo_data_uri"] = f"data:{media_type};base64,{encoded}"
    photo["alt"] = photo.get("alt") or f"Portrait of {candidate['name']}"


def validate_input(cv: Any, input_dir: Path | None = None) -> dict[str, Any]:
    if not isinstance(cv, dict):
        raise ValueError("CV input must be a JSON object")

    candidate = cv.get("candidate")
    require_evidence(candidate, "candidate")
    for field in ("name", "headline", "location", "email"):
        require_text(candidate.get(field), f"candidate.{field}")
    candidate.setdefault("phone", None)
    candidate.setdefault("work_authorization", None)
    optional_text(candidate.get("phone"), "candidate.phone")
    optional_text(candidate.get("work_authorization"), "candidate.work_authorization")
    links = candidate.get("links")
    if not isinstance(links, list):
        raise ValueError("candidate.links must be an array")
    for index, link in enumerate(links):
        if not isinstance(link, dict):
            raise ValueError(f"candidate.links[{index}] must be an object")
        require_text(link.get("label"), f"candidate.links[{index}].label")
        require_text(link.get("url"), f"candidate.links[{index}].url")
        if not link["url"].startswith("https://"):
            raise ValueError(f"candidate.links[{index}].url must start with https://")
    prepare_photo(candidate, input_dir or Path.cwd())

    for section in REQUIRED_SECTIONS:
        if not isinstance(cv.get(section), list):
            raise ValueError(f"{section} must be an array")
    technical_skills = cv.setdefault("technical_skills", [])
    if not isinstance(technical_skills, list):
        raise ValueError("technical_skills must be an array")

    for section in ("summary", "skills", "technical_skills", "certifications", "languages"):
        for index, item in enumerate(cv[section]):
            path = f"{section}[{index}]"
            require_evidence(item, path)
            require_text(item.get("text"), f"{path}.text")
            if section == "certifications" and item.get("url") is not None:
                require_text(item.get("url"), f"{path}.url")
                if not item["url"].startswith("https://"):
                    raise ValueError(f"{path}.url must start with https://")
            if section == "certifications":
                item.setdefault("url", None)
                optional_text(item.get("issuer"), f"{path}.issuer")
                display_text = item["text"].strip()
                issuer = item.get("issuer")
                if issuer:
                    for separator in (", ", " \u2014 ", " - "):
                        suffix = f"{separator}{issuer.strip()}"
                        if display_text.casefold().endswith(suffix.casefold()):
                            display_text = display_text[: -len(suffix)].rstrip()
                            break
                item["display_text"] = display_text

    for index, role in enumerate(cv["experience"]):
        path = f"experience[{index}]"
        require_evidence(role, path)
        for field in ("title", "organization", "location", "start", "end"):
            require_text(role.get(field), f"{path}.{field}")
        if not isinstance(role.get("engagement_via"), str):
            raise ValueError(f"{path}.engagement_via must be a string")
        if not isinstance(role.get("bullets"), list) or not role["bullets"]:
            raise ValueError(f"{path}.bullets must contain at least one bullet")
        for bullet_index, bullet in enumerate(role["bullets"]):
            bullet_path = f"{path}.bullets[{bullet_index}]"
            require_evidence(bullet, bullet_path)
            require_text(bullet.get("text"), f"{bullet_path}.text")

    for index, item in enumerate(cv["education"]):
        path = f"education[{index}]"
        require_evidence(item, path)
        for field in ("credential", "institution"):
            require_text(item.get(field), f"{path}.{field}")
        for field in ("location", "start", "end", "details"):
            if not isinstance(item.get(field), str):
                raise ValueError(f"{path}.{field} must be a string")

    return cv


def render_html(cv: dict[str, Any]) -> str:
    environment = Environment(
        loader=FileSystemLoader(ASSETS_DIR),
        autoescape=select_autoescape(("html", "xml")),
        undefined=StrictUndefined,
    )
    template = environment.get_template("cv.html.j2")
    css = (ASSETS_DIR / "print.css").read_text(encoding="utf-8")
    return polish_display_text(template.render(cv=cv, css=css))


def render_pdf(html: str, output: Path) -> None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright is required for PDF output") from exc

    output.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content(html, wait_until="networkidle")
            page.pdf(path=str(output), print_background=True, prefer_css_page_size=True)
        finally:
            browser.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render evidence-backed CV JSON as HTML/PDF")
    parser.add_argument("input", type=Path, help="UTF-8 JSON input")
    parser.add_argument("output_html", type=Path, help="HTML output path")
    parser.add_argument("--pdf", type=Path, help="Optional PDF output path")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    cv = validate_input(
        json.loads(args.input.read_text(encoding="utf-8")), input_dir=args.input.parent
    )
    html = render_html(cv)
    args.output_html.parent.mkdir(parents=True, exist_ok=True)
    args.output_html.write_text(html, encoding="utf-8")
    if args.pdf:
        render_pdf(html, args.pdf)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
