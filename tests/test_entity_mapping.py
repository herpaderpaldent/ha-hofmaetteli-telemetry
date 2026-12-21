"""Tests for publishing shared entities under a configured remote entity ID."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.hofmaetteli_telemetry.api import HofmaetteliTelemetryApiClientRateLimitError
from custom_components.hofmaetteli_telemetry.config_flow_handler.validators import validate_entity_mapping
from custom_components.hofmaetteli_telemetry.const import CONF_ENTITIES, CONF_ENTITY_MAPPING, DOMAIN, MODE_SHARE
from custom_components.hofmaetteli_telemetry.coordinator.publisher import HEARTBEAT_INTERVAL
from homeassistant.config_entries import SOURCE_USER, ConfigEntry, ConfigSubentry, ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

# Entity IDs of the local_devices fixture, and the subentry types and keys a share entry persists.
CONF_ENTITY_ID = "entity_id"
SUBENTRY_ENTITY = "entity"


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
def mapped_entry(
    entity_subentry: Callable[..., ConfigSubentryData], make_share_entry: Callable[..., MockConfigEntry]
) -> MockConfigEntry:
    """
    Return a share entry with its temperature sensor published under REMOTE, beside two unmapped entities.

    Returns:
        The config entry, not yet added to Home Assistant.

    """
    return make_share_entry(
        [
            entity_subentry(LOCAL, "registry-living-room", "Living room", {LOCAL: REMOTE}),
            entity_subentry("binary_sensor.window", "registry-window", "Window"),
            entity_subentry("sensor.other", "registry-other", "Other"),
        ],
    )


def entity_subentry_of(entry: MockConfigEntry, entity_id: str) -> Any:
    """
    Find the entity subentry that shares an entity.

    Returns:
        The subentry.

    """
    return next(subentry for subentry in entry.subentries.values() if subentry.data.get(CONF_ENTITY_ID) == entity_id)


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


def entry_mappings(entry: MockConfigEntry) -> dict[str, dict[str, str]]:
    """
    Read the remote IDs of a share entry whose subentries are all entity subentries.

    Returns:
        Each subentry's stored mapping, keyed by the entity it shares.

    """
    return {
        subentry.data[CONF_ENTITY_ID]: dict(subentry.data[CONF_ENTITY_MAPPING])
        for subentry in entry.subentries.values()
        if subentry.subentry_type == SUBENTRY_ENTITY
    }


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


@pytest.mark.parametrize(
    ("user_input", "taken", "errors"),
    [
        pytest.param({}, [LOCAL], {LOCAL: "duplicate_remote_entity_id"}, id="own-id-taken-elsewhere"),
        pytest.param({LOCAL: REMOTE}, [REMOTE], {LOCAL: "duplicate_remote_entity_id"}, id="mapped-onto-taken"),
        pytest.param({LOCAL: REMOTE}, [LOCAL], {}, id="mapped-away-from-taken"),
        pytest.param({}, ["sensor.unrelated"], {}, id="unrelated-taken"),
    ],
)
def test_validate_entity_mapping_against_other_subentries(
    user_input: dict[str, Any],
    taken: list[str],
    errors: dict[str, str],
) -> None:
    """A remote ID another subentry already publishes under is refused, whether mapped or the entity's own."""
    assert validate_entity_mapping([LOCAL], user_input, taken=taken)[1] == errors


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
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"device_ids": [], CONF_ENTITIES: SHARED},
    )

    with patch(SETUP_ENTRY, return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {LOCAL: REMOTE})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry_mappings(entry) == {LOCAL: {LOCAL: REMOTE}, "binary_sensor.window": {}}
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
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"device_ids": [], CONF_ENTITIES: SHARED},
    )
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


# Subentry reconfigure -------------------------------------------------------------------------


async def test_reconfigure_prefills_mapping_and_keeps_it(
    init_mapped: MockConfigEntry,
    hass: HomeAssistant,
) -> None:
    """The remote ID step shows the stored remote ID, and submitting it unchanged keeps it."""
    subentry = entity_subentry_of(init_mapped, LOCAL)
    result = await init_mapped.start_subentry_reconfigure_flow(hass, subentry.subentry_id)

    assert result["step_id"] == "remote_ids"
    suggested = {str(key): (key.description or {}).get("suggested_value") for key in result["data_schema"].schema}
    assert suggested == {LOCAL: REMOTE}

    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {LOCAL: REMOTE})
    assert result["type"] is FlowResultType.ABORT
    assert entry_mappings(init_mapped)[LOCAL] == {LOCAL: REMOTE}


async def test_replace_source_entity_keeping_remote_id(
    init_mapped: MockConfigEntry,
    hass: HomeAssistant,
    mock_put_remote: AiohttpClientMocker,
    subentry_for: Callable[[ConfigEntry, str], ConfigSubentry],
) -> None:
    """A new local sensor takes over the old one's remote ID, without a restart, and the old one goes quiet."""
    replacement = er.async_get(hass).async_get_or_create(
        "sensor",
        "template",
        "gw1200_outdoor_temperature",
        suggested_object_id="gw1200_outdoor_temperature",
    )
    assert replacement.entity_id == REPLACEMENT
    hass.states.async_set(REPLACEMENT, "18.0", {"unit_of_measurement": "°C"})
    hass.config_entries.async_remove_subentry(init_mapped, entity_subentry_of(init_mapped, LOCAL).subentry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.subentries.async_init(
        (init_mapped.entry_id, SUBENTRY_ENTITY),
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {CONF_ENTITY_ID: REPLACEMENT})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {REPLACEMENT: REMOTE})
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert subentry_for(init_mapped, replacement.id).data[CONF_ENTITY_MAPPING] == {REPLACEMENT: REMOTE}
    mock_put_remote.mock_calls.clear()

    hass.states.async_set(LOCAL, "30.0")
    hass.states.async_set(REPLACEMENT, "18.5", {"unit_of_measurement": "°C"})
    await hass.async_block_till_done()

    assert put_paths(mock_put_remote) == [f"/entities/{REMOTE}"]


async def test_reconfigure_rejects_collision_with_unmapped_entity(
    init_mapped: MockConfigEntry,
    hass: HomeAssistant,
) -> None:
    """Publishing one entity under another shared entity's own ID is refused, and the mapping stays as it was."""
    subentry = entity_subentry_of(init_mapped, LOCAL)
    result = await init_mapped.start_subentry_reconfigure_flow(hass, subentry.subentry_id)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {LOCAL: "sensor.other"})

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {LOCAL: "duplicate_remote_entity_id"}
    assert entry_mappings(init_mapped)[LOCAL] == {LOCAL: REMOTE}
