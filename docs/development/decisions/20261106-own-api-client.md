---
id: 20261106-own-api-client
status: accepted
migrated-from: docs/development/DECISIONS.md
---

# Own API client instead of a library

## Context

The integration talks to the Hofmätteli Telemetry server, a small FastAPI service with three endpoints
and bearer tokens.

## Decision

Write the client in `api/client.py` on `aiohttp`, with no PyPI requirement.

## Rationale

- No library for this server exists, and three endpoints do not justify publishing one
- `aiohttp` and `yarl` ship with Home Assistant, so the integration installs nothing
- The client maps status codes straight to the exceptions the coordinator and publisher need

## Consequences

- A server API change means changing `api/client.py` and its tests here
- The server and this integration have to be kept compatible by hand; there is no shared schema
