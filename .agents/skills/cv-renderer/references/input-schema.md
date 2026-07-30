# Input contract

Pass one UTF-8 JSON object to `scripts/render_cv.py`. Keep all arrays in the intended reading
order. The renderer validates required fields and evidence references before producing output.

Use this shape:

```json
{
  "candidate": {
    "name": "Candidate Name",
    "headline": "Business Analyst",
    "location": "Rotterdam, Netherlands",
    "email": "candidate@example.com",
    "phone": null,
    "work_authorization": "Authorized to work in the Netherlands - no sponsorship required",
    "links": [{"label": "LinkedIn", "url": "https://www.linkedin.com/in/example"}],
    "photo": null,
    "evidence_ids": ["E-CONTACT-01"]
  },
  "summary": [
    {"text": "Evidence-backed professional summary.", "evidence_ids": ["E-EXP-01"]}
  ],
  "skills": [
    {"text": "Business Analysis", "evidence_ids": ["E-SKILL-01"]}
  ],
  "technical_skills": [
    {"text": "Databricks", "evidence_ids": ["E-TECH-01"]}
  ],
  "experience": [
    {
      "title": "Business Analyst",
      "organization": "Example Bank",
      "engagement_via": "Example Consultancy",
      "location": "Amsterdam",
      "start": "May 2023",
      "end": "May 2024",
      "evidence_ids": ["E-ROLE-01"],
      "bullets": [
        {"text": "Translated business needs into prioritized requirements.", "evidence_ids": ["E-BULLET-01"]}
      ]
    }
  ],
  "education": [
    {
      "credential": "MSc, Example Subject",
      "institution": "Example University",
      "location": "Rotterdam",
      "start": "2020",
      "end": "2022",
      "details": "",
      "evidence_ids": ["E-EDU-01"]
    }
  ],
  "certifications": [
    {
      "text": "Example Certification",
      "issuer": "Example Issuer",
      "url": "https://example.com/credential",
      "evidence_ids": ["E-CERT-01"]
    }
  ],
  "languages": [
    {"text": "English - Professional", "evidence_ids": ["E-LANG-01"]}
  ]
}
```

Rules:

- Require every `evidence_ids` array to contain at least one approved ID.
- Use an empty array for any optional section that should not render.
- Omit `technical_skills` to treat it as an empty array.
- Use an empty string for optional scalar fields such as `engagement_via`, `details`, or dates.
- Use `null` or omit optional `candidate.phone`, `candidate.work_authorization`, and
  `candidate.photo` fields.
- When supplying a portrait, use
  `{"path": "relative/or/absolute/photo.png", "alt": "Portrait of Candidate Name"}`. Resolve
  relative paths from the input JSON directory and keep private image files outside this skill.
- Use `Present` for a current role's `end` value.
- Keep links as absolute `https://` URLs.
- Certification `url` is optional; when present it must be an absolute `https://` URL.
- Certification `text` should contain the credential name only. Put the awarding organization in
  optional `issuer` metadata; the issuer is intentionally not rendered. For backward compatibility,
  when `text` ends with the supplied issuer, the renderer removes that redundant suffix.
- Polished HTML and PDF normalize Unicode dash glyphs to the ASCII hyphen without changing the
  input JSON.
- Keep evidence IDs out of prose; the template never renders them.
