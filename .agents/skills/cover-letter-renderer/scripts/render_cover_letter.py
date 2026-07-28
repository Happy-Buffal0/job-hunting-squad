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
PLACEHOLDER = re.compile(r"{{\s*(application|context)\.([A-Za-z0-9_.]+)\s*}}")
LONG_DASH = re.compile(r"[\u2010-\u2015]")


def polish_display_text(value: str) -> str:
    """Normalize long dash glyphs in polished cover-letter output."""
    return LONG_DASH.sub("-", value)


def require_dict(value: Any, path: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{path} must be an object")
    return value


def require_text(value: Any, path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{path} must be a non-empty string")
    return value


def require_text_list(value: Any, path: str) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{path} must be an array")
    for index, item in enumerate(value):
        require_text(item, f"{path}[{index}]")
    return value


def resolve_path(root: dict[str, Any], dotted_path: str, label: str) -> Any:
    current: Any = root
    for part in dotted_path.split("."):
        if not isinstance(current, dict) or part not in current:
            raise ValueError(f"{label}.{dotted_path} does not exist")
        current = current[part]
    if current is None or isinstance(current, (dict, list)):
        raise ValueError(f"{label}.{dotted_path} must resolve to a scalar value")
    return current


def resolve_text(text: str, application: dict[str, Any], context: dict[str, Any]) -> str:
    roots = {"application": application, "context": context}

    def replace(match: re.Match[str]) -> str:
        root_name, dotted_path = match.groups()
        return str(resolve_path(roots[root_name], dotted_path, root_name))

    resolved = PLACEHOLDER.sub(replace, text)
    if "{{" in resolved or "}}" in resolved:
        raise ValueError("unsupported template expression in cover-letter text")
    return resolved


def prepare_image(asset: str, data_root: Path, label: str) -> str:
    path = Path(asset)
    if not path.is_absolute():
        path = data_root / path
    if not path.is_file():
        raise ValueError(f"{label} does not exist: {path}")
    media_type = mimetypes.guess_type(path.name)[0]
    if media_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise ValueError(f"{label} must be a JPEG, PNG, or WebP image")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{media_type};base64,{encoded}"


def validate_and_resolve(
    content: Any,
    application: Any,
    context: Any,
    context_path: Path,
    *,
    allow_draft: bool,
) -> dict[str, Any]:
    content = require_dict(content, "cover_letter")
    application = require_dict(application, "application")
    context = require_dict(context, "context")

    for field in (
        "schema_version",
        "document_type",
        "document_version_id",
        "application_id",
        "candidate_context_id",
        "status",
        "language",
        "document_title",
        "layout_id",
    ):
        require_text(content.get(field), f"cover_letter.{field}")
    if content["document_type"] != "cover_letter":
        raise ValueError("cover_letter.document_type must be 'cover_letter'")
    if content["application_id"] != application.get("application_id"):
        raise ValueError("cover_letter.application_id does not match application.application_id")
    if context.get("context_type") != "candidate_context":
        raise ValueError("context.context_type must be 'candidate_context'")
    if content["candidate_context_id"] != context.get("context_id"):
        raise ValueError(
            "cover_letter.candidate_context_id does not match context.context_id"
        )

    approval = require_dict(context.get("approval"), "context.approval")
    if approval.get("status") != "approved":
        raise ValueError("context.approval.status must be 'approved'")

    evidence = context.get("evidence")
    if not isinstance(evidence, list):
        raise ValueError("context.evidence must be an array")
    evidence_by_id: dict[str, dict[str, Any]] = {}
    for index, record in enumerate(evidence):
        record = require_dict(record, f"context.evidence[{index}]")
        evidence_id = require_text(record.get("id"), f"context.evidence[{index}].id")
        if evidence_id in evidence_by_id:
            raise ValueError(f"duplicate context evidence ID: {evidence_id}")
        evidence_by_id[evidence_id] = record

    review = require_dict(content.get("review"), "cover_letter.review")
    require_text(review.get("status"), "cover_letter.review.status")
    unsupported = review.get("unsupported_claims")
    if not isinstance(unsupported, list):
        raise ValueError("cover_letter.review.unsupported_claims must be an array")
    if not allow_draft and (review["status"] != "pass" or unsupported):
        raise ValueError("final rendering requires review.status 'pass' and no unsupported claims")

    body = require_dict(content.get("body"), "cover_letter.body")
    salutation = require_text(body.get("salutation"), "cover_letter.body.salutation")
    paragraphs = body.get("paragraphs")
    if not isinstance(paragraphs, list) or not paragraphs:
        raise ValueError("cover_letter.body.paragraphs must contain at least one paragraph")
    paragraph_ids: set[str] = set()
    resolved_paragraphs: list[dict[str, str]] = []
    for index, paragraph in enumerate(paragraphs):
        path = f"cover_letter.body.paragraphs[{index}]"
        paragraph = require_dict(paragraph, path)
        block_id = require_text(paragraph.get("id"), f"{path}.id")
        if block_id in paragraph_ids:
            raise ValueError(f"duplicate paragraph ID: {block_id}")
        paragraph_ids.add(block_id)
        purpose = require_text(paragraph.get("purpose"), f"{path}.purpose")
        text = require_text(paragraph.get("text"), f"{path}.text")
        resolved_paragraphs.append(
            {
                "id": block_id,
                "purpose": purpose,
                "text": polish_display_text(resolve_text(text, application, context)),
            }
        )

    support = content.get("claim_support")
    if not isinstance(support, list) or not support:
        raise ValueError("cover_letter.claim_support must contain at least one item")
    supported_blocks: set[str] = set()
    for index, item in enumerate(support):
        path = f"cover_letter.claim_support[{index}]"
        item = require_dict(item, path)
        block_id = require_text(item.get("block_id"), f"{path}.block_id")
        if block_id not in paragraph_ids:
            raise ValueError(f"{path}.block_id does not reference a paragraph")
        supported_blocks.add(block_id)
        require_text(item.get("claim"), f"{path}.claim")
        evidence_ids = require_text_list(
            item.get("candidate_evidence_ids"), f"{path}.candidate_evidence_ids"
        )
        application_refs = require_text_list(
            item.get("application_refs"), f"{path}.application_refs"
        )
        job_fact_ids = require_text_list(item.get("job_fact_ids"), f"{path}.job_fact_ids")
        requirement_ids = require_text_list(
            item.get("job_requirement_ids"), f"{path}.job_requirement_ids"
        )
        if not any((evidence_ids, application_refs, job_fact_ids, requirement_ids)):
            raise ValueError(f"{path} must contain at least one support reference")
        for evidence_id in evidence_ids:
            record = evidence_by_id.get(evidence_id)
            if record is None:
                raise ValueError(f"{path} references missing evidence ID: {evidence_id}")
            if record.get("approved") is not True:
                raise ValueError(f"{path} references unapproved evidence ID: {evidence_id}")
        for application_ref in application_refs:
            resolve_path(application, application_ref, "application")
    missing_support = paragraph_ids - supported_blocks
    if missing_support:
        missing = ", ".join(sorted(missing_support))
        raise ValueError(f"paragraphs without claim support: {missing}")

    closing = require_dict(body.get("closing"), "cover_letter.body.closing")
    closing_phrase = resolve_text(
        require_text(closing.get("phrase"), "cover_letter.body.closing.phrase"),
        application,
        context,
    )
    closing_name = resolve_text(
        require_text(closing.get("name"), "cover_letter.body.closing.name"),
        application,
        context,
    )

    candidate = require_dict(context.get("candidate"), "context.candidate")
    for field in ("name", "location", "email"):
        require_text(candidate.get(field), f"context.candidate.{field}")
    phone = candidate.get("phone")
    if phone is not None and not isinstance(phone, str):
        raise ValueError("context.candidate.phone must be a string or null")
    links = candidate.get("links")
    if not isinstance(links, list):
        raise ValueError("context.candidate.links must be an array")
    for index, link in enumerate(links):
        link = require_dict(link, f"context.candidate.links[{index}]")
        require_text(link.get("label"), f"context.candidate.links[{index}].label")
        url = require_text(link.get("url"), f"context.candidate.links[{index}].url")
        if not url.startswith("https://"):
            raise ValueError(f"context.candidate.links[{index}].url must start with https://")

    work_authorization = candidate.get("work_authorization")
    if isinstance(work_authorization, dict):
        work_authorization = work_authorization.get("display_text")
    if work_authorization is not None and not isinstance(work_authorization, str):
        raise ValueError("context.candidate.work_authorization must provide display text")

    signature = content.get("signature") or {"enabled": False, "asset": None}
    signature = require_dict(signature, "cover_letter.signature")
    enabled = signature.get("enabled")
    if not isinstance(enabled, bool):
        raise ValueError("cover_letter.signature.enabled must be a boolean")
    signature_data_uri = None
    if enabled:
        asset = require_text(signature.get("asset"), "cover_letter.signature.asset")
        data_root = context_path.parent.parent
        if data_root.name == "applications":
            data_root = data_root.parent
        signature_data_uri = prepare_image(
            asset, data_root, "cover_letter.signature.asset"
        )

    job = require_dict(application.get("job"), "application.job")
    role = require_text(job.get("role"), "application.job.role")
    employer = require_text(job.get("employer"), "application.job.employer")
    body_character_count = sum(len(paragraph["text"]) for paragraph in resolved_paragraphs)
    if body_character_count < 1400:
        density = "spacious"
    elif body_character_count <= 2600:
        density = "balanced"
    else:
        density = "compact"

    return {
        "document_title": polish_display_text(content["document_title"]),
        "language": content["language"],
        "document_version_id": content["document_version_id"],
        "applying_for": polish_display_text(role),
        "employer": polish_display_text(employer),
        "candidate": {
            "name": polish_display_text(candidate["name"]),
            "location": polish_display_text(candidate["location"]),
            "email": candidate["email"],
            "phone": phone,
            "links": links,
            "work_authorization": (
                polish_display_text(work_authorization) if work_authorization else None
            ),
        },
        "body": {
            "salutation": polish_display_text(resolve_text(salutation, application, context)),
            "paragraphs": resolved_paragraphs,
            "closing": {
                "phrase": polish_display_text(closing_phrase),
                "name": polish_display_text(closing_name),
            },
        },
        "density": density,
        "body_character_count": body_character_count,
        "signature_data_uri": signature_data_uri,
    }


def render_html(letter: dict[str, Any]) -> str:
    environment = Environment(
        loader=FileSystemLoader(ASSETS_DIR),
        autoescape=select_autoescape(("html", "xml")),
        undefined=StrictUndefined,
    )
    template = environment.get_template("cover-letter.html.j2")
    css = (ASSETS_DIR / "print.css").read_text(encoding="utf-8")
    return template.render(letter=letter, css=css)


def render_text(letter: dict[str, Any]) -> str:
    candidate = letter["candidate"]
    contact = [candidate["location"]]
    if candidate["work_authorization"]:
        contact.append(candidate["work_authorization"])
    contact.append(candidate["email"])
    if candidate["phone"]:
        contact.append(candidate["phone"])
    contact.extend(link["url"] for link in candidate["links"])
    lines = [
        letter["document_title"],
        f"{candidate['name']}, applying for: {letter['applying_for']}",
        " | ".join(contact),
        "",
        letter["body"]["salutation"],
        "",
    ]
    for paragraph in letter["body"]["paragraphs"]:
        lines.extend((paragraph["text"], ""))
    lines.extend(
        (
            letter["body"]["closing"]["phrase"],
            letter["body"]["closing"]["name"],
            "",
        )
    )
    return "\n".join(lines)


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


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render evidence-backed cover-letter JSON as HTML/text/PDF"
    )
    parser.add_argument("cover_letter", type=Path, help="Cover-letter content JSON")
    parser.add_argument("application", type=Path, help="Application JSON")
    parser.add_argument(
        "context",
        type=Path,
        help="Approved candidate-context JSON",
    )
    parser.add_argument("output_html", type=Path, help="HTML output path")
    parser.add_argument("--text", type=Path, help="Optional plain-text output path")
    parser.add_argument("--pdf", type=Path, help="Optional PDF output path")
    parser.add_argument("--allow-draft", action="store_true", help="Allow non-final preview input")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    letter = validate_and_resolve(
        load_json(args.cover_letter),
        load_json(args.application),
        load_json(args.context),
        args.context,
        allow_draft=args.allow_draft,
    )
    html = render_html(letter)
    args.output_html.parent.mkdir(parents=True, exist_ok=True)
    args.output_html.write_text(html, encoding="utf-8")
    if args.text:
        args.text.parent.mkdir(parents=True, exist_ok=True)
        args.text.write_text(render_text(letter), encoding="utf-8")
    if args.pdf:
        render_pdf(html, args.pdf)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
