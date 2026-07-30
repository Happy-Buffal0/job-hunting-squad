---
name: cv-renderer
description: Render approved, evidence-backed CV content as compact ATS-friendly HTML and PDF using a portable local template. Use when Codex needs to create, update, preview, or export a CV from structured JSON without external application state.
---

# CV renderer

Render only approved candidate content. Never invent or strengthen a claim to improve layout.

## Workflow

1. Read [references/input-schema.md](references/input-schema.md) before preparing input.
2. Keep every summary statement, skill, position, bullet, education item, certification,
   and language traceable to one or more approved evidence IDs.
3. Put the approved content in a local JSON file that follows the reference contract.
4. Run `python scripts/render_cv.py INPUT.json OUTPUT.html` from this skill directory.
5. Add `--pdf OUTPUT.pdf` when Chromium is available through Playwright.
6. Open the HTML or PDF and check page flow, wrapping, dates, and link text.
7. Confirm that PDF text can be selected and that its reading order matches the JSON order.

## Layout rules

- Preserve a linear semantic reading order in `assets/cv.html.j2`; visual expertise columns must
  not change the underlying list order.
- Keep contact information in the document body.
- Use the reference-inspired Inter-first typography, blue section rules, right-aligned dates, and
  conventional headings: Professional Summary, Area of Expertise, Experience, Education, and
  Additional Information.
- Render expertise as one semantic list that may use two visual CSS grid columns.
- Treat phone and portrait as optional. Embed a supplied JPEG, PNG, or WebP portrait into the HTML;
  never copy a private portrait into this skill.
- Do not add icons, charts, text boxes, page-number footers, or decorative sidebars.
- Keep dates after role titles in DOM order even when CSS aligns them to the right.
- Prefer a compact A4 result, but allow natural pagination; do not shrink text or force one page.
- Keep evidence IDs in the JSON only. Never render them in the CV.
- Normalize Unicode dash glyphs to the standard ASCII hyphen in polished HTML and PDF output while
  preserving input JSON and approved evidence unchanged.
- Render certification names without a repeated issuer label. Keep an issuer in structured
  metadata when useful, but do not append it to the displayed credential name.

## Boundaries

- Do not require a database, setup workflow, or external application state.
- Use the bundled renderer for routine validation and output.
- Change the template only when the user asks for a layout change; tailor content in JSON.
