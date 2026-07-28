---
name: application-tracker
description: Inspect and maintain the local job-application registry, including URL queue queries, pipeline queries, lifecycle status updates, submissions, outcomes, timelines, and follow-ups. Use for queue-only, status-only, or other registry-only tasks; this skill takes priority over job-application when no application content is being created or revised.
---

# Application tracker

Read [references/lifecycle.md](references/lifecycle.md) before changing status.

## Workflow

1. Resolve the configured private data directory and confirm the SQLite registry is available.
   Treat an unavailable registry as a blocker.
2. Use `scripts/application_registry.py list`, `show`, and `history` to resolve an application, or
   `queue-list` to inspect URL dispatch items. Resolve a unique employer, role, application ID, or
   queue ID automatically; ask when multiple records match.
3. For read-only pipeline, history, artifact, or due-follow-up questions, return only the requested
   registry information. Do not invoke `job-application`.
4. Before a lifecycle write, verify the requested transition against the lifecycle reference.
   Require an explicit correction request and reason for backward, terminal-state, or otherwise
   unusual transitions. Do not infer rejection reasons or outcome details.
5. Use `set-status` for one exact application ID. Use `set-status-bulk` for two or more IDs so all
   targets are validated before any record changes. If any target is missing, ambiguous, or
   conflicted, apply none of the requested bulk changes.
6. Use the current Europe/Amsterdam time unless the candidate supplies a date or timestamp. Keep
   the candidate's factual wording in a concise timeline note.
7. Use `follow-up`, `complete-follow-up`, and `due` for follow-up tracking. Never invent a due date.
8. After every application mutation, run `show` and `history` for the affected applications and
   report the verified result. A status that already matches creates no duplicate event. After a
   queue mutation, verify the exact item with `queue-list --json`.
9. For queue-only requests, use `queue-list`, `queue-retry`, and `queue-cancel`. Retry only blocked
   items and cancel only queued or blocked items. Do not claim or process a URL under this skill;
   content-producing queue work belongs to `job-application`.

## Commands

Run `--help` for the complete CLI. Common mutations:

```powershell
.venv\Scripts\python.exe scripts\application_registry.py set-status `
  APP-2026-001 submitted --note "Candidate confirmed submission"
.venv\Scripts\python.exe scripts\application_registry.py set-status-bulk submitted `
  APP-2026-001 APP-2026-002 --note "Candidate confirmed both submissions"
.venv\Scripts\python.exe scripts\application_registry.py follow-up `
  APP-2026-001 2026-07-24 --note "Check for an update"
.venv\Scripts\python.exe scripts\application_registry.py queue-retry 3
.venv\Scripts\python.exe scripts\application_registry.py queue-cancel 4
```

## Boundaries

- Use registry lifecycle commands; never edit top-level application status directly.
- Stop on registry/JSON conflicts. Never choose database or JSON authority automatically.
- Do not modify job briefs, evidence maps, candidate contexts, CVs, motivatiebrieven, outreach, or
  rendered files.
- Do not start job analysis, drafting, review, or rendering for a registry-only request.
- Do not send follow-ups or external messages; track them only.
