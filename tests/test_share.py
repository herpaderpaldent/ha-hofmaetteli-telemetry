"""Tests for share mode: the config flow path and the publisher that pushes local states."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.hofmaetteli_telemetry import async_setup_entry
from custom_components.hofmaetteli_telemetry.config_flow_handler.config_flow import (
    HofmaetteliTelemetryConfigFlowHandler,
)
from custom_components.hofmaetteli_telemetry.const import (
    CONF_ENTITIES,
    CONF_ENTITY_MAPPING,
    CONF_MODE,
    DOMAIN,
    MODE_SHARE,
)
from custom_components.hofmaetteli_telemetry.coordinator.publisher import HEARTBEAT_INTERVAL
from homeassistant.config_entries import SOURCE_USER, ConfigEntry, ConfigSubentryData
from homeassistant.const import CONF_API_TOKEN, CONF_URL, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult, FlowResultType
from homeassistant.util import dt as dt_util

# Entity IDs of the local_devices fixture, and the subentry types and keys a share entry persists.
CONF_DEVICE_ID = "device_id"
CONF_ENTITY_ID = "entity_id"
LOOSE = "sensor.aussentemperatur"
OWN_ENTITY = "sensor.telemetry_other_example_org_outdoor_temperature"
PRINTER_STATUS = "sensor.drucker_buro_status"
PRINTER_TOTAL = "sensor.drucker_buro_pages_total"
SERVER_URL = "https://telemetry.example.org"
SUBENTRY_DEVICE = "device"
SUBENTRY_ENTITY = "entity"
WEATHER_HUMIDITY = "sensor.wetterstation_humidity"
WEATHER_TEMPERATURE = "sensor.wetterstation_temperature"


SETUP_ENTRY = "custom_components.hofmaetteli_telemetry.async_setup_entry"


def puts(mocker: AiohttpClientMocker) -> dict[str, Any]:
    """
    Collect the pushes the mocker saw.

    Returns:
        The last pushed JSON body per URL path.

    """
    return {str(call[1].path): call[2] for call in mocker.mock_calls if call[0].lower() == "put"}


def put_paths(mocker: AiohttpClientMocker) -> list[str]:
    """
    List the paths the mocker saw pushes to, sorted.

    Returns:
        One path per PUT request.

    """
    return sorted(str(call[1].path) for call in mocker.mock_calls if call[0].lower() == "put")


def put_count(mocker: AiohttpClientMocker) -> int:
    """
    Count the pushes the mocker saw.

    Returns:
        The number of PUT requests.

    """
    return sum(1 for call in mocker.mock_calls if call[0].lower() == "put")


async def start_share_flow(hass: HomeAssistant) -> FlowResult:
    """
    Start the config flow and pick share in the menu.

    Returns:
        The share connection form.

    """
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    return await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": MODE_SHARE})


# Config flow -----------------------------------------------------------------------------------


async def test_share_flow_creates_one_subentry_per_device(
    hass: HomeAssistant,
    local_devices: dict[str, str],
    mock_put_devices: AiohttpClientMocker,
    user_input: dict[str, Any],
    stored_subentries: Callable[[ConfigEntry], dict[str | None, Any]],
) -> None:
    """Picked devices, their ticked entities and a device-less entity become subentries, pushed once at the end."""
    result = await start_share_flow(hass)
    assert result["step_id"] == "share"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
    assert result["step_id"] == "share_devices"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"device_ids": [local_devices["printer"], local_devices["weather"]], CONF_ENTITIES: [LOOSE]},
    )
    assert result["step_id"] == "share_entities"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_ENTITIES: [PRINTER_STATUS, PRINTER_TOTAL, WEATHER_TEMPERATURE, WEATHER_HUMIDITY]},
    )
    assert result["step_id"] == "share_remote_ids"
    assert put_count(mock_put_devices) == 0

    with patch(SETUP_ENTRY, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {PRINTER_STATUS: "sensor.printer_status"},
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Sharing to telemetry.example.org"
    entry = result["result"]
    assert entry.version == 2
    assert entry.data[CONF_MODE] == MODE_SHARE
    assert entry.options == {}
    assert stored_subentries(entry) == {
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
            "Wetterstation (2/2)",
            {
                CONF_DEVICE_ID: local_devices["weather"],
                CONF_ENTITIES: sorted([WEATHER_TEMPERATURE, WEATHER_HUMIDITY]),
                CONF_ENTITY_MAPPING: {},
            },
        ),
        local_devices["loose"]: (
            SUBENTRY_ENTITY,
            "Aussentemperatur Template",
            {CONF_ENTITY_ID: LOOSE, CONF_ENTITY_MAPPING: {}},
        ),
    }
    assert put_paths(mock_put_devices) == sorted(
        f"/entities/{entity_id}"
        for entity_id in (LOOSE, "sensor.printer_status", PRINTER_TOTAL, WEATHER_TEMPERATURE, WEATHER_HUMIDITY)
    )


async def test_share_flow_without_devices_skips_entity_step_and_groups_by_device(
    hass: HomeAssistant,
    local_devices: dict[str, str],
    mock_put_devices: AiohttpClientMocker,
    user_input: dict[str, Any],
    stored_subentries: Callable[[ConfigEntry], dict[str | None, Any]],
) -> None:
    """With no device picked there is nothing to tick; a picked entity of a device joins that device's subentry."""
    result = await start_share_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"device_ids": [], CONF_ENTITIES: [LOOSE, WEATHER_HUMIDITY]},
    )
    assert result["step_id"] == "share_remote_ids"

    with patch(SETUP_ENTRY, return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert stored_subentries(result["result"]) == {
        local_devices["weather"]: (
            SUBENTRY_DEVICE,
            "Wetterstation (1/2)",
            {CONF_DEVICE_ID: local_devices["weather"], CONF_ENTITIES: [WEATHER_HUMIDITY], CONF_ENTITY_MAPPING: {}},
        ),
        local_devices["loose"]: (
            SUBENTRY_ENTITY,
            "Aussentemperatur Template",
            {CONF_ENTITY_ID: LOOSE, CONF_ENTITY_MAPPING: {}},
        ),
    }


@pytest.mark.usefixtures("local_devices")
async def test_share_flow_refuses_this_integrations_own_device(
    hass: HomeAssistant,
    own_device: str,
    mock_put_devices: AiohttpClientMocker,
    user_input: dict[str, Any],
) -> None:
    """A mirrored device shared back to the server would echo forever, so it cannot be picked."""
    result = await start_share_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"device_ids": [own_device], CONF_ENTITIES: []},
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "share_devices"
    assert "own_device" in result["errors"].values()
    assert put_count(mock_put_devices) == 0


