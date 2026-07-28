---
name: cover-letter-renderer
description: Render evidence-backed cover-letter JSON with joined application and compact candidate-context data as A4 HTML, plain text, and PDF. Use when Codex needs to validate, preview, or export a reviewed motivatiebrief with optional private signature artwork.
---

# Cover letter renderer

Read [references/input-schema.md](references/input-schema.md) before preparing inputs.

## Workflow

1. Obtain one cover-letter JSON file, its referenced application JSON, and its approved compact
   candidate-context JSON.
2. Ensure every candidate claim maps to approved evidence IDs and every application reference
   resolves in the supplied application file.
3. Keep role, employer, and candidate header data normalized in their source files. Use supported
   placeholders in letter paragraphs instead of copying changing application values.
4. Run `python scripts/render_cover_letter.py LETTER.json APPLICATION.json CONTEXT.json OUTPUT.html`.
5. Add `--text OUTPUT.txt` for a flattened plain-text artifact and `--pdf OUTPUT.pdf` when
   Chromium is available through Playwright.
6. Use `--allow-draft` only for layout previews. Final rendering requires `review.status: "pass"`.
7. Inspect page flow, wrapping, link text, optional signature placement, and selectable-text order.

## Layout rules

- Keep the A4 Inter-first design, blue `MOTIVATIEBRIEF` heading, bold applying-for line, compact
  contact row, thin blue rule, readable paragraphs, and text-first closing from the approved
  reference layout.
- Resolve the applying-for role and employer from application JSON. Resolve name and contact data
  from candidate-context JSON.
- Keep the complete editable prose in `body.paragraphs`; never hard-code candidate or job prose in
  the HTML template.
- Treat phone and signature as optional. Read a private signature image from the data workspace,
  embed it into output HTML, and never copy it into this skill.
- Keep evidence IDs and application references out of polished output.
- Normalize en dashes, em dashes, and related long dash glyphs to the standard ASCII hyphen in
  polished HTML, text, and PDF output while preserving source records unchanged.
- Select a readable body-density tier from the letter length, aiming to use roughly 80% of the
  available body area for typical letters without shrinking longer letters to force one page.
- Allow natural pagination; never shrink text to force one page.

## Boundaries

- Do not draft, strengthen, or repair prose during rendering.
- Do not accept an unapproved candidate context or unapproved evidence record.
- Do not treat previous cover letters, job advertisements, or generated prose as candidate
  evidence.
- Do not require a database, application service, or repository-specific CLI.
