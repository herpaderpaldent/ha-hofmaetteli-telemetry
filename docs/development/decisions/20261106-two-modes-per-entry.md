---
id: 20261106-two-modes-per-entry
status: accepted
migrated-from: docs/development/DECISIONS.md
---

# One integration, two modes per config entry

## Context

Sending entities to the server and showing entities from it are both needed, often on different
Home Assistant installations, sometimes on the same one.

## Decision

One integration whose config flow starts with a menu. The choice is stored as `mode` (`share` or
`receive`) in the entry data, and setup branches on it.

## Rationale

- Users install and find one integration, with the same URL, token and SSL handling for both directions
- The API client, validation and reauth are shared
- Two entries cover a Home Assistant that does both

## Consequences

- `__init__.py`, the options flow, reconfigure and diagnostics all branch on the mode
- `entry.runtime_data` has an optional coordinator and an optional publisher; exactly one is set
