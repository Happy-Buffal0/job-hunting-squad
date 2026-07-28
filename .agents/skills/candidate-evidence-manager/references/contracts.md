# Candidate evidence contracts

Use UTF-8 JSON. Preserve unknown values as `null`; never guess them.

## Evidence pool

`candidate-evidence-pool.json` contains:

- `schema_version`: `"1.0"`.
- `pool_id` and `profile_id`.
- `created_at`, `updated_at`, `latest_profile_version_id`, and `snapshot_sequence`.
- `latest_snapshot`: metadata for the current approved pool version.
- `sources`: immutable source records. Candidate confirmations use `type: "user_confirmation"`.
- `canonical_profile`: reusable candidate metadata such as contact fields, excluding sources,
  evidence, approval, and version metadata.
- `evidence`: stable records with `id`, lifecycle `status` (`active`, `superseded`, or `revoked`),
  `current_revision`, and immutable `revisions`. Each revision wraps one evidence `record`.
- `change_history`: approved proposal and maintenance history.

An active current revision must have `approved: true`. Every `evidence_ids` reference in the
canonical projection must resolve to an active approved record.

## Proposal

```json
{
  "schema_version": "1.0",
  "proposal_id": "PROP-2026-001",
  "captured_at": "2026-07-17T12:00:00+02:00",
  "rationale": "Candidate clarified Python experience after a gap review.",
  "source": {
    "id": "SRC-USER-004",
    "type": "user_confirmation",
    "captured_at": "2026-07-17",
    "notes": "Candidate supplied project context and period."
  },
  "evidence_changes": [
    {
      "action": "create",
      "evidence_id": "E-TECH-005",
      "record": {
        "category": "technical_skill",
        "statement": "Used Python for data preparation in the stated project context.",
        "source": {"source_ids": ["SRC-USER-004"]},
        "approved": false,
        "attributes": {
          "tool": "Python",
          "experience_type": "project",
          "context": "Candidate-confirmed context",
          "period": "Candidate-confirmed period"
        }
      }
    }
  ],
  "projection_patches": [
    {
      "op": "add",
      "path": "/technical_skills/-",
      "value": {"text": "Python", "evidence_ids": ["E-TECH-005"]}
    }
  ]
}
```

Evidence actions:

- `create`: new stable ID and revision 1.
- `revise`: new immutable revision of the same material claim.
- `revoke`: make a record unavailable without deleting history.
- `supersede`: make a record unavailable and identify `superseded_by`.

For `create` and `revise`, the proposed record must cite the proposal source and must not already
be approved. Approval is applied only by the deterministic command after candidate consent.

Projection patches use JSON Pointer and support `add`, `replace`, and `remove`. They operate only on
`canonical_profile`; they cannot modify evidence, sources, approval, or snapshot metadata.

## Role profile

Each file under `candidate/role-profiles/` is a lightweight presentation lens:

- `schema_version`: `"1.0"`.
- Stable `role_profile_id` and versioned `role_profile_version_id`.
- `display_name`, `title_aliases`, and optional `is_fallback: true`.
- `approval` with `status: "approved"`.
- `baseline_evidence_ids`, containing only active approved IDs from the pool.
- Optional `section_order`.

Role profiles never duplicate evidence statements, employment records, dates, metrics, or contact
data. Resolve profiles using the longest normalized whole-alias match. Exactly one fallback must be
available when no alias matches. Adding or reordering evidence references changes presentation,
not candidate facts.

## Materialized candidate context

`candidate-context.json` is a compact, immutable application input. It contains:

- `context_type: "candidate_context"` and a stable `context_id`.
- `pool_snapshot` with the pool ID, sequence, and approved version.
- Selected `role_profile` version metadata.
- Approved candidate contact fields.
- Only the active approved evidence selected by the role profile, evidence map, and final writer
  claim-support records.
- Only source records needed by that selected evidence.

The context deliberately omits the pool's large reusable metadata projection. Search the full pool
before selection; never treat the context as the evidence-discovery boundary. Historical
application contexts remain immutable.
