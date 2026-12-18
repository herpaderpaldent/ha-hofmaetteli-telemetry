"""Tests for publishing shared entities under a configured remote entity ID."""

from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.hofmaetteli_telemetry.api import HofmaetteliTelemetryApiClientRateLimitError
from custom_components.hofmaetteli_telemetry.config_flow_handler.validators import validate_entity_mapping
from custom_components.hofmaetteli_telemetry.const import CONF_ENTITIES, CONF_ENTITY_MAPPING, DOMAIN, MODE_SHARE
from custom_components.hofmaetteli_telemetry.coordinator.publisher import HEARTBEAT_INTERVAL
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

SETUP_ENTRY = "custom_components.hofmaetteli_telemetry.async_setup_entry"
PUT_ENTITY = "custom_components.hofmaetteli_telemetry.api.HofmaetteliTelemetryApiClient.async_put_entity"

LOCAL = "sensor.living_room_temperature"
REMOTE = "sensor.ws2900_outdoor_temperature"
REPLACEMENT = "sensor.gw1200_outdoor_temperature"
SHARED = [LOCAL, "binary_sensor.window"]


def put_paths(mocker: AiohttpClientMocker) -> list[str]:
    """
    List the paths the mocker saw pushes to, in order.

    Returns:
        One path per PUT request.

    """
    return [str(call[1].path) for call in mocker.mock_calls if call[0].lower() == "put"]


@pytest.fixture
def mock_put_remote(mock_put: AiohttpClientMocker, entities_url: str) -> AiohttpClientMocker:
    """
    Also accept pushes under the remote IDs these tests map to.

    Returns:
        The mocker, so a test can inspect the pushes.

    """
    for entity_id in (REMOTE, "sensor.other"):
        mock_put.put(f"{entities_url}/{entity_id}", status=204)
    return mock_put


@pytest.fixture
def mapped_entry(share_entry: MockConfigEntry) -> MockConfigEntry:
    """
    Return the share entry with its temperature sensor published under REMOTE.

    Returns:
        The config entry, not yet added to Home Assistant.

    """
    return MockConfigEntry(
        domain=DOMAIN,
        title=share_entry.title,
        data=share_entry.data,
        options={CONF_ENTITIES: SHARED, CONF_ENTITY_MAPPING: {LOCAL: REMOTE}},
    )


@pytest.fixture
async def init_mapped(
    hass: HomeAssistant,
    local_states: None,
    mock_put_remote: AiohttpClientMocker,
    mapped_entry: MockConfigEntry,
) -> MockConfigEntry:
    """
    Set up the mapped share entry and let it push its initial states.

    Returns:
        The config entry, now loaded.

    """
    mapped_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mapped_entry.entry_id)
    await hass.async_block_till_done()
    return mapped_entry


# Validation ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("user_input", "mapping", "errors"),
    [
        pytest.param({}, {}, {}, id="nothing-mapped"),
        pytest.param({LOCAL: "  "}, {}, {}, id="blank-is-unmapped"),
        pytest.param({LOCAL: LOCAL}, {}, {}, id="own-id-is-unmapped"),
        pytest.param({LOCAL: f" {REMOTE} "}, {LOCAL: REMOTE}, {}, id="mapped-and-stripped"),
        pytest.param({LOCAL: "sensor.Outdoor"}, {}, {LOCAL: "invalid_remote_entity_id"}, id="upper-case"),
        pytest.param({LOCAL: "outdoor_temperature"}, {}, {LOCAL: "invalid_remote_entity_id"}, id="no-domain"),
        pytest.param({LOCAL: "binary_sensor.outdoor"}, {}, {LOCAL: "remote_domain_mismatch"}, id="other-domain"),
        pytest.param(
            {LOCAL: "binary_sensor.window"},
            {},
            {LOCAL: "remote_domain_mismatch"},
            id="domain-checked-before-collision",
        ),
        pytest.param(
            {LOCAL: REMOTE, "sensor.humidity": REMOTE},
            {LOCAL: REMOTE, "sensor.humidity": REMOTE},
            {LOCAL: "duplicate_remote_entity_id", "sensor.humidity": "duplicate_remote_entity_id"},
            id="two-mapped-to-one",
        ),
        pytest.param(
            {LOCAL: "sensor.humidity"},
            {LOCAL: "sensor.humidity"},
            {LOCAL: "duplicate_remote_entity_id", "sensor.humidity": "duplicate_remote_entity_id"},
            id="mapped-onto-unmapped",
        ),
        pytest.param(
            {LOCAL: "sensor.humidity", "sensor.humidity": LOCAL},
            {LOCAL: "sensor.humidity", "sensor.humidity": LOCAL},
            {},
            id="swap-is-allowed",
        ),
    ],
)
def test_validate_entity_mapping(
    user_input: dict[str, Any],
    mapping: dict[str, str],
    errors: dict[str, str],
) -> None:
    """Every effective remote ID is a valid entity ID of the same domain, and unique."""
    result = validate_entity_mapping([LOCAL, "sensor.humidity", "binary_sensor.window"], user_input)

    assert result == (mapping, errors)


