"""Tests for setting up a share entry: the VERSION 1 migration and following renamed entities."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.hofmaetteli_telemetry import RENAME_RELOAD_DELAY, async_setup_entry
from custom_components.hofmaetteli_telemetry.const import CONF_ENTITIES, CONF_ENTITY_MAPPING
from homeassistant.config_entries import ConfigEntry, ConfigEntryState, ConfigSubentry, ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

# Entity IDs of the local_devices fixture, and the subentry types and keys a share entry persists.
CONF_DEVICE_ID = "device_id"
CONF_ENTITY_ID = "entity_id"
LOOSE = "sensor.aussentemperatur"
PRINTER_STATUS = "sensor.drucker_buro_status"
PRINTER_TOTAL = "sensor.drucker_buro_pages_total"
SELECTED = ["sensor.outdoor_temperature", "sensor.weather_condition", "binary_sensor.front_door"]
SUBENTRY_DEVICE = "device"
SUBENTRY_ENTITY = "entity"
WEATHER_HUMIDITY = "sensor.wetterstation_humidity"
WEATHER_TEMPERATURE = "sensor.wetterstation_temperature"


GONE = "sensor.removed_long_ago"
SETUP_ENTRY = "custom_components.hofmaetteli_telemetry.async_setup_entry"


def put_paths(mocker: AiohttpClientMocker) -> list[str]:
    """
    List the paths the mocker saw pushes to, in order.

    Returns:
        One path per PUT request.

    """
    return [str(call[1].path) for call in mocker.mock_calls if call[0].lower() == "put"]


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Add the entry to Home Assistant, set it up and let it push its initial states."""
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def settle_renames(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Let the reload that follows a burst of renames happen."""
    freezer.tick(RENAME_RELOAD_DELAY + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


@pytest.fixture
def weather_entry(
    local_devices: dict[str, str],
    device_subentry: Callable[..., ConfigSubentryData],
    make_share_entry: Callable[..., MockConfigEntry],
) -> MockConfigEntry:
    """
    Return a share entry for the weather station, its humidity published under another ID.

    Returns:
        The config entry, not yet added to Home Assistant.

    """
    return make_share_entry(
        [
            device_subentry(
                local_devices["weather"],
                "Wetterstation (2/2)",
                [WEATHER_TEMPERATURE, WEATHER_HUMIDITY],
                {WEATHER_HUMIDITY: "sensor.outdoor_humidity"},
            ),
        ],
    )


async def test_migration_groups_share_selection_into_subentries(
    hass: HomeAssistant,
    local_devices: dict[str, str],
    mock_put_devices: AiohttpClientMocker,
    make_share_entry: Callable[..., MockConfigEntry],
    stored_subentries: Callable[[ConfigEntry], dict[str | None, Any]],
) -> None:
    """A 0.2.0 share entry becomes one subentry per device, keeps every remote ID, and loses nothing."""
    entry = make_share_entry(
        [],
        version=1,
        options={
            CONF_ENTITIES: [PRINTER_STATUS, PRINTER_TOTAL, WEATHER_TEMPERATURE, LOOSE, GONE],
            CONF_ENTITY_MAPPING: {PRINTER_STATUS: "sensor.printer_status", GONE: "sensor.old_name"},
        },
    )
    await setup_entry(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    assert entry.version == 2
    assert entry.options == {}
    stored = stored_subentries(entry)
    gone = next(subentry for subentry in entry.subentries.values() if subentry.data.get(CONF_ENTITY_ID) == GONE)
    assert (gone.subentry_type, dict(gone.data)) == (
        SUBENTRY_ENTITY,
        {CONF_ENTITY_ID: GONE, CONF_ENTITY_MAPPING: {GONE: "sensor.old_name"}},
    )
    del stored[gone.unique_id]
    assert stored == {
        local_devices["printer"]: (
            SUBENTRY_DEVICE,
            "Drucker Büro (2/4)",
            {
                CONF_DEVICE_ID: local_devices["printer"],
                CONF_ENTITIES: sorted([PRINTER_STATUS, PRINTER_TOTAL]),
                CONF_ENTITY_MAPPING: {PRINTER_STATUS: "sensor.printer_status"},
            },
        ),
        local_devices["weather"]: (
            SUBENTRY_DEVICE,
            "Wetterstation (1/2)",
            {CONF_DEVICE_ID: local_devices["weather"], CONF_ENTITIES: [WEATHER_TEMPERATURE], CONF_ENTITY_MAPPING: {}},
        ),
        local_devices["loose"]: (
            SUBENTRY_ENTITY,
            "Aussentemperatur Template",
            {CONF_ENTITY_ID: LOOSE, CONF_ENTITY_MAPPING: {}},
        ),
    }
    assert sorted(set(put_paths(mock_put_devices))) == sorted(
        f"/entities/{entity_id}" for entity_id in (LOOSE, "sensor.printer_status", PRINTER_TOTAL, WEATHER_TEMPERATURE)
    )


async def test_migration_only_bumps_a_receive_entry(init_integration: MockConfigEntry) -> None:
    """A receive entry keeps its options and gets no subentries."""
    assert init_integration.state is ConfigEntryState.LOADED
    assert init_integration.version == 2
    assert init_integration.options == {CONF_ENTITIES: SELECTED}
    assert init_integration.subentries == {}


async def test_renamed_entity_keeps_its_remote_id(
    hass: HomeAssistant,
    local_devices: dict[str, str],
    mock_put_devices: AiohttpClientMocker,
    device_subentry: Callable[..., ConfigSubentryData],
    make_share_entry: Callable[..., MockConfigEntry],
    subentry_for: Callable[[ConfigEntry, str], ConfigSubentry],
    freezer: FrozenDateTimeFactory,
) -> None:
    """After a rename the entity is followed under its new ID and still published under the old one."""
    entry = make_share_entry(
        [
            device_subentry(
                local_devices["weather"],
                "Wetterstation (2/2)",
                [WEATHER_TEMPERATURE, WEATHER_HUMIDITY],
                {WEATHER_HUMIDITY: "sensor.outdoor_humidity"},
            ),
        ],
    )
    await setup_entry(hass, entry)

    er.async_get(hass).async_update_entity(WEATHER_TEMPERATURE, new_entity_id="sensor.wetterstation_outdoor")
    await settle_renames(hass, freezer)

    subentry = subentry_for(entry, local_devices["weather"])
    assert sorted(subentry.data[CONF_ENTITIES]) == [WEATHER_HUMIDITY, "sensor.wetterstation_outdoor"]
    assert subentry.data[CONF_ENTITY_MAPPING] == {
        WEATHER_HUMIDITY: "sensor.outdoor_humidity",
        "sensor.wetterstation_outdoor": WEATHER_TEMPERATURE,
    }
    assert subentry.title == "Wetterstation (2/2)"

    mock_put_devices.mock_calls.clear()
    hass.states.async_set("sensor.wetterstation_outdoor", "9.5")
    await hass.async_block_till_done()

    assert put_paths(mock_put_devices) == [f"/entities/{WEATHER_TEMPERATURE}"]


async def test_renamed_mapped_entity_keeps_its_mapping(
    hass: HomeAssistant,
    local_devices: dict[str, str],
    mock_put_devices: AiohttpClientMocker,
    device_subentry: Callable[..., ConfigSubentryData],
    make_share_entry: Callable[..., MockConfigEntry],
    subentry_for: Callable[[ConfigEntry, str], ConfigSubentry],
    freezer: FrozenDateTimeFactory,
) -> None:
    """A renamed entity that already had a remote ID carries that remote ID over."""
    entry = make_share_entry(
        [
            device_subentry(
                local_devices["weather"],
                "Wetterstation (2/2)",
                [WEATHER_TEMPERATURE, WEATHER_HUMIDITY],
                {WEATHER_HUMIDITY: "sensor.outdoor_humidity"},
            ),
        ],
    )
    await setup_entry(hass, entry)

    er.async_get(hass).async_update_entity(WEATHER_HUMIDITY, new_entity_id="sensor.wetterstation_feuchte")
    await settle_renames(hass, freezer)

    subentry = subentry_for(entry, local_devices["weather"])
    assert sorted(subentry.data[CONF_ENTITIES]) == ["sensor.wetterstation_feuchte", WEATHER_TEMPERATURE]
    assert subentry.data[CONF_ENTITY_MAPPING] == {"sensor.wetterstation_feuchte": "sensor.outdoor_humidity"}

    mock_put_devices.mock_calls.clear()
    hass.states.async_set("sensor.wetterstation_feuchte", "72")
    await hass.async_block_till_done()

    assert put_paths(mock_put_devices) == ["/entities/sensor.outdoor_humidity"]


async def test_renamed_entity_without_device_keeps_its_subentry(
    hass: HomeAssistant,
    local_devices: dict[str, str],
    mock_put_devices: AiohttpClientMocker,
    entity_subentry: Callable[..., ConfigSubentryData],
    make_share_entry: Callable[..., MockConfigEntry],
    stored_subentries: Callable[[ConfigEntry], dict[str | None, Any]],
    freezer: FrozenDateTimeFactory,
) -> None:
    """An entity subentry follows the rename and keeps its unique ID, the registry entry ID."""
    entry = make_share_entry(
        [entity_subentry(LOOSE, local_devices["loose"], "Aussentemperatur Template")],
    )
    await setup_entry(hass, entry)

    er.async_get(hass).async_update_entity(LOOSE, new_entity_id="sensor.aussen")
    await settle_renames(hass, freezer)

    assert stored_subentries(entry) == {
        local_devices["loose"]: (
            SUBENTRY_ENTITY,
            "Aussentemperatur Template",
            {CONF_ENTITY_ID: "sensor.aussen", CONF_ENTITY_MAPPING: {"sensor.aussen": LOOSE}},
        ),
    }

    mock_put_devices.mock_calls.clear()
    hass.states.async_set("sensor.aussen", "9.5")
    await hass.async_block_till_done()

    assert put_paths(mock_put_devices) == [f"/entities/{LOOSE}"]


@pytest.mark.usefixtures("mock_put_devices")
async def test_burst_of_renames_reloads_once(
    hass: HomeAssistant,
    local_devices: dict[str, str],
    weather_entry: MockConfigEntry,
    subentry_for: Callable[[ConfigEntry, str], ConfigSubentry],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Renaming several shared entities in a row, as renaming a device's entity IDs does, reloads the entry once."""
    await setup_entry(hass, weather_entry)

    with patch(SETUP_ENTRY, wraps=async_setup_entry) as setup:
        er.async_get(hass).async_update_entity(WEATHER_TEMPERATURE, new_entity_id="sensor.station_temperature")
        er.async_get(hass).async_update_entity(WEATHER_HUMIDITY, new_entity_id="sensor.station_humidity")
        await hass.async_block_till_done()
        assert setup.call_count == 0

        await settle_renames(hass, freezer)

    assert setup.call_count == 1
    assert sorted(subentry_for(weather_entry, local_devices["weather"]).data[CONF_ENTITIES]) == [
        "sensor.station_humidity",
        "sensor.station_temperature",
    ]


@pytest.mark.usefixtures("mock_put_devices")
async def test_rename_back_drops_the_mapping(
    hass: HomeAssistant,
    local_devices: dict[str, str],
    weather_entry: MockConfigEntry,
    subentry_for: Callable[[ConfigEntry, str], ConfigSubentry],
    freezer: FrozenDateTimeFactory,
) -> None:
    """An entity renamed back to its old ID is published under its own ID again, without a mapping."""
    await setup_entry(hass, weather_entry)
    hass.states.async_remove(WEATHER_TEMPERATURE)

    er.async_get(hass).async_update_entity(WEATHER_TEMPERATURE, new_entity_id="sensor.wetterstation_outdoor")
    await settle_renames(hass, freezer)
    er.async_get(hass).async_update_entity("sensor.wetterstation_outdoor", new_entity_id=WEATHER_TEMPERATURE)
    await settle_renames(hass, freezer)

    subentry = subentry_for(weather_entry, local_devices["weather"])
    assert sorted(subentry.data[CONF_ENTITIES]) == [WEATHER_HUMIDITY, WEATHER_TEMPERATURE]
    assert subentry.data[CONF_ENTITY_MAPPING] == {WEATHER_HUMIDITY: "sensor.outdoor_humidity"}


@pytest.mark.usefixtures("mock_put_devices")
async def test_rename_while_unloaded_is_applied(
    hass: HomeAssistant,
    local_devices: dict[str, str],
    weather_entry: MockConfigEntry,
    subentry_for: Callable[[ConfigEntry, str], ConfigSubentry],
    freezer: FrozenDateTimeFactory,
) -> None:
    """A rename while the share entry is not loaded still reaches its subentry, and does not load the entry."""
    await setup_entry(hass, weather_entry)
    assert await hass.config_entries.async_unload(weather_entry.entry_id)

    er.async_get(hass).async_update_entity(WEATHER_TEMPERATURE, new_entity_id="sensor.wetterstation_outdoor")
    await settle_renames(hass, freezer)

    assert weather_entry.state is ConfigEntryState.NOT_LOADED
    assert subentry_for(weather_entry, local_devices["weather"]).data[CONF_ENTITY_MAPPING] == {
        WEATHER_HUMIDITY: "sensor.outdoor_humidity",
        "sensor.wetterstation_outdoor": WEATHER_TEMPERATURE,
    }
