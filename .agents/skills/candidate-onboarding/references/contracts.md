# Onboarding contracts

Use UTF-8 JSON. Keep the onboarding draft and preview under
`candidate/proposals/` in the private data directory.

## Draft

Candidate `name` is required. Use `null` for an unknown scalar. Do not copy claims generated in
earlier applications. Put ambiguous or missing material facts in `open_questions` instead of
guessing them.

The draft contains `schema_version: 1.0`, a `candidate` object, and arrays named `summary`,
`expertise`, `technical_skills`, `experience`, `education`, `certifications`, `languages`,
`career_interests`, and `open_questions`.

The short sections and experience bullets are arrays of strings. Experience, education, and
certifications are arrays of objects. Experience requires `title`, `organization`, and `bullets`;
education requires `credential` and `institution`; certification requires `text`.

## Preview and approval

The preview embeds the normalized draft plus SHA-256 hashes of the draft and source CV. Approval
verifies both hashes, then creates the evidence pool, `role-profiles/general.json`, and a private
copy under `candidate/sources/`. The CV is recorded as a `raw_cv` source. Each extracted fact is
approved only after the candidate approves the preview. Later changes use
`candidate-evidence-manager`.