@pytest.mark.usefixtures("local_devices", "own_device")
async def test_share_flow_refuses_this_integrations_own_entity(
    hass: HomeAssistant,
    mock_put_devices: AiohttpClientMocker,
    user_input: dict[str, Any],
) -> None:
    """A mirrored entity picked on its own is refused the same way as its device."""
    result = await start_share_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"device_ids": [], CONF_ENTITIES: [OWN_ENTITY]},
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "share_devices"
    assert "own_device" in result["errors"].values()
    assert put_count(mock_put_devices) == 0


@pytest.mark.usefixtures("local_states")
async def test_share_flow_rejects_read_only_token(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entities_url: str,
    user_input: dict[str, Any],
) -> None:
    """A read token passes the check but cannot write, so the selection step says so."""
    aioclient_mock.get(entities_url, json=[])
    aioclient_mock.put(f"{entities_url}/sensor.living_room_temperature", status=403)

    result = await start_share_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"device_ids": [], CONF_ENTITIES: ["sensor.living_room_temperature"]},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "share_remote_ids"
    assert result["errors"] == {"base": "forbidden"}


async def test_share_flow_rejects_unknown_token(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entities_url: str,
    user_input: dict[str, Any],
) -> None:
    """A token the server does not know is caught on the connection step."""
    aioclient_mock.get(entities_url, status=401)

    result = await start_share_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)

    assert result["errors"] == {"base": "invalid_auth"}


@pytest.mark.usefixtures("init_integration")
async def test_share_and_receive_the_same_server(
    hass: HomeAssistant,
    mock_put: AiohttpClientMocker,
    user_input: dict[str, Any],
) -> None:
    """Receiving from a server does not block sharing to it; they are separate entries."""
    result = await start_share_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)

    assert result["step_id"] == "share_devices"


