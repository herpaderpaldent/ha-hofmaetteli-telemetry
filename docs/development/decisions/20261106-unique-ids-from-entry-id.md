---
id: 20261106-unique-ids-from-entry-id
status: accepted
migrated-from: docs/development/DECISIONS.md
---

# Unique IDs from the entry ID and the remote entity ID

## Context

Mirrored entities need stable unique IDs. The server has no serial number or account ID, and its URL
must not be a unique ID.

## Decision

Unique ID is `{entry_id}_{remote_entity_id}`; the receive device is identified by the entry ID.

## Rationale

- The entry ID is stable for the life of the entry, survives a URL change through reconfigure, and is unique
- The remote entity ID is unique per server

## Consequences

- Removing and re-adding the integration creates new unique IDs; entity history does not carry over
