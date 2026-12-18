---
id: 20261106-share-event-driven-publisher
status: accepted
migrated-from: docs/development/DECISIONS.md
---

# Share: event-driven publisher instead of a coordinator

## Context

Sharing is the opposite direction: local changes must reach the server, and a busy sensor must not
flood it.

## Decision

`coordinator/publisher.py` listens to state changes of the selected entities and pushes through a
single drain task, one `PUT` at a time, keeping only the newest pending state per entity. It also pushes everything
once at start and every 4 hours. `unknown` and `unavailable` are never sent. A failed push is dropped, not retried.

## Rationale

- A coordinator polls on an interval; sharing is triggered by changes
- One request at a time with coalescing bounds the load whatever the sensors do
- The heartbeat keeps a sensor that never changes from looking stale on the receiving side
- Skipping `unknown` / `unavailable` stops a restart from overwriting the last good value
- Retrying a failed push would send an outdated state; the next change or heartbeat sends a current one

## Consequences

- The publisher handles its own failures: reauth on a rejected token, waiting on a rate limit, logging once on other
  errors
- After an outage, an unchanged entity reaches the server only at the next heartbeat (at most 4 hours)