# Publisher -------------------------------------------------------------------------------------


async def test_start_pushes_every_selected_entity(
    init_share: MockConfigEntry,
    mock_put: AiohttpClientMocker,
) -> None:
    """Setup pushes the current states, with their attributes and without last_changed."""
    pushed = puts(mock_put)

    temperature = pushed["/entities/sensor.living_room_temperature"]
    assert temperature["state"] == "21.5"
    assert temperature["attributes"]["unit_of_measurement"] == "°C"
    assert "last_changed" not in temperature
    assert "/entities/binary_sensor.window" in pushed


async def test_state_change_is_pushed(
    init_share: MockConfigEntry,
    hass: HomeAssistant,
    mock_put: AiohttpClientMocker,
) -> None:
    """A change of a selected entity is pushed; unknown and unavailable are not."""
    before = put_count(mock_put)

    hass.states.async_set("binary_sensor.window", "on", {"friendly_name": "Window"})
    await hass.async_block_till_done()
    assert put_count(mock_put) == before + 1
    assert puts(mock_put)["/entities/binary_sensor.window"]["state"] == "on"

    hass.states.async_set("binary_sensor.window", "unavailable")
    await hass.async_block_till_done()
    assert put_count(mock_put) == before + 1


async def test_unselected_entity_is_not_pushed(
    init_share: MockConfigEntry,
    hass: HomeAssistant,
    mock_put: AiohttpClientMocker,
) -> None:
    """Only the selected entities leave this Home Assistant."""
    before = put_count(mock_put)

    hass.states.async_set("sensor.secret", "42")
    await hass.async_block_till_done()

    assert put_count(mock_put) == before


