---
name: candidate-evidence-manager
description: Capture, validate, approve, revise, supersede, or revoke candidate evidence in a canonical private evidence pool and materialize compact role-based candidate contexts. Use when a candidate supplies additional experience, clarifies a gap, corrects an existing claim, or asks to enrich or update reusable candidate data.
---

# Candidate evidence manager

Read [references/contracts.md](references/contracts.md) before creating a proposal or changing a
pool.

## Workflow

1. Resolve the private candidate directory from `JOB_HUNTING_DATA_DIR`. Keep the pool, role
   profiles, proposals, and generated contexts outside the repository.
2. Require `candidate-evidence-pool.json` and treat it as the only factual source of truth. If the
   pool is absent or invalid, stop; never create, convert, or infer candidate data during an
   application workflow.
3. Keep lightweight, approved role profiles under `candidate/role-profiles/`. They may contain
   title aliases, evidence-ID selections, and presentation order, but never copied candidate facts.
   Resolve the longest title-alias match and use the one explicit fallback when no alias matches.
4. Treat candidate statements made during gap discussions as possible evidence, not approved
   evidence. Ignore hypotheticals, job-ad wording, generated prose, and general knowledge.
5. Ask only for material missing substantiation: context, approximate period, experience type,
   responsibilities, tools, outcome, and uncertainty. Never infer `proficient` or `expert` from
   familiarity.
6. Write a proposal JSON containing one new candidate-confirmation source, bounded evidence
   changes, and only necessary JSON-pointer patches for reusable candidate metadata.
7. Run `validate-proposal`, then `preview`. Present the exact factual changes and projected pool
   version to the candidate. Do not approve on implied consent.
8. After explicit approval, run `approve` with `--approved-by candidate`. The command revises only
   the pool. Do not edit the pool manually or generate a parallel root profile.
9. Validate the pool and affected role profiles. Report the new pool snapshot version and evidence
   IDs.
10. For an active application from `captured` through `awaiting_content_approval`, show how the new
    evidence changes its evidence map, then rematerialize its compact `candidate-context.json`.
    Never rewrite a `rendered`, `submitted`, `interview`, `offer`, `rejected`, `withdrawn`, or
    `closed` application snapshot.

## Commands

Run from this skill directory with the repository virtual environment:

```powershell
python scripts/candidate_evidence.py validate-pool POOL.json
python scripts/candidate_evidence.py validate-proposal POOL.json PROPOSAL.json
python scripts/candidate_evidence.py preview POOL.json PROPOSAL.json PREVIEW.json
python scripts/candidate_evidence.py approve POOL.json PROPOSAL.json `
  --approved-by candidate
python scripts/candidate_evidence.py validate-role-profile POOL.json ROLE-PROFILE.json
python scripts/candidate_evidence.py resolve-role-profile POOL.json ROLE-PROFILES-DIR "Job title"
python scripts/candidate_evidence.py materialize-context `
  POOL.json ROLE-PROFILE.json CANDIDATE-CONTEXT.json `
  --application-id APP-2026-001 --evidence-source EVIDENCE-MAP.json
```

## Guardrails

- Require explicit candidate approval for factual creation, revision, strengthening,
  supersession, or revocation.
- Permit automatic formatting and schema normalization only when meaning is unchanged.
- Preserve stable evidence IDs. Revise the same ID only when clarifying the same material claim;
  create a new ID for a materially different claim.
- Keep prior revisions and source records. Never silently delete evidence history.
- Store uncertainty explicitly in attributes.
- Keep sensitive contact evidence in the pool; do not print confidential values in summaries.
- Role profiles express relevance and ordering, not new factual evidence. Factual changes still
  require an approved pool proposal.
- Materialized candidate contexts contain only selected active, approved evidence and remain
  compatible with renderer validation.
- Never invoke data-layout maintenance, conversion, or historical-output relocation from this
  skill.
