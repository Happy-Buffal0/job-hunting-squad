# Job Hunting Squad

Codex skills that turn your existing CV into tailored, evidence-backed job applications.

Your candidate data and generated documents stay in a private folder outside this repository.
Codex asks for approval before saving CV facts or producing final application documents.

## Start here

You need Python 3.12, [uv](https://docs.astral.sh/uv/), and Codex.

From this repository, install the required packages:

```powershell
uv sync --extra pdf
uv run playwright install chromium
```

Open this repository in Codex so it can discover the skills in `.agents/skills`.

### 1. Set up your candidate data

Choose a private folder outside this repository and give Codex your existing CV:

```text
Use $candidate-onboarding with my CV at C:\path\to\my-cv.pdf.
Store my private data in C:\path\to\job-hunting-data.
```

Codex will:

1. Create the private data folders and local registry.
2. Extract factual information from your CV.
3. Show you the extracted information and any open questions.
4. Ask for your approval before saving your candidate profile.

The folder will look like this:

```text
job-hunting-data/
  candidate/
  applications/
  output/
  job-hunting.sqlite3
```

Do not commit this folder to Git.

### 2. Create your first application

Give Codex a job URL:

```text
Use $job-application for https://example.com/jobs/123.
```

Codex will analyze the job, compare it with your approved experience, show genuine gaps, and ask
for approval before drafting. Final CV and cover-letter files are saved under `output/`.

### 3. Track what happens next

After applying, tell Codex what changed:

```text
Use $application-tracker to mark APP-2026-001 as submitted.
```

You can also ask to view your pipeline, record interviews or outcomes, and schedule follow-ups.

## Included skills

- `candidate-onboarding` creates your private data folder from an existing CV.
- `job-application` prepares and reviews a tailored application.
- `application-tracker` tracks applications, outcomes, and follow-ups.
- `candidate-evidence-manager` updates approved candidate information.
- `cv-renderer` and `cover-letter-renderer` create HTML and PDF documents.

## Development

```powershell
uv sync --extra dev
uv run pytest
uv run ruff check .
```

## License

Copyright (c) 2026 Happy-Buffal0. Licensed under the GNU Affero General Public License v3.0 only.
See [LICENSE](LICENSE).
