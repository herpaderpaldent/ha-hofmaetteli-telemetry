---
id: 20261106-server-receive-time-freshness
status: accepted
migrated-from: docs/development/DECISIONS.md
---

# The server's receive time decides freshness

## Context

The server flags an entity as `stale` when its timestamp is too old (5 hours by default). The older YAML
automation sent the entity's `last_changed`, so a sensor that never changed looked stale even while pushed.

## Decision

The publisher does not send `last_changed`; the server stamps each value when it receives it.

## Rationale

- Combined with the 4-hour heartbeat, `stale` then means "the sender is gone", which is what a receiver wants to
  know

## Consequences

- Installations still pushing with the old YAML automation show unchanged sensors as stale (documented in the README)