def test_mapping_ignores_fields_of_unselected_entities() -> None:
    """A value for an entity that is no longer selected is dropped, not stored."""
    mapping, errors = validate_entity_mapping(["binary_sensor.window"], {LOCAL: REMOTE})

    assert (mapping, errors) == ({}, {})


# Config flow -----------------------------------------------------------------------------------


@pytest.mark.usefixtures("local_states")
async def test_setup_flow_stores_mapping_and_pushes_under_remote_id(
    hass: HomeAssistant,
    mock_put_remote: AiohttpClientMocker,
    user_input: dict[str, Any],
) -> None:
    """The one-time push at the end of setup already uses the remote ID."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": MODE_SHARE})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_ENTITIES: SHARED})

    with patch(SETUP_ENTRY, return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {LOCAL: REMOTE})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"] == {CONF_ENTITIES: SHARED, CONF_ENTITY_MAPPING: {LOCAL: REMOTE}}
    assert sorted(put_paths(mock_put_remote)) == ["/entities/binary_sensor.window", f"/entities/{REMOTE}"]


@pytest.mark.usefixtures("local_states")
async def test_setup_flow_rejects_invalid_remote_id_without_pushing(
    hass: HomeAssistant,
    mock_put_remote: AiohttpClientMocker,
    user_input: dict[str, Any],
) -> None:
    """An invalid remote ID keeps the form open, keeps the typed value, and sends nothing."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": MODE_SHARE})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_ENTITIES: SHARED})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {LOCAL: "binary_sensor.window"})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "share_remote_ids"
    assert result["errors"] == {LOCAL: "remote_domain_mismatch"}
    assert put_paths(mock_put_remote) == []


# Publisher -------------------------------------------------------------------------------------


async def test_mapped_entity_is_published_only_under_remote_id(
    init_mapped: MockConfigEntry,
    hass: HomeAssistant,
    mock_put_remote: AiohttpClientMocker,
) -> None:
    """The initial push and every change use the remote ID; an unmapped entity keeps its own."""
    hass.states.async_set(LOCAL, "22.0", {"unit_of_measurement": "°C"})
    await hass.async_block_till_done()

    assert put_paths(mock_put_remote) == [
        f"/entities/{REMOTE}",
        "/entities/binary_sensor.window",
        f"/entities/{REMOTE}",
    ]


