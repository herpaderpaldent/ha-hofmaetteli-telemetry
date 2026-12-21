"""Tests for the device and entity subentry flows of a share entry: add, reconfigure, and what they refuse."""

from collections.abc import Callable
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.hofmaetteli_telemetry import async_setup_entry
from custom_components.hofmaetteli_telemetry.const import CONF_ENTITIES, CONF_ENTITY_MAPPING
from homeassistant.config_entries import SOURCE_USER, ConfigEntry, ConfigSubentry, ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

# Entity IDs of the local_devices fixture, and the subentry types and keys a share entry persists.
CONF_DEVICE_ID = "device_id"
CONF_ENTITY_ID = "entity_id"
LOOSE = "sensor.aussentemperatur"
OWN_ENTITY = "sensor.telemetry_other_example_org_outdoor_temperature"
PRINTER_STATUS = "sensor.drucker_buro_status"
PRINTER_TOTAL = "sensor.drucker_buro_pages_total"
SUBENTRY_DEVICE = "device"
SUBENTRY_ENTITY = "entity"
WEATHER_HUMIDITY = "sensor.wetterstation_humidity"
WEATHER_TEMPERATURE = "sensor.wetterstation_temperature"


SETUP_ENTRY = "custom_components.hofmaetteli_telemetry.async_setup_entry"
GARDEN = "sensor.garden_light_level"


def put_paths(mocker: AiohttpClientMocker) -> set[str]:
    """
    Collect the paths the mocker saw pushes to.

    Returns:
        The distinct PUT paths.

    """
    return {str(call[1].path) for call in mocker.mock_calls if call[0].lower() == "put"}


def suggested_values(result: dict[str, Any]) -> dict[str, Any]:
    """
    Read the pre-filled values of a form.

    Returns:
        The suggested value per field, None for an empty field.

    """
    return {str(key): (key.description or {}).get("suggested_value") for key in result["data_schema"].schema}


@pytest.fixture
async def init_devices_share(
    hass: HomeAssistant,
    local_devices: dict[str, str],
    mock_put_devices: AiohttpClientMocker,
    device_subentry: Callable[..., ConfigSubentryData],
    entity_subentry: Callable[..., ConfigSubentryData],
    make_share_entry: Callable[..., MockConfigEntry],
) -> MockConfigEntry:
    """
    Set up a share entry that shares the weather station, one of its entities remapped, and the template sensor.

    Returns:
        The config entry, now loaded.

    """
    entry = make_share_entry(
        [
            device_subentry(
                local_devices["weather"],
                "Wetterstation (2/2)",
                [WEATHER_TEMPERATURE, WEATHER_HUMIDITY],
                {WEATHER_HUMIDITY: "sensor.outdoor_humidity"},
            ),
            entity_subentry(LOOSE, local_devices["loose"], "Aussentemperatur Template"),
        ],
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def start_add(hass: HomeAssistant, entry: MockConfigEntry, subentry_type: str) -> Any:
    """
    Press "+ Add" for a subentry type of the entry.

    Returns:
        The first step of the subentry flow.

    """
    return await hass.config_entries.subentries.async_init(
        (entry.entry_id, subentry_type),
        context={"source": SOURCE_USER},
    )


async def test_add_device_shares_ticked_entities(
    init_devices_share: MockConfigEntry,
    hass: HomeAssistant,
    local_devices: dict[str, str],
    mock_put_devices: AiohttpClientMocker,
    stored_subentries: Callable[[ConfigEntry], dict[str | None, Any]],
) -> None:
    """Picking a device, ticking some entities and mapping one adds a subentry and reloads once to push it."""
    mock_put_devices.mock_calls.clear()
    with patch(SETUP_ENTRY, wraps=async_setup_entry) as setup_entry:
        result = await start_add(hass, init_devices_share, SUBENTRY_DEVICE)
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "user"

        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            {CONF_DEVICE_ID: local_devices["printer"]},
        )
        assert result["step_id"] == "entities"

        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            {CONF_ENTITIES: [PRINTER_STATUS, PRINTER_TOTAL]},
        )
        assert result["step_id"] == "remote_ids"

        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            {PRINTER_STATUS: "sensor.printer_status"},
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert stored_subentries(init_devices_share)[local_devices["printer"]] == (
        SUBENTRY_DEVICE,
        "Drucker Büro (2/4)",
        {
            CONF_DEVICE_ID: local_devices["printer"],
            CONF_ENTITIES: sorted([PRINTER_STATUS, PRINTER_TOTAL]),
            CONF_ENTITY_MAPPING: {PRINTER_STATUS: "sensor.printer_status"},
        },
    )
    assert setup_entry.call_count == 1
    assert {"/entities/sensor.printer_status", f"/entities/{PRINTER_TOTAL}"} <= put_paths(mock_put_devices)


