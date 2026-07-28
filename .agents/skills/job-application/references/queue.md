# Interactive URL queue

Read this reference only when preparing application content from multiple queued URLs. For
queue-only listing, retry, or cancellation, use `application-tracker`.

The queue is an interactive durable dispatcher, not a background worker. It prepares each
application through `brief_ready`; the application registry owns later lifecycle stages.

1. Run registry `init`, then add the complete batch with `queue-add`. Insertion is atomic and
   canonical duplicates require an explicit `--force` request.
2. Check `queue-list --status active`. Resume its exact workspace when present; otherwise claim one
   FIFO item with `queue-claim`. Claiming reserves the application ID transactionally.
3. Scope every read, write, prompt, and delegated task to the active ID. Never load another queued
   application's source, brief, evidence map, or draft.
4. Complete capture, job brief, and evidence mapping, then stop at `brief_ready` pending candidate
   approval.
5. Import and verify the application before `queue-complete`. Completion ends dispatch only; it
   does not close the application.
6. On an item-specific prerequisite failure, use `queue-block` with the concrete reason and
   continue. `queue-retry` preserves the reserved ID. Registry conflicts or unavailability block
   the entire workflow.
7. After dispatch, present prepared briefs and blocked reasons together. Record approval per
   application ID and advance approved applications one at a time.

Queue items contain `queue_id`, original and canonical URLs, optional reserved `application_id`,
timestamps, attempt count, and the last blocking reason. States are `queued`, `active`,
`completed`, `blocked`, and `cancelled`. At most one item may be active.
