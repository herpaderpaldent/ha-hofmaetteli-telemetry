<!-- ha-marketplace:exclude-start -->

# Hofmätteli Telemetry

[![GitHub Release][releases-shield]][releases]
[![License][license-shield]](LICENSE)

<!-- ha-marketplace:exclude-end -->

Share entities between Home Assistant installations through a [Hofmätteli Telemetry server][server], without
writing any YAML.

The server sits between the installations. One side **shares**: it pushes selected entities to the server. The other
side **receives**: it shows them as its own sensors. Neither Home Assistant is exposed to the other, and each side
gets a token that can only do its part. Both sides use this integration.

<img src="docs/images/result-device.png" alt="The receiving side: shared sensors under one device named after the server" width="640">

## What you get

**Sharing**

- Pick whole devices, then tick which of their entities to share. Entities without a device are picked one by one.
- Each shared device is a row under the entry, for example `Drucker Büro (5/8)`: 5 of its 8 entities are shared.
- Optionally publish an entity under another ID, so receivers keep working when you replace the device behind it.
- Changes are pushed as they happen, one request at a time, so a busy sensor cannot flood the server.
- Every 4 hours all selected entities are pushed again, so a sensor that never changes does not look stale.
- `unknown` and `unavailable` are not sent, so a restart does not overwrite the last good value.

**Receiving**

- Pick from the entities the server has, by name.
- Unit, device class, state class and name come from the sender, so a shared temperature is a real temperature
  sensor with history and statistics. Shared `binary_sensor.*` entities become binary sensors.
- One request per minute for all selected entities together.
- Every entity has a `stale` attribute and the time the server last got a value (`remote_last_updated`).

**Both**

- Change the selection any time: received entities under _Configure_, where deselected ones are removed; shared
  devices and entities with the rows under the sharing entry.
- When the token is rejected, Home Assistant asks you for a new one.

## Requirements

- Home Assistant 2026.12 or newer.
- A [Hofmätteli Telemetry server][server] and a token for it.

<!-- ha-marketplace:exclude-start -->

## Installation

### Marketplace (recommended)

In Home Assistant, open **Settings** > **Marketplace**, find this repository and select **Download**. Or open it
there directly:

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=herpaderpaldent&repository=ha-hofmaetteli-telemetry&category=integration)

An installation made through HACS earlier carries over to the Marketplace on its own.

### Manual

Copy `custom_components/hofmaetteli_telemetry` into the `custom_components` folder of your Home Assistant
configuration and restart.

<!-- ha-marketplace:exclude-end -->

## Setup

**Settings → Devices & services → Add integration → Hofmätteli Telemetry**, then choose what this Home Assistant
does.

<img src="docs/images/setup-search.png" alt="Hofmätteli Telemetry in the Add integration search" width="640">

<img src="docs/images/setup-choose-mode.png" alt="Choosing whether to receive or share entities" width="640">

### Share entities from this Home Assistant

1. Choose **Share entities from this Home Assistant**.
2. Enter the **server URL** (for example `https://telemetry.example.org`) and a token with the `write` or `readwrite`
   role.
3. Pick the **devices** to share, such as a printer or a weather station. Entities that have no device, such as a
   template sensor, go in the second field. An entity you pick there that does belong to a device is shared as part
   of that device.
4. Tick the entities of the chosen devices to share. Diagnostic and configuration entities, such as a Wi-Fi signal or
   a battery level, start unticked. This page is skipped when you chose no device.
