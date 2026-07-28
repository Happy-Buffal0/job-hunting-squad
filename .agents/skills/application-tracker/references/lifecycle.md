# Application lifecycle

Normal forward transitions are:

```text
captured -> brief_ready -> drafting -> reviewing -> awaiting_content_approval
         -> rendered -> submitted -> interview -> offer
                                  \-> rejected
                                  \-> withdrawn
```

`closed` may be used to administratively close a non-terminal application. `rejected`, `withdrawn`,
`offer`, and `closed` are terminal for ordinary tracking.

The job-application workflow owns the content-production transitions from `captured` through
`rendered`. Application-tracker may inspect those states, but status-only candidate reports most
often update `rendered` onward.

Require explicit correction wording and a reason before:

- moving backward;
- reopening a terminal application;
- skipping a content-production state outside the job-application workflow;
- replacing a previously recorded outcome.

For a correction, preserve the reason in the timeline note. Never infer a reason from the target
status alone.

Bulk updates are all-or-nothing. Resolve all references to exact application IDs and validate all
registry/JSON status pairs before invoking `set-status-bulk`.
