---
id: 20261106-entity-metadata-from-sender
status: accepted
migrated-from: docs/development/DECISIONS.md
---

# Entity metadata comes from the sender at runtime

## Context

The project rule is `EntityDescription` plus `translation_key`. Here the entities are not known in
advance; they are whatever the sender shares.

## Decision

The name is the remote friendly name. Unit, device class and state class are read from the remote
attributes on every update, the name and icon when the entity is set up. Remote `binary_sensor.*` entities become binary sensors, everything else a sensor.

## Rationale

- A name the source supplies is the documented exception to translated names
- A shared temperature becomes a real temperature sensor with history and long-term statistics

## Consequences

- Device or state classes Home Assistant does not know are ignored
- A sender changing a unit changes the receiver's unit, with the usual statistics warnings