async def test_add_device_refuses_a_device_already_shared(
    init_devices_share: MockConfigEntry,
    hass: HomeAssistant,
    local_devices: dict[str, str],
) -> None:
    """A device that already has a subentry is refused on the first step, before any entity is ticked."""
    result = await start_add(hass, init_devices_share, SUBENTRY_DEVICE)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_DEVICE_ID: local_devices["weather"]},
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert "device_already_shared" in result["errors"].values()


async def test_add_device_refuses_this_integrations_own_device(
    init_devices_share: MockConfigEntry,
    hass: HomeAssistant,
    own_device: str,
) -> None:
    """A device of this integration holds mirrored entities; sharing them back would echo forever."""
    result = await start_add(hass, init_devices_share, SUBENTRY_DEVICE)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {CONF_DEVICE_ID: own_device})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert "own_device" in result["errors"].values()


async def test_reconfigure_device_changes_ticks_and_remote_ids(
    init_devices_share: MockConfigEntry,
    hass: HomeAssistant,
    local_devices: dict[str, str],
    stored_subentries: Callable[[ConfigEntry], dict[str | None, Any]],
    subentry_for: Callable[[ConfigEntry, str], ConfigSubentry],
) -> None:
    """Unticking an entity drops it and its remote ID; the title counts again; the entry reloads once."""
    weather = subentry_for(init_devices_share, local_devices["weather"])
    with patch(SETUP_ENTRY, wraps=async_setup_entry) as setup_entry:
        result = await init_devices_share.start_subentry_reconfigure_flow(hass, weather.subentry_id)
        assert result["step_id"] == "entities"

        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            {CONF_ENTITIES: [WEATHER_TEMPERATURE]},
        )
        assert result["step_id"] == "remote_ids"

        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            {WEATHER_TEMPERATURE: "sensor.outdoor_temperature"},
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert stored_subentries(init_devices_share)[local_devices["weather"]] == (
        SUBENTRY_DEVICE,
        "Wetterstation (1/2)",
        {
            CONF_DEVICE_ID: local_devices["weather"],
            CONF_ENTITIES: [WEATHER_TEMPERATURE],
            CONF_ENTITY_MAPPING: {WEATHER_TEMPERATURE: "sensor.outdoor_temperature"},
        },
    )
    assert setup_entry.call_count == 1


async def test_reconfigure_device_prefills_remote_ids(
    init_devices_share: MockConfigEntry,
    hass: HomeAssistant,
    local_devices: dict[str, str],
    subentry_for: Callable[[ConfigEntry, str], ConfigSubentry],
) -> None:
    """The remote ID step shows the stored mapping, so keeping a remote ID needs no retyping."""
    weather = subentry_for(init_devices_share, local_devices["weather"])
    result = await init_devices_share.start_subentry_reconfigure_flow(hass, weather.subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_ENTITIES: [WEATHER_TEMPERATURE, WEATHER_HUMIDITY]},
    )

    assert suggested_values(result) == {WEATHER_TEMPERATURE: None, WEATHER_HUMIDITY: "sensor.outdoor_humidity"}


async def test_reconfigure_device_refuses_remote_id_of_another_subentry(
    init_devices_share: MockConfigEntry,
    hass: HomeAssistant,
    local_devices: dict[str, str],
    subentry_for: Callable[[ConfigEntry, str], ConfigSubentry],
) -> None:
    """A remote ID already used by another subentry's entity is refused, and nothing is stored."""
    weather = subentry_for(init_devices_share, local_devices["weather"])
    before = dict(weather.data)
    result = await init_devices_share.start_subentry_reconfigure_flow(hass, weather.subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_ENTITIES: [WEATHER_TEMPERATURE, WEATHER_HUMIDITY]},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {WEATHER_TEMPERATURE: LOOSE, WEATHER_HUMIDITY: "sensor.outdoor_humidity"},
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {WEATHER_TEMPERATURE: "duplicate_remote_entity_id"}
    assert dict(subentry_for(init_devices_share, local_devices["weather"]).data) == before


