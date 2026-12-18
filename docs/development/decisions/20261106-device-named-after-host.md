---
id: 20261106-device-named-after-host
status: accepted
migrated-from: docs/development/DECISIONS.md
---

# Device named after the server host

## Context

The device took its name from the entry title, so titling the receive entry "Receiving from …" to match
"Sharing to …" would also have changed the device name and every new entity ID derived from it.

## Decision

The device name is the host of the server URL; the entry title is independent of it.

## Rationale

- Entity IDs stay `sensor.<host>_<name>`, as documented in the README
- Renaming the entry no longer has side effects on the device

## Consequences

- After a reconfigure to a different host, the device name follows the new host (unless the user renamed the device)