5. Optionally enter a remote ID for some of them (see [Remote entity IDs](#remote-entity-ids)). Leave the fields
   empty to publish every entity under its own ID. On submit the entities are sent once. If the token may not write,
   you are told here.

<img src="docs/images/share-connect.png" alt="Share: server URL and write token" width="640">

<img src="docs/images/share-devices.png" alt="Share: picking a printer and a weather station, plus a template sensor without a device" width="640">

<img src="docs/images/share-entities.png" alt="Share: ticking the entities of the chosen devices, with the toner levels left out" width="640">

<img src="docs/images/share-remote-ids.png" alt="Share: publishing the weather station's temperature as sensor.outdoor_temperature" width="640">

The sharing entry then lists one row per shared device, titled with how many of its enabled entities are shared,
and one row per shared entity without a device:

<img src="docs/images/share-subentries.png" alt="The sharing entry with rows Office printer (4/8), Water tank level and Weather station (4/5)" width="640">

A device's entities are shared only as you ticked them: an entity the device gets later is not shared until you
tick it. Entities of Hofmätteli Telemetry itself cannot be shared, because the server would get back what it sent.

On the server, create the token with `python manage_tokens.py add --role write --label "My Home Assistant"`.

### Receive entities someone shares

1. Choose **Receive entities someone shares**.
2. Enter the **server URL** and the **read token** the sender gave you.
3. Tick the entities you want.
4. Optionally rename the device and assign it to an area.

<img src="docs/images/receive-connect.png" alt="Receive: server URL and read token" width="640">

<img src="docs/images/receive-entities.png" alt="Receive: ticking the shared entities to show" width="640">

<img src="docs/images/receive-device.png" alt="Receive: naming the device and choosing an area" width="640">

The entities appear under one device named after the server, for example
`sensor.telemetry_example_org_outdoor_temperature`. Each one carries where it came from and how fresh it is:

<img src="docs/images/result-entity-details.png" alt="Details of a received sensor: remote entity ID, remote last updated, and stale" width="640">

### Remote entity IDs

Receivers see a shared entity under the ID it is published under. By default that is the entity's own ID. If you
replace the hardware or integration behind a sensor, its entity ID usually changes, and every receiver would lose it.
To avoid that, publish the new entity under the old ID:

1. Open the sharing entry. Delete the row of the old device or entity, or untick the old entity with the cog (⚙) on
   its device's row.
2. Add the new one with **Share device** or **Share entity**, or tick it with the cog on its device's row.
3. On the remote ID page, enter the old entity's ID in the field of the new entity, for example
   `sensor.ws2900_outdoor_temperature` for `sensor.attika_gw1200a_aussen_temperatur`.

To change a remote ID later, select the cog on the row of the device or entity. The remote ID must be a valid entity
ID with the same domain (`sensor.` stays `sensor.`), and no two entities shared by the entry can be published under
the same ID. Clear a field to publish that entity under its own ID again. The change takes effect as soon as you
submit, without a restart. Receivers need no changes.

If you only change an entity's ID in Home Assistant, the sharing entry follows it, also while the entry is disabled,
and keeps publishing it under the ID it had before. This needs at least one Hofmätteli Telemetry entry to be enabled
at the time; a change made while every entry is disabled is not followed, and the entity is no longer shared until
you add it again.

### Later changes

To change which entities are received: open the receiving entry and select **Configure**. To share another device or
entity: open the sharing entry and select **Share device** or **Share entity**. To change which entities of a device are
shared, or their remote IDs: select the cog (⚙) on its row. To stop sharing a device or entity: delete its row. To
change the URL or token: open the menu (⋮) and select **Reconfigure**.

<img src="docs/images/share-reconfigure.png" alt="The cog on the Office printer row: the entity list with Cyan toner being unticked" width="640">

One Home Assistant can share to and receive from the same server; those are two entries.

<img src="docs/images/result-entries.png" alt="One Home Assistant with a receiving entry and a sharing entry with its device rows, for the same server" width="640">

## How states are mapped

| Shared entity                                           | Shown as                                                        |
| ------------------------------------------------------- | --------------------------------------------------------------- |
| `binary_sensor.*` with state `on` / `off`               | binary sensor                                                   |
| sensor with a unit, numeric device class or state class | numeric sensor; a non-number such as `unknown` shows as unknown |
| sensor with device class `timestamp` or `date`          | timestamp / date sensor                                         |
| anything else                                           | text sensor                                                     |

Other attributes of the shared entity are kept as attributes. Entities the server stops reporting become
unavailable.

### About `stale`

`stale` is `true` when the server has not received a value for that entity for a while (5 hours by default on the
server). The integration's 4-hour heartbeat keeps unchanged sensors fresh, so `stale` means the sender is really gone.
The entity keeps its last value; use the attribute in a template or automation if you need to react to it.

This depends on the server recording when it received a value. The sharing side of this integration therefore does
not send `last_changed`. If you still push with the older YAML automation, which sends `last_changed`, unchanged
sensors will show as stale.

## Troubleshooting

- **"The server does not know this token"**: the token is wrong or was removed on the server.
- **"The token is valid but does not have the role this needs"**: receiving needs `read` or `readwrite`, sharing
  needs `write` or `readwrite`.
- **"The server does not share any entities yet"**: the sender has not pushed anything yet.
- **Debug logging**: add this to `configuration.yaml` and restart.

  ```yaml
  logger:
    logs:
      custom_components.hofmaetteli_telemetry: debug
  ```

- **Diagnostics**: the integration's menu (⋮) → **Download diagnostics**. The URL and token are redacted.

<!-- ha-marketplace:exclude-start -->

## Development

This repository was created from [ha-integration-blueprint][blueprint]. See [CONTRIBUTING.md](CONTRIBUTING.md) and
`AGENTS.md` for the tooling (`script/test`, `script/lint`, `script/type-check`, `script/hassfest`, `script/develop`).

The screenshots in `docs/images/` are taken by `script/screenshots`. Run it in the dev container, with a checkout of
the telemetry server in `.local/telemetry-server`.

<!-- ha-marketplace:exclude-end -->

---

[server]: https://github.com/herpaderpaldent/hofmaetteli_telemetry
[blueprint]: https://github.com/jpawlowski/ha-integration-blueprint
[license-shield]: https://img.shields.io/github/license/herpaderpaldent/ha-hofmaetteli-telemetry.svg?style=for-the-badge
[releases-shield]: https://img.shields.io/github/release/herpaderpaldent/ha-hofmaetteli-telemetry.svg?style=for-the-badge
[releases]: https://github.com/herpaderpaldent/ha-hofmaetteli-telemetry/releases