async def test_add_entity_without_device(
    init_devices_share: MockConfigEntry,
    hass: HomeAssistant,
    mock_put_devices: AiohttpClientMocker,
    stored_subentries: Callable[[ConfigEntry], dict[str | None, Any]],
) -> None:
    """An entity without a device gets its own subentry, keyed by its registry entry and titled by its name."""
    registry_entry = er.async_get(hass).async_get_or_create(
        "sensor",
        "template",
        "garden_light_level",
        suggested_object_id="garden_light_level",
        original_name="Garden light",
    )
    hass.states.async_set(GARDEN, "300", {"friendly_name": "Garden light"})

    result = await start_add(hass, init_devices_share, SUBENTRY_ENTITY)
    assert result["step_id"] == "user"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {CONF_ENTITY_ID: GARDEN})
    assert result["step_id"] == "remote_ids"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {GARDEN: "sensor.outdoor_temperature"},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert stored_subentries(init_devices_share)[registry_entry.id] == (
        SUBENTRY_ENTITY,
        "Garden light",
        {CONF_ENTITY_ID: GARDEN, CONF_ENTITY_MAPPING: {GARDEN: "sensor.outdoor_temperature"}},
    )
    assert "/entities/sensor.outdoor_temperature" in put_paths(mock_put_devices)


async def test_add_entity_refuses_an_entity_with_a_device(
    init_devices_share: MockConfigEntry,
    hass: HomeAssistant,
) -> None:
    """An entity of a device belongs in that device's subentry, so the entity type points there."""
    result = await start_add(hass, init_devices_share, SUBENTRY_ENTITY)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {CONF_ENTITY_ID: PRINTER_STATUS})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert "entity_has_device" in result["errors"].values()


async def test_reconfigure_entity_changes_remote_id(
    init_devices_share: MockConfigEntry,
    hass: HomeAssistant,
    local_devices: dict[str, str],
    stored_subentries: Callable[[ConfigEntry], dict[str | None, Any]],
    subentry_for: Callable[[ConfigEntry, str], ConfigSubentry],
) -> None:
    """An entity subentry's reconfigure is the remote ID step alone."""
    loose = subentry_for(init_devices_share, local_devices["loose"])
    result = await init_devices_share.start_subentry_reconfigure_flow(hass, loose.subentry_id)
    assert result["step_id"] == "remote_ids"

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {LOOSE: "sensor.outdoor_temperature"},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert stored_subentries(init_devices_share)[local_devices["loose"]] == (
        SUBENTRY_ENTITY,
        "Aussentemperatur Template",
        {CONF_ENTITY_ID: LOOSE, CONF_ENTITY_MAPPING: {LOOSE: "sensor.outdoor_temperature"}},
    )


async def test_reconfigure_entity_refuses_remote_id_of_another_subentry(
    init_devices_share: MockConfigEntry,
    hass: HomeAssistant,
    local_devices: dict[str, str],
    subentry_for: Callable[[ConfigEntry, str], ConfigSubentry],
) -> None:
    """A remote ID another subentry already maps an entity to is refused."""
    loose = subentry_for(init_devices_share, local_devices["loose"])
    result = await init_devices_share.start_subentry_reconfigure_flow(hass, loose.subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {LOOSE: "sensor.outdoor_humidity"},
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {LOOSE: "duplicate_remote_entity_id"}


async def test_add_entity_refuses_this_integrations_own_entity(
    init_devices_share: MockConfigEntry,
    hass: HomeAssistant,
    own_device: str,
) -> None:
    """A mirrored entity shared back to the server would echo forever, so the entity type refuses it too."""
    result = await start_add(hass, init_devices_share, SUBENTRY_ENTITY)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {CONF_ENTITY_ID: OWN_ENTITY})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert "own_device" in result["errors"].values()


async def test_add_entity_reloads_once(
    init_devices_share: MockConfigEntry,
    hass: HomeAssistant,
) -> None:
    """Adding an entity subentry reloads the share entry exactly once."""
    er.async_get(hass).async_get_or_create(
        "sensor", "template", "garden_light_level", suggested_object_id="garden_light_level"
    )
    hass.states.async_set(GARDEN, "300")

    with patch(SETUP_ENTRY, wraps=async_setup_entry) as setup_entry:
        result = await start_add(hass, init_devices_share, SUBENTRY_ENTITY)
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], {CONF_ENTITY_ID: GARDEN})
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            {GARDEN: "sensor.outdoor_temperature"},
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert setup_entry.call_count == 1


async def test_reconfigure_entity_reloads_once(
    init_devices_share: MockConfigEntry,
    hass: HomeAssistant,
    local_devices: dict[str, str],
    subentry_for: Callable[[ConfigEntry, str], ConfigSubentry],
) -> None:
    """Changing an entity subentry's remote ID reloads the share entry exactly once."""
    loose = subentry_for(init_devices_share, local_devices["loose"])
    with patch(SETUP_ENTRY, wraps=async_setup_entry) as setup_entry:
        result = await init_devices_share.start_subentry_reconfigure_flow(hass, loose.subentry_id)
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            {LOOSE: "sensor.outdoor_temperature"},
        )
        await hass.async_block_till_done()

    assert result["reason"] == "reconfigure_successful"
    assert setup_entry.call_count == 1
