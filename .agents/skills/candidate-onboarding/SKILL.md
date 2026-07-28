---
name: candidate-onboarding
description: Set up the private job-hunting data directory and create the first approved candidate evidence pool and fallback role profile from an existing CV. Use when a new user has a PDF, DOCX, or text CV but has not yet initialized candidate data; do not use to update an existing evidence pool.
---

# Candidate onboarding

Read [references/contracts.md](references/contracts.md) before creating the onboarding draft.

## Workflow

1. Locate the existing CV. Use the appropriate document-reading skill for PDF or DOCX input.
2. Resolve `JOB_HUNTING_DATA_DIR`. If it is not configured, ask the user where to keep private data
   outside the repository. Never place candidate data in the repository.
3. Run `init-data-dir`, add the resolved path to the repository's ignored `.env.local`, and
   initialize the registry with `scripts/application_registry.py --data-dir DATA_DIR init`.
4. Extract only facts stated in the CV. Preserve unknown values as `null` or empty arrays, record
   uncertainties in `open_questions`, and write the draft inside `candidate/proposals/`.
5. Run `preview`. Show the user the source file, all extracted facts, and open questions. Make
   corrections in the draft and regenerate the preview as needed.
6. Require explicit approval of that exact preview. Do not treat the CV, silence, or a request to
   start a job application as approval.
7. After approval, run `approve --approved-by candidate`. This creates the initial evidence pool,
   copies the source CV into private storage, and creates one approved fallback role profile.
8. Validate the new pool and role profile with the `candidate-evidence-manager` script and confirm
   the registry was initialized. Report the private paths and initial profile version without
   printing confidential contact values.

## Commands

Run from the repository root with its virtual environment:

```powershell
.venv\Scripts\python.exe .agents\skills\candidate-onboarding\scripts\onboard_candidate.py `
  init-data-dir DATA_DIR

.venv\Scripts\python.exe .agents\skills\candidate-onboarding\scripts\onboard_candidate.py `
  preview DRAFT.json EXISTING-CV.pdf PREVIEW.json

.venv\Scripts\python.exe .agents\skills\candidate-onboarding\scripts\onboard_candidate.py `
  approve PREVIEW.json DATA_DIR --approved-by candidate
```

## Boundaries

- Stop if `candidate/candidate-evidence-pool.json` already exists; use
  `candidate-evidence-manager` for later additions or corrections.
- Treat extracted CV text as proposed evidence until the candidate explicitly approves it.
- Do not infer proficiency, outcomes, dates, work authorization, or personal details.
- Do not begin a job application until onboarding and validation succeed.
- Never overwrite an existing pool, role profile, source CV, registry, or application.
