# Portable contracts

Use UTF-8 JSON files. Preserve unknown values as `null`; do not guess them. Every candidate claim
must resolve to at least one approved ID in the candidate context.

## Candidate context

For pool-first applications, `candidate-context.json` contains:

- `schema_version`: `"1.0"`.
- `context_type`: `"candidate_context"`, plus `context_id`.
- `approval`: object with `status: "approved"`, `approved_at`, and optional `approved_by`.
- `candidate`: object containing contact fields and `evidence_ids` supporting them. Use the
  `cv-renderer` input schema for the contact-field shape.
- `evidence`: array of records with unique `id`, `category`, `statement`, `source`, `approved`, and
  optional `attributes`. Store exact dates, titles, organizations, skills, and metrics in
  `attributes` when structured values are available.
- `pool_snapshot` and `role_profile` version metadata.

Reject an unapproved context. Ignore any evidence record whose `approved` value is not `true`.
Generated summaries and previous application drafts are not evidence records.

## Role profile

A role profile is an approved, versioned lens containing title aliases, baseline evidence IDs, and
presentation order. It contains no copied candidate facts. Resolve the longest normalized
whole-alias match, use the single fallback when no alias matches, and permit an explicit override
for a hybrid title.

## Candidate evidence pool

Treat `candidate-evidence-pool.json` as the authoritative reusable evidence source.
Search all pool entries whose lifecycle status is `active`, using only their current approved
revision. Evidence discovery must not be limited to the role profile, candidate context, or records
referenced by canonical presentation fields. The pool retains stable evidence IDs, source
provenance, revisions, and lifecycle state.

Materialize the approved role baseline into the application workspace, then add the evidence IDs
selected by the evidence map and final writer claim-support records. The resulting compact
`candidate-context.json` becomes the application's immutable evidence snapshot so documents remain
reproducible without copying the whole pool.

When a candidate supplies additional factual information while discussing a gap, do not add it
directly to an application draft or context copy. Create and validate an evidence proposal, obtain
explicit candidate approval, enrich the pool, and materialize a new candidate context. Show the
resulting evidence-map changes before an active application adopts it. Never rewrite snapshots for
applications in `rendered`, `submitted`, `interview`, `offer`, `rejected`, `withdrawn`, or `closed`.

## Job brief

`job-brief.json` contains `source`, `retrieved_at`, `employer`, `role`, `location`, `language`,
`facts`, `requirements`, `keywords`, and `application_instructions`. Each requirement contains a
stable `id`, source wording, normalized wording, priority, and uncertainty notes.

## Application candidate-context reference

Keep the existing top-level `profile_version_id` for registry compatibility and add:

```json
{
  "candidate_context": {
    "path": "candidate-context.json",
    "context_id": "CTX-APP-2026-001",
    "pool_id": "PROFILE-CANDIDATE-EVIDENCE-POOL",
    "pool_snapshot_sequence": 6,
    "pool_version_id": "PROFILE-CANDIDATE-V006",
    "role_profile_id": "ROLE-BUSINESS-ANALYST",
    "role_profile_version_id": "ROLE-BUSINESS-ANALYST-V001"
  },
  "artifacts": {
    "candidate_context": "candidate-context.json"
  }
}
```

The application ID plus these versions makes the selected evidence input reproducible. Do not add
this reference retroactively to a historical application.

## Evidence map

`evidence-map.json` contains one item per requirement: `requirement_id`, `evidence_ids`, `strength`
(`strong`, `partial`, or `gap`), and `rationale`. A gap has an empty evidence-ID list.

## Writer outputs

Writers return document content plus `claim_support`, an array mapping each factual candidate claim
to evidence IDs. CV content must also follow the `cv-renderer` input schema when that skill is
installed alongside this one. Cover-letter content must follow the `cover-letter-renderer` input
schema when that skill is installed alongside this one; join role and employer from application
JSON instead of duplicating them in cover-letter metadata. Employer and role claims cite job-brief
requirement or fact IDs instead of candidate evidence IDs.

Use the standard ASCII hyphen in polished document and outreach prose. Renderers must normalize
Unicode dash glyphs defensively while leaving preserved sources, evidence, and structured inputs
unchanged.

## HR/ATS fit review

`fit-review.json` contains `status` (`pass` or `changes_required`), `iteration` (1 or 2),
`recommendation` (`strong_match`, `possible_match`, or `weak_match`), `scores`, `coverage`,
`findings`, and `revision_plan`.

Scores are integer heuristics from 0 through 100 for `mandatory_requirement_coverage`,
`preferred_requirement_coverage`, `evidence_strength`, `ats_keyword_alignment`,
`recruiter_clarity`, and `motivation_quality`. They describe the supplied drafts against the
approved job brief; they do not simulate an employer's proprietary ATS.

Each coverage item includes `requirement_id`, `document_locations`, `evidence_ids`, and `strength`
(`strong`, `partial`, or `gap`). Each finding includes severity, category, document, location,
requirement IDs, evidence IDs, explanation, and requested change. Each revision-plan item names the
responsible writer, document, finding IDs, and bounded instruction. Do not request invented claims,
turn gaps into expertise, or introduce evidence IDs absent from the approved context.

Run at most two fit-review iterations. A genuine requirement gap is reported and does not by itself
block rendering after user approval. Unsupported claims, factual conflicts, and fixable important
content problems remain blocking.

## Final review

`review.json` contains `status` (`pass` or `changes_required`) and `findings`. Each finding includes
severity, document, claim or location, evidence IDs inspected, explanation, and requested change.
Unsupported claims and conflicting dates, titles, organizations, or metrics are blocking. Run this
review after the final fit-review revision and any draft-render layout corrections. Then obtain
user content approval before deterministic final rendering. If content changes after the review,
repeat the review before approval.

## Suggested workspace

```text
application-workspace/
  source.txt
  candidate-context.json
  job-brief.json
  evidence-map.json
  cv-content.json
  cover-letter-content.json
  outreach-draft.md
  fit-review.json
  review.json
  preview/
```

Keep this workspace private and outside the skill folder. Final polished files live separately:

```text
output/
  APP-2026-001 - Product Owner/
    cv.html
    cv.pdf
    motivatiebrief.html
    motivatiebrief.pdf
```

Store those paths in `application.json` under `artifacts.outputs.cv` and
`artifacts.outputs.motivatiebrief`. Sanitize invalid path characters and shorten exceptionally long
role components deterministically; the application ID remains authoritative.