async def test_heartbeat_repushes_unchanged_entities(
    init_share: MockConfigEntry,
    hass: HomeAssistant,
    mock_put: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Every HEARTBEAT_INTERVAL all selected entities are pushed again, so the server keeps them fresh."""
    before = put_count(mock_put)

    freezer.tick(HEARTBEAT_INTERVAL + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert put_count(mock_put) == before + 2


async def test_attributes_are_made_json_safe(
    init_share: MockConfigEntry,
    hass: HomeAssistant,
    mock_put: AiohttpClientMocker,
) -> None:
    """Attributes such as datetimes are converted before they are sent."""
    moment = dt_util.utcnow()
    hass.states.async_set("binary_sensor.window", "on", {"since": moment})
    await hass.async_block_till_done()

    assert puts(mock_put)["/entities/binary_sensor.window"]["attributes"]["since"] == moment.isoformat()


async def test_rejected_token_starts_reauth(
    init_share: MockConfigEntry,
    hass: HomeAssistant,
    mock_put: AiohttpClientMocker,
    put_urls: list[str],
) -> None:
    """A 401 on a push opens the reauth flow."""
    mock_put.clear_requests()
    for url in put_urls:
        mock_put.put(url, status=401)

    hass.states.async_set("binary_sensor.window", "on")
    await hass.async_block_till_done()

    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]


async def test_server_error_is_survived(
    init_share: MockConfigEntry,
    hass: HomeAssistant,
    mock_put: AiohttpClientMocker,
    put_urls: list[str],
) -> None:
    """A failing server does not stop the publisher; the next change goes through once it recovers."""
    mock_put.clear_requests()
    for url in put_urls:
        mock_put.put(url, status=500)
    hass.states.async_set("binary_sensor.window", "on")
    await hass.async_block_till_done()

    mock_put.clear_requests()
    for url in put_urls:
        mock_put.put(url, status=204)
    hass.states.async_set("binary_sensor.window", "off")
    await hass.async_block_till_done()

    assert puts(mock_put)["/entities/binary_sensor.window"]["state"] == "off"
    assert init_share.runtime_data.publisher is not None
    assert init_share.runtime_data.publisher.last_error is None


async def test_publisher_pushes_union_of_subentries_with_their_mappings(
    hass: HomeAssistant,
    local_devices: dict[str, str],
    mock_put_devices: AiohttpClientMocker,
    device_subentry: Callable[..., ConfigSubentryData],
    entity_subentry: Callable[..., ConfigSubentryData],
    make_share_entry: Callable[..., MockConfigEntry],
) -> None:
    """Every subentry's entities are pushed once, each under the remote ID its own subentry gives it."""
    entry = make_share_entry(
        [
            device_subentry(
                local_devices["weather"],
                "Wetterstation (2/2)",
                [WEATHER_TEMPERATURE, WEATHER_HUMIDITY],
                {WEATHER_TEMPERATURE: "sensor.outdoor_temperature"},
            ),
            device_subentry(local_devices["printer"], "Drucker Büro (1/4)", [PRINTER_STATUS]),
            entity_subentry(LOOSE, local_devices["loose"], "Aussentemperatur Template"),
            entity_subentry(WEATHER_HUMIDITY, "registry-humidity", "Humidity"),
        ],
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert put_paths(mock_put_devices) == [
        f"/entities/{LOOSE}",
        f"/entities/{PRINTER_STATUS}",
        "/entities/sensor.outdoor_temperature",
        f"/entities/{WEATHER_HUMIDITY}",
    ]


async def test_removing_a_subentry_stops_pushing_its_entities(
    init_share: MockConfigEntry,
    hass: HomeAssistant,
    mock_put: AiohttpClientMocker,
) -> None:
    """Deleting a subentry reloads the entry once; its entity goes quiet, the others keep being pushed."""
    window = next(
        subentry
        for subentry in init_share.subentries.values()
        if subentry.data[CONF_ENTITY_ID] == "binary_sensor.window"
    )
    with patch(SETUP_ENTRY, wraps=async_setup_entry) as setup_entry:
        assert hass.config_entries.async_remove_subentry(init_share, window.subentry_id)
        await hass.async_block_till_done()
    assert setup_entry.call_count == 1
    mock_put.mock_calls.clear()

    hass.states.async_set("binary_sensor.window", "on")
    hass.states.async_set("sensor.living_room_temperature", "22.0")
    await hass.async_block_till_done()

    assert put_paths(mock_put) == ["/entities/sensor.living_room_temperature"]


async def test_share_reconfigure_reloads_once(
    init_share: MockConfigEntry,
    hass: HomeAssistant,
) -> None:
    """The update listener that reloads on subentry changes does not add a second reload to reconfigure."""
    with patch(SETUP_ENTRY, wraps=async_setup_entry) as setup_entry:
        result = await init_share.start_reconfigure_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_URL: SERVER_URL, CONF_API_TOKEN: "other-token", CONF_VERIFY_SSL: True},
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert init_share.data[CONF_API_TOKEN] == "other-token"
    assert setup_entry.call_count == 1


async def test_share_reauth_reloads_once(
    init_share: MockConfigEntry,
    hass: HomeAssistant,
) -> None:
    """A new token is stored and the share entry reloads exactly once."""
    with patch(SETUP_ENTRY, wraps=async_setup_entry) as setup_entry:
        result = await init_share.start_reauth_flow(hass)
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_API_TOKEN: "new-token"})
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert init_share.data[CONF_API_TOKEN] == "new-token"
    assert setup_entry.call_count == 1


def test_only_receive_entries_have_options(
    config_entry: MockConfigEntry,
    share_entry: MockConfigEntry,
) -> None:
    """A share entry is changed through its subentries; only a receive entry keeps the Configure dialog."""
    assert HofmaetteliTelemetryConfigFlowHandler.async_supports_options_flow(config_entry) is True
    assert HofmaetteliTelemetryConfigFlowHandler.async_supports_options_flow(share_entry) is False


def test_only_share_entries_have_subentries(
    config_entry: MockConfigEntry,
    share_entry: MockConfigEntry,
) -> None:
    """Devices and entities can be added to a share entry, nothing to a receive entry."""
    assert HofmaetteliTelemetryConfigFlowHandler.async_get_supported_subentry_types(config_entry) == {}
    assert set(HofmaetteliTelemetryConfigFlowHandler.async_get_supported_subentry_types(share_entry)) == {
        SUBENTRY_DEVICE,
        SUBENTRY_ENTITY,
    }
