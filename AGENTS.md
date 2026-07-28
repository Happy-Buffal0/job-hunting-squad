# Repository guidance

- Use the `job-application` skill for CV, cover-letter, outreach, and job-tailoring work.
- Use `candidate-onboarding` for one-time private data setup from an existing CV. Never bootstrap
  candidate data during an application workflow.
- Use `application-tracker` for registry queries, lifecycle status updates, outcomes, submission
  tracking, timelines, and follow-ups. It takes priority over `job-application` when no application
  content is being created or revised.
- Keep candidate claims traceable to approved evidence IDs.
- Use the local SQLite application registry for every application. Reserve the application ID
  before creating its workspace, import artifacts at each completed phase, and use registry
  lifecycle commands rather than editing the top-level application status directly.
- Use `set-status-bulk` for multi-application lifecycle updates so validation and writes are
  all-or-nothing.
- Treat registry conflicts or an unavailable registry as blockers; never finish an application as
  a file-only package.
- Keep sequential application stages in the root agent. Delegate only genuinely parallel drafting
  and one independent final audit; use file handoffs and concise summaries.
- Preview CV and cover letter before the audit. After approval, render concurrently without
  changing prose.
- Use `cv-renderer` for portable HTML/PDF rendering and keep personal inputs outside the repository.
- Keep document-generation contracts independent of external databases and application services;
  the repository workflow still requires its local SQLite registry for lifecycle tracking.
- Run `pytest` and `ruff check .` before completing implementation changes.
