---
id: 20261106-receive-one-request-per-minute
status: accepted
migrated-from: docs/development/DECISIONS.md
---

# Receive: one coordinator request for all entities, every minute

## Context

The server only answers requests; it cannot notify a receiver.

## Decision

A `DataUpdateCoordinator` fetches `GET /entities?full=true` every 60 seconds, and every mirrored
entity reads its own entry from the result.

## Rationale

- One request per minute regardless of how many entities are selected, which keeps the server and any reverse proxy
  rate limit happy
- Failures map onto Home Assistant's standard handling: `ConfigEntryAuthFailed` for reauth, `UpdateFailed` with a
  bounded `retry_after` for rate limits

## Consequences

- Received values lag the sender by up to a minute
- The whole remote entity list is transferred each time, including entities nobody selected