async def test_heartbeat_uses_remote_id(
    init_mapped: MockConfigEntry,
    hass: HomeAssistant,
    mock_put_remote: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The periodic re-push resolves the remote ID too."""
    before = len(put_paths(mock_put_remote))

    freezer.tick(HEARTBEAT_INTERVAL + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert put_paths(mock_put_remote)[before:] == [f"/entities/{REMOTE}", "/entities/binary_sensor.window"]


async def test_rate_limited_push_is_retried_under_remote_id(
    init_mapped: MockConfigEntry,
    hass: HomeAssistant,
) -> None:
    """A state put back after a 429 goes out again under the remote ID."""
    put = AsyncMock(side_effect=[HofmaetteliTelemetryApiClientRateLimitError("slow down", retry_after=0), None])
    with patch(PUT_ENTITY, put):
        hass.states.async_set(LOCAL, "23.0")
        await hass.async_block_till_done()

    assert [call.args[0] for call in put.await_args_list] == [REMOTE, REMOTE]


async def test_mapping_survives_reload(
    init_mapped: MockConfigEntry,
    hass: HomeAssistant,
    mock_put_remote: AiohttpClientMocker,
) -> None:
    """After a reload, which is what a restart does to the entry, the mapping is still applied."""
    await hass.config_entries.async_reload(init_mapped.entry_id)
    await hass.async_block_till_done()
    mock_put_remote.mock_calls.clear()

    hass.states.async_set(LOCAL, "24.0")
    await hass.async_block_till_done()

    assert put_paths(mock_put_remote) == [f"/entities/{REMOTE}"]


# Options flow ----------------------------------------------------------------------------------


async def test_options_prefill_mapping_and_keep_it(
    init_mapped: MockConfigEntry,
    hass: HomeAssistant,
) -> None:
    """Changing the selection keeps the remote IDs of the entities still selected."""
    result = await hass.config_entries.options.async_init(init_mapped.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {CONF_ENTITIES: SHARED})

    assert result["step_id"] == "share_remote_ids"
    suggested = {str(key): key.description["suggested_value"] for key in result["data_schema"].schema}
    assert suggested == {LOCAL: REMOTE, "binary_sensor.window": None}

    result = await hass.config_entries.options.async_configure(result["flow_id"], {LOCAL: REMOTE})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert init_mapped.options[CONF_ENTITY_MAPPING] == {LOCAL: REMOTE}


async def test_options_drop_mapping_of_deselected_entity(
    init_mapped: MockConfigEntry,
    hass: HomeAssistant,
) -> None:
    """A deselected entity leaves no mapping behind."""
    result = await hass.config_entries.options.async_init(init_mapped.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_ENTITIES: ["binary_sensor.window"]},
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()

    assert init_mapped.options == {CONF_ENTITIES: ["binary_sensor.window"], CONF_ENTITY_MAPPING: {}}


async def test_options_replace_source_entity_keeping_remote_id(
    init_mapped: MockConfigEntry,
    hass: HomeAssistant,
    mock_put_remote: AiohttpClientMocker,
) -> None:
    """A new local sensor takes over the old one's remote ID, without a restart, and the old one goes quiet."""
    hass.states.async_set(REPLACEMENT, "18.0", {"unit_of_measurement": "°C"})
    result = await hass.config_entries.options.async_init(init_mapped.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_ENTITIES: [REPLACEMENT, "binary_sensor.window"]},
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], {REPLACEMENT: REMOTE})
    await hass.async_block_till_done()

    assert init_mapped.options[CONF_ENTITY_MAPPING] == {REPLACEMENT: REMOTE}
    mock_put_remote.mock_calls.clear()

    hass.states.async_set(LOCAL, "30.0")
    hass.states.async_set(REPLACEMENT, "18.5", {"unit_of_measurement": "°C"})
    await hass.async_block_till_done()

    assert put_paths(mock_put_remote) == [f"/entities/{REMOTE}"]


async def test_options_reject_collision_with_unmapped_entity(
    init_mapped: MockConfigEntry,
    hass: HomeAssistant,
) -> None:
    """Publishing one entity under another shared entity's own ID is refused, and the options stay as they were."""
    result = await hass.config_entries.options.async_init(init_mapped.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_ENTITIES: [LOCAL, "sensor.other"]},
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], {LOCAL: "sensor.other"})

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {LOCAL: "duplicate_remote_entity_id", "sensor.other": "duplicate_remote_entity_id"}
    assert init_mapped.options[CONF_ENTITY_MAPPING] == {LOCAL: REMOTE}
