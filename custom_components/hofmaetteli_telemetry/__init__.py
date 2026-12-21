"""
Share entities between Home Assistant installations through a Hofmätteli Telemetry server.

A config entry either receives (polls the server and mirrors entities) or shares (pushes
local entity states to the server); CONF_MODE in the entry data says which.

For more details about this integration, please refer to:
https://github.com/herpaderpaldent/ha-hofmaetteli-telemetry
"""

from datetime import datetime, timedelta
from functools import partial
from types import MappingProxyType
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntryState, ConfigSubentry
from homeassistant.const import CONF_API_TOKEN, CONF_URL, CONF_VERIFY_SSL, Platform
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_loaded_integration
from homeassistant.util.hass_dict import HassKey

from .api import HofmaetteliTelemetryApiClient
from .const import CONF_ENTITIES, CONF_ENTITY_MAPPING, CONF_MODE, DOMAIN, LOGGER, MODE_RECEIVE, MODE_SHARE
from .coordinator import HofmaetteliTelemetryDataUpdateCoordinator, HofmaetteliTelemetryPublisher
from .data import HofmaetteliTelemetryData
from .utils.share_selection import build_subentries, renamed_subentry_data, subentry_entities

if TYPE_CHECKING:
    from .data import HofmaetteliTelemetryConfigEntry

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.SENSOR,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

RENAME_RELOAD_DELAY = timedelta(seconds=2)

RENAME_RELOADS: HassKey[dict[str, CALLBACK_TYPE]] = HassKey(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """
    Follow renamed entities for every share entry, loaded or not, for as long as Home Assistant runs.

    Returns:
        True; there is nothing to set up from YAML.

    """
    rename_reloads: dict[str, CALLBACK_TYPE] = {}
    hass.data[RENAME_RELOADS] = rename_reloads
    hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, partial(_async_follow_renamed_entity, hass))
    return True


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HofmaetteliTelemetryConfigEntry,
) -> bool:
    """
    Set up a config entry.

    Returns:
        True once a share entry's publisher runs, or a receive entry's coordinator has data and every
        platform is forwarded.

    """
    client = HofmaetteliTelemetryApiClient(
        url=entry.data[CONF_URL],
        token=entry.data[CONF_API_TOKEN],
        session=async_get_clientsession(hass, verify_ssl=entry.data.get(CONF_VERIFY_SSL, True)),
    )
    integration = async_get_loaded_integration(hass, entry.domain)

    if entry.data.get(CONF_MODE, MODE_RECEIVE) == MODE_SHARE:
        entity_ids: dict[str, None] = {}
        entity_mapping: dict[str, str] = {}
        for subentry in entry.subentries.values():
            entity_ids.update(dict.fromkeys(subentry_entities(subentry)))
            entity_mapping.update(subentry.data[CONF_ENTITY_MAPPING])
        publisher = HofmaetteliTelemetryPublisher(hass, entry, client, list(entity_ids), entity_mapping)
        entry.runtime_data = HofmaetteliTelemetryData(client=client, integration=integration, publisher=publisher)
        entry.async_on_unload(entry.add_update_listener(_async_reload_share_entry))
        publisher.async_start()
        return True

    coordinator = HofmaetteliTelemetryDataUpdateCoordinator(hass, entry)
    entry.runtime_data = HofmaetteliTelemetryData(client=client, integration=integration, coordinator=coordinator)

    await coordinator.async_config_entry_first_refresh()

    _async_remove_deselected_entities(hass, entry)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def _async_reload_share_entry(hass: HomeAssistant, entry: HofmaetteliTelemetryConfigEntry) -> None:
    """Reload a share entry after a change, unless renames already scheduled one; subentry changes do not reload."""
    if entry.entry_id not in hass.data[RENAME_RELOADS]:
        hass.config_entries.async_schedule_reload(entry.entry_id)


@callback
def _async_follow_renamed_entity(hass: HomeAssistant, event: Event[er.EventEntityRegistryUpdatedData]) -> None:
    """Rewrite the share subentries of a renamed entity, keeping the remote ID it was published under."""
    if event.data["action"] != "update" or "old_entity_id" not in event.data:
        return
    old_entity_id = event.data["old_entity_id"]
    new_entity_id = event.data["entity_id"]
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.data.get(CONF_MODE, MODE_RECEIVE) != MODE_SHARE:
            continue
        for subentry in list(entry.subentries.values()):
            if (data := renamed_subentry_data(subentry, old_entity_id, new_entity_id)) is not None:
                _async_defer_reload(hass, entry)
                hass.config_entries.async_update_subentry(entry, subentry, data=data)


@callback
def _async_defer_reload(hass: HomeAssistant, entry: HofmaetteliTelemetryConfigEntry) -> None:
    """Reload a share entry once a burst of renames, such as renaming a device's entity IDs, has settled."""
    pending = hass.data[RENAME_RELOADS]
    if (cancel := pending.pop(entry.entry_id, None)) is not None:
        cancel()

    @callback
    def _async_reload(_now: datetime) -> None:
        pending.pop(entry.entry_id, None)
        if entry.state is ConfigEntryState.LOADED:
            hass.config_entries.async_schedule_reload(entry.entry_id)

    pending[entry.entry_id] = async_call_later(hass, RENAME_RELOAD_DELAY, _async_reload)


def _async_remove_deselected_entities(hass: HomeAssistant, entry: HofmaetteliTelemetryConfigEntry) -> None:
    """
    Remove registry entries for remote entities the user deselected in the options.

    Without this, a deselected entity lingers as a restored, unavailable entity.
    """
    entity_registry = er.async_get(hass)
    selected = {f"{entry.entry_id}_{remote_entity_id}" for remote_entity_id in entry.options.get(CONF_ENTITIES, [])}
    for registry_entry in er.async_entries_for_config_entry(entity_registry, entry.entry_id):
        if registry_entry.unique_id not in selected:
            entity_registry.async_remove(registry_entry.entity_id)


async def async_migrate_entry(hass: HomeAssistant, entry: HofmaetteliTelemetryConfigEntry) -> None:
    """
    Migrate an entry from version 1.

    A version 1 share entry kept one flat entity list and mapping in its options; version 2 keeps
    one subentry per shared device and one per shared entity without a device.
    """
    if entry.version != 1:
        return
    if entry.data.get(CONF_MODE, MODE_RECEIVE) == MODE_SHARE:
        for subentry in build_subentries(
            hass,
            entry.options.get(CONF_ENTITIES, []),
            entry.options.get(CONF_ENTITY_MAPPING, {}),
        ):
            hass.config_entries.async_add_subentry(
                entry,
                ConfigSubentry(
                    data=MappingProxyType(subentry["data"]),
                    subentry_type=subentry["subentry_type"],
                    title=subentry["title"],
                    unique_id=subentry["unique_id"],
                ),
            )
        hass.config_entries.async_update_entry(entry, options={}, version=2)
    else:
        hass.config_entries.async_update_entry(entry, version=2)
    LOGGER.debug("Migrated %s to version 2", entry.title)


async def async_unload_entry(
    hass: HomeAssistant,
    entry: HofmaetteliTelemetryConfigEntry,
) -> bool:
    """
    Unload a config entry; the publisher's listeners and task go with the entry automatically.

    Returns:
        True if every platform unloaded cleanly.

    """
    if entry.data.get(CONF_MODE, MODE_RECEIVE) == MODE_SHARE:
        return True
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
