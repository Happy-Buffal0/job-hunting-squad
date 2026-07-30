---
name: job-application
description: Create and review evidence-backed CV, motivatiebrief, and hiring-manager outreach packs from a job URL or supplied job description and approved candidate evidence. Use for job analysis, evidence matching, application drafting, fit review, auditing, and rendering; do not use for status-only, outcome-only, pipeline, history, or follow-up tasks handled by application-tracker.
---

# Job application workflow

Read [references/contracts.md](references/contracts.md) before preparing inputs or agent tasks.
For multi-URL dispatch, also read [references/queue.md](references/queue.md). Before drafting or
review, read [references/orchestration.md](references/orchestration.md).

## Workflow

1. Resolve the private data directory and verify the local SQLite registry. Initialize it when
   absent, then reserve the next ID with `scripts/application_registry.py reserve-id`. A queue claim
   already reserves its ID; never reserve another. Do not choose IDs manually or continue
   file-only. Preflight requested renderers, Playwright, and Chromium before drafting.
2. Obtain either a job URL or supplied job description, then require and validate the canonical
   `candidate-evidence-pool.json` as the authoritative evidence source. Resolve an approved role
   profile from `candidate/role-profiles/` by job-title alias, using the explicit fallback or a
   user override when needed. Stop if the pool or role profiles are unavailable; never convert
   candidate data during an application.
3. If given a URL, retrieve the job page and preserve its URL, retrieval date, and relevant text.
   If access fails, ask for the description; do not reconstruct missing requirements.
4. Create the private application workspace with the reserved ID. Materialize an initial compact
   `candidate-context.json` from the selected role profile and pool. Record its context ID, pool
   version, and role-profile version in `application.json`, set registry status `captured`, then
   run the registry import so the reservation is consumed and available artifacts are indexed.
5. Extract and lock job facts and normalized requirements before considering candidate evidence.
   Keep source wording separate from analysis and preserve uncertainty.
6. After locking the job brief, search every active evidence record's current approved revision in
   the canonical pool; do not limit discovery to the role profile or materialized context. Map
   every requirement to evidence IDs, then rematerialize `candidate-context.json` with the role
   baseline plus evidence-map selections. Mark weak matches and gaps explicitly.
7. Import the completed brief artifacts, set registry status to `brief_ready`, and present the job
   brief, evidence map, genuine gaps, and missing application inputs. If the candidate responds to
   a gap with additional factual experience, pause application drafting and invoke the
   `candidate-evidence-manager` skill. Capture a proposal, obtain explicit evidence approval,
   materialize the new candidate context, and show the revised evidence-map impact. Do not update
   historical application snapshots.
8. Obtain approval for the final job brief and evidence map before drafting.
9. Follow [references/orchestration.md](references/orchestration.md) for drafting, fit review,
   previews, and the fresh independent `application_reviewer` audit. Include evidence IDs for every
   candidate claim and preserve genuine gaps. Before review, rematerialize the candidate context
   with the union of role-baseline, evidence-map, CV, and motivatiebrief claim-support IDs.
10. Import the reviewed artifacts, set registry status to `awaiting_content_approval`, and present
   the final content and gap summary to the user for approval.
11. After approval, render the final CV and motivatiebrief concurrently into
   `output/<application ID> - <sanitized role>/` as `cv.html`, `cv.pdf`,
   `motivatiebrief.html`, and `motivatiebrief.pdf`. Rendering must be deterministic from the
   audited content; do not revise prose after approval. If a renderer remains unavailable after the
   early preflight, return the validated structured content and state exactly which output is
   outstanding.
12. Store the four paths under `artifacts.outputs.cv` and
   `artifacts.outputs.motivatiebrief`, import the final artifacts, set registry status to
   `rendered`, verify the registry record, artifact index, review summaries, and timeline, then
   return file paths and a short gap summary.
   Draft outreach only; never discover recipients or send messages unless the user separately
   requests and authorizes those actions.
13. After registry verification, remove repository-local temporary directories created for that
   application. Resolve each target to an absolute path and verify it is a direct,
   application-scoped child of the repository root. Never delete the private application workspace,
   candidate data, final outputs, or an unverified/globbed path. Report failed cleanup without
   changing the verified lifecycle status.

## Registry rules

- Use only lifecycle statuses accepted by `scripts/application_registry.py`: `captured`,
  `brief_ready`, `drafting`, `reviewing`, `awaiting_content_approval`, `rendered`, `submitted`,
  `interview`, `offer`, `rejected`, `withdrawn`, or `closed`.
- After initial import, change lifecycle status with `set-status`; do not edit the top-level JSON
  status directly. Run `import` after artifact or review changes to refresh hashes and indexes.
- Treat status conflicts as blockers. Report them and obtain an explicit resolution; never apply
  `prefer-db` or `prefer-json` across all applications without confirming the intended authority.
- If the registry, configured private data directory, or required database operation is
  unavailable, stop and ask the user. Do not silently fall back to file-only completion.

## Boundaries

- Use the repository's local SQLite registry; do not require PostgreSQL or an external service.
- Do not use generated prose, a job advertisement, or general knowledge as candidate evidence.
- Treat HR/ATS scores as transparent heuristics, never as predictions from an employer's actual
  proprietary ATS.
- Keep evidence IDs in intermediate files; omit them from polished user-facing documents.
- Use the standard ASCII hyphen in polished CV, motivatiebrief, and outreach output. Normalize
  Unicode dash glyphs during rendering without rewriting preserved job sources or approved evidence.
- Write final documents directly to the unified output directory. Never create or relocate files
  through an obsolete output layout.
- Status-only, outcome, pipeline, history, follow-up, and queue-administration requests are handled
  by application-tracker.
