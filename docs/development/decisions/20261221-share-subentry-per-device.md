---
id: 20261221-share-subentry-per-device
status: accepted
---

# Share selection stored as one subentry per device

## Context

A share entry kept one flat entity list and one remote ID mapping in its options. Users think in
devices: share the printer, but not its black and cyan pages remaining. A flat picker shows neither
the device nor what of it is shared, and changing one remote ID meant walking the whole selection.

## Decision

A share entry stores its selection as config subentries: one `device` subentry per shared device,
with the ticked entities and their remote IDs, and one `entity` subentry per shared entity without a
device. The integration page lists them as rows under the entry, titled `<device> (<shared>/<enabled>)`,
each with its own reconfigure. Selection is explicit: entities a device gets later are not shared until
ticked. Version 1 entries are migrated, and the config entry `VERSION` goes to 2, so an older release
refuses a migrated entry instead of silently sharing nothing.

## Consequences

- A share entry has no options flow; only receive entries offer _Configure_. This narrows the
  options-flow consequence of [20261106-two-modes-per-entry](20261106-two-modes-per-entry.md).
- Home Assistant does not reload an entry when a subentry changes, so a share entry registers an update
  listener that reloads it. Its reconfigure and reauth must therefore update without their own reload.
- Remote IDs must be unique across all subentries of the entry, checked in each subentry flow.
- Renamed entities are followed through the entity registry; an entity moved to another device stays
  in its old subentry. The `<shared>/<enabled>` title is computed when a subentry is saved, not kept
  current, because writing it at setup would trigger the reload listener.
- Downgrading to 0.2.0 is not possible without re-creating the share entry.
