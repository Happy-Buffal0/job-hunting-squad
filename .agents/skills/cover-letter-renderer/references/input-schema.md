# Input contract

Pass three UTF-8 JSON objects to `scripts/render_cover_letter.py`: cover-letter content, its
application record, and its approved compact candidate context. IDs must agree across all three
files.

## Cover-letter content

```json
{
  "schema_version": "1.0",
  "document_type": "cover_letter",
  "document_version_id": "CL-APP-2026-001-V001",
  "application_id": "APP-2026-001",
  "candidate_context_id": "CTX-APP-2026-001",
  "status": "approved",
  "language": "en",
  "document_title": "MOTIVATIEBRIEF",
  "layout_id": "cover-letter-a4-reference-v1",
  "body": {
    "salutation": "Dear hiring team,",
    "paragraphs": [
      {
        "id": "CL-P01",
        "purpose": "role_motivation",
        "text": "I am applying for the {{ application.job.role }} position at {{ application.job.employer }}."
      }
    ],
    "closing": {
      "phrase": "Kind regards,",
      "name": "Candidate Name"
    }
  },
  "claim_support": [
    {
      "block_id": "CL-P01",
      "claim": "Role-specific motivation.",
      "candidate_evidence_ids": ["E-PREF-001"],
      "application_refs": ["job.role", "job.employer"],
      "job_fact_ids": [],
      "job_requirement_ids": []
    }
  ],
  "signature": {
    "enabled": false,
    "asset": "candidate/assets/signature.png"
  },
  "review": {
    "status": "pass",
    "unsupported_claims": []
  }
}
```

## Join rules

- Require `application_id` to equal `application.application_id`.
- Require `candidate_context_id` to equal `context.context_id`.
- Resolve role and employer from `application.job`; do not store an `applying_for` copy.
- Resolve name, location, email, phone, work-authorization display text, and links from
  `context.candidate`.
- Support only `{{ application.path.to.value }}` and `{{ context.path.to.value }}` placeholders.
  Reject missing paths and any other template expression.

## Evidence and body rules

- Require the candidate context and every referenced candidate evidence record to be approved.
- Give every paragraph a stable unique ID and at least one matching `claim_support` item.
- Keep the complete editable letter prose in `body.paragraphs`.
- Use `application_refs` only for paths that exist in the supplied application record.
- Keep `job_fact_ids` and `job_requirement_ids` for the full job-application workflow. They may be
  empty in a reference-layout draft.
- Require `review.status: "pass"` for final rendering. Use `--allow-draft` for previews only.
- Rendered output normalizes long dash glyphs to the standard ASCII `-`; source JSON and joined
  application values remain unchanged.
- The renderer selects a spacious, balanced, or compact body-density tier from resolved paragraph
  length to target approximately 80% use of the available body area for a typical one-page letter.

## Signature

- Treat `signature` as optional. When enabled, resolve `asset` from the private data root inferred
  from the candidate-context location.
- Accept JPEG, PNG, or WebP only. Embed the image as a data URI; do not copy it into the skill.
- If the image is disabled, render a text-only closing.
