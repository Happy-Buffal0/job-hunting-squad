# Drafting and review orchestration

Read this reference after the job brief and evidence map are approved.

1. Set status to `drafting`. Draft CV content, motivatiebrief, and outreach as bounded artifacts.
   Keep serial work in the root agent; for three genuinely parallel artifacts, let the root own one
   and delegate two.
2. Give writers only contract-defined input and output paths. Require direct artifact writes,
   validation, and concise summaries rather than document payloads in messages.
3. Set status to `reviewing` and run the HR/ATS fit review in the root agent. Apply mechanical
   changes locally and return only substantive prose or evidence-selection revisions to the
   responsible writer. Run at most two iterations and stop after the first pass.
4. Render draft CV and motivatiebrief previews concurrently when available. Check page flow,
   wrapping, links, selectable-text order, and absence of Unicode dash glyphs in polished output.
   If a layout change alters meaning or adds a claim, rerun the affected fit check.
5. After fit and layout corrections, use one fresh independent `application_reviewer`. Pass only
   completed artifacts and contracts. Audit factual support, dates, metrics, duplication, language,
   claim paths, and cross-document consistency.
6. Resolve blocking findings. Repeat previews and the final audit after content changes.

Use parallel tool calls, not subagents, for deterministic rendering, JSON validation, registry
operations, and hashing. Preserve gaps; never introduce unsupported keywords as expertise.
