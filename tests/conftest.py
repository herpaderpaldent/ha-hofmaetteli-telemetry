"""Shared fixtures for the hofmaetteli_telemetry tests."""

from collections.abc import Callable, Generator, Mapping
import copy
import logging
from typing import Any

import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.hofmaetteli_telemetry.const import (
    CONF_ENTITIES,
    CONF_ENTITY_MAPPING,
    CONF_MODE,
    DOMAIN,
    MODE_RECEIVE,
    MODE_SHARE,
)
from homeassistant.config_entries import ConfigEntry, ConfigEntryDisabler, ConfigSubentry, ConfigSubentryData
from homeassistant.const import CONF_API_TOKEN, CONF_URL, CONF_VERIFY_SSL, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

SERVER_URL = "https://telemetry.example.org"
ENTITIES_URL = f"{SERVER_URL}/entities"
TOKEN = "read-token"

# The shape `GET /entities?full=true` returns, taken from the server's LatestResponse model.
API_RESPONSE: list[dict[str, Any]] = [
    {
        "entity_id": "sensor.outdoor_temperature",
        "state": "12.5",
        "attributes": {
            "friendly_name": "Outdoor temperature",
            "unit_of_measurement": "°C",
            "device_class": "temperature",
            "state_class": "measurement",
            "battery": 87,
        },
        "ts": "2026-11-06T08:00:00+00:00",
        "stale": False,
    },
    {
        "entity_id": "sensor.weather_condition",
        "state": "sunny",
        "attributes": {"friendly_name": "Weather condition"},
        "ts": "2026-11-06T08:00:00+00:00",
        "stale": True,
    },
    {
        "entity_id": "binary_sensor.front_door",
        "state": "on",
        "attributes": {"friendly_name": "Front door", "device_class": "door"},
        "ts": "2026-11-06T08:00:00+00:00",
        "stale": False,
    },
]
SELECTED = ["sensor.outdoor_temperature", "sensor.weather_condition", "binary_sensor.front_door"]
SHARED = ["sensor.living_room_temperature", "binary_sensor.window"]

# A share entry's subentry types and keys are a persisted contract, so the tests spell them out.
SUBENTRY_DEVICE = "device"
SUBENTRY_ENTITY = "entity"
CONF_DEVICE_ID = "device_id"
CONF_ENTITY_ID = "entity_id"

PRINTER_STATUS = "sensor.drucker_buro_status"
PRINTER_TOTAL = "sensor.drucker_buro_pages_total"
PRINTER_BLACK = "sensor.drucker_buro_black_pages"
PRINTER_CYAN = "sensor.drucker_buro_cyan_pages"
PRINTER_WIFI = "sensor.drucker_buro_wifi"
WEATHER_TEMPERATURE = "sensor.wetterstation_temperature"
WEATHER_HUMIDITY = "sensor.wetterstation_humidity"
LOOSE = "sensor.aussentemperatur"
OWN_ENTITY = "sensor.telemetry_other_example_org_outdoor_temperature"

# Remote IDs the share tests publish under, besides the local entity IDs.
REMOTE_TARGETS = [
    "sensor.printer_status",
    "sensor.outdoor_temperature",
    "sensor.outdoor_humidity",
    "sensor.ws2900_outdoor_temperature",
]


@pytest.fixture(autouse=True)
def fail_on_deprecation_report(caplog: pytest.LogCaptureFixture) -> Generator[None]:
    """Fail a test when Home Assistant logs a deprecation this integration caused."""
    yield
    reports = [
        message
        for record in [*caplog.get_records("setup"), *caplog.get_records("call")]
        if record.levelno >= logging.WARNING
        and DOMAIN in (message := record.getMessage())
        and message.startswith(("Detected that custom integration", "The deprecated"))
    ]
    assert not reports, "\n".join(reports)


@pytest.fixture
def api_response() -> list[dict[str, Any]]:
    """Return a copy of the server response, safe for a test to modify."""
    return copy.deepcopy(API_RESPONSE)


@pytest.fixture
def entities_url() -> str:
    """Return the URL the integration polls."""
    return ENTITIES_URL


@pytest.fixture
def user_input() -> dict[str, Any]:
    """Return what a user types into the first config flow step, with sloppy whitespace and a trailing slash."""
    return {CONF_URL: f"  {SERVER_URL}/ ", CONF_API_TOKEN: TOKEN, CONF_VERIFY_SSL: True}


@pytest.fixture
def mock_server(
    aioclient_mock: AiohttpClientMocker,
    api_response: list[dict[str, Any]],
) -> AiohttpClientMocker:
    """
    Answer the entities request with the api_response fixture.

    Returns:
        The mocker, so a test can change the response or count calls.

    """
    aioclient_mock.get(ENTITIES_URL, json=api_response)
    return aioclient_mock


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """Return a config entry that mirrors every entity in API_RESPONSE."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Receiving from telemetry.example.org",
        data={CONF_URL: SERVER_URL, CONF_API_TOKEN: TOKEN, CONF_VERIFY_SSL: True, CONF_MODE: MODE_RECEIVE},
        options={CONF_ENTITIES: SELECTED},
    )


def _device_subentry(
    device_id: str,
    title: str,
    entities: list[str],
    entity_mapping: Mapping[str, str] | None = None,
) -> ConfigSubentryData:
    """
    Describe one shared device as a share entry stores it.

    Returns:
        The subentry data, ready for MockConfigEntry(subentries_data=...).

    """
    return ConfigSubentryData(
        subentry_type=SUBENTRY_DEVICE,
        unique_id=device_id,
        title=title,
        data={CONF_DEVICE_ID: device_id, CONF_ENTITIES: entities, CONF_ENTITY_MAPPING: dict(entity_mapping or {})},
    )


def _entity_subentry(
    entity_id: str,
    unique_id: str,
    title: str,
    entity_mapping: Mapping[str, str] | None = None,
) -> ConfigSubentryData:
    """
    Describe one shared entity without a device as a share entry stores it.

    Returns:
        The subentry data, ready for MockConfigEntry(subentries_data=...).

    """
    return ConfigSubentryData(
        subentry_type=SUBENTRY_ENTITY,
        unique_id=unique_id,
        title=title,
        data={CONF_ENTITY_ID: entity_id, CONF_ENTITY_MAPPING: dict(entity_mapping or {})},
    )


def _stored_subentries(entry: ConfigEntry) -> dict[str | None, tuple[str, str, dict[str, Any]]]:
    """
    Summarise a share entry's subentries for comparison, with the entity lists sorted.

    Returns:
        Subentry type, title and data, keyed by the subentry's unique ID.

    """
    return {
        subentry.unique_id: (
            subentry.subentry_type,
            subentry.title,
            {key: sorted(value) if key == CONF_ENTITIES else value for key, value in subentry.data.items()},
        )
        for subentry in entry.subentries.values()
    }


def _subentry_for(entry: ConfigEntry, unique_id: str) -> ConfigSubentry:
    """
    Find a share entry's subentry by its unique ID.

    Returns:
        The subentry.

    """
    return next(subentry for subentry in entry.subentries.values() if subentry.unique_id == unique_id)


def _make_share_entry(subentries: list[ConfigSubentryData], *, version: int = 2, **kwargs: Any) -> MockConfigEntry:
    """
    Build a share entry for telemetry.example.org with the given subentries.

    Returns:
        The config entry, not yet added to Home Assistant.

    """
    return MockConfigEntry(
        domain=DOMAIN,
        title="Sharing to telemetry.example.org",
        data={CONF_URL: SERVER_URL, CONF_API_TOKEN: "write-token", CONF_VERIFY_SSL: True, CONF_MODE: MODE_SHARE},
        version=version,
        subentries_data=subentries,
        **kwargs,
    )


@pytest.fixture
def device_subentry() -> Callable[..., ConfigSubentryData]:
    """Return the builder of a stored device subentry: device ID, title, entities, optional mapping."""
    return _device_subentry


@pytest.fixture
def entity_subentry() -> Callable[..., ConfigSubentryData]:
    """Return the builder of a stored entity subentry: entity ID, unique ID, title, optional mapping."""
    return _entity_subentry


@pytest.fixture
def make_share_entry() -> Callable[..., MockConfigEntry]:
    """Return the builder of a share entry from a list of subentries."""
    return _make_share_entry


@pytest.fixture
def stored_subentries() -> Callable[[ConfigEntry], dict[str | None, tuple[str, str, dict[str, Any]]]]:
    """Return the summary of an entry's subentries: type, title and data (entities sorted) per unique ID."""
    return _stored_subentries


@pytest.fixture
def subentry_for() -> Callable[[ConfigEntry, str], ConfigSubentry]:
    """Return the lookup of an entry's subentry by unique ID."""
    return _subentry_for


@pytest.fixture
def share_entry() -> MockConfigEntry:
    """Return a config entry that shares two local entities without a device, one subentry each."""
    return _make_share_entry(
        [
            _entity_subentry("sensor.living_room_temperature", "registry-living-room", "Living room"),
            _entity_subentry("binary_sensor.window", "registry-window", "Window"),
        ],
    )


@pytest.fixture
def local_devices(hass: HomeAssistant) -> dict[str, str]:
    """
    Register a printer, a weather station and a device-less template sensor, with states.

    The printer has two diagnostic entities and one disabled entity, so it has 4 enabled entities.

    Returns:
        The device IDs under `printer` and `weather`, the template sensor's registry entry ID under `loose`.

    """
    printer_entry = MockConfigEntry(domain="printer_vendor")
    printer_entry.add_to_hass(hass)
    weather_entry = MockConfigEntry(domain="weather_vendor")
    weather_entry.add_to_hass(hass)
    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)

    printer = device_registry.async_get_or_create(
        config_entry_id=printer_entry.entry_id,
        identifiers={("printer_vendor", "printer-1")},
        name="Drucker Büro",
    )
    weather = device_registry.async_get_or_create(
        config_entry_id=weather_entry.entry_id,
        identifiers={("weather_vendor", "station-1")},
        name="Wetterstation",
    )

    def register(
        entity_id: str,
        config_entry: MockConfigEntry | None,
        device_id: str | None,
        **kwargs: Any,
    ) -> er.RegistryEntry:
        domain, object_id = entity_id.split(".")
        entry = entity_registry.async_get_or_create(
            domain,
            config_entry.domain if config_entry else "template",
            object_id,
            suggested_object_id=object_id,
            config_entry=config_entry,
            device_id=device_id,
            **kwargs,
        )
        assert entry.entity_id == entity_id
        return entry

    register(PRINTER_STATUS, printer_entry, printer.id, original_name="Status")
    register(PRINTER_TOTAL, printer_entry, printer.id, original_name="Pages total")
    register(PRINTER_BLACK, printer_entry, printer.id, entity_category=EntityCategory.DIAGNOSTIC)
    register(PRINTER_CYAN, printer_entry, printer.id, entity_category=EntityCategory.DIAGNOSTIC)
    register(PRINTER_WIFI, printer_entry, printer.id, disabled_by=er.RegistryEntryDisabler.USER)
    register(WEATHER_TEMPERATURE, weather_entry, weather.id, original_name="Temperature")
    register(WEATHER_HUMIDITY, weather_entry, weather.id, original_name="Humidity")
    loose = register(LOOSE, None, None, original_name="Aussentemperatur Template")

    for entity_id, state in (
        (PRINTER_STATUS, "idle"),
        (PRINTER_TOTAL, "1234"),
        (PRINTER_BLACK, "80"),
        (PRINTER_CYAN, "60"),
        (WEATHER_TEMPERATURE, "8.5"),
        (WEATHER_HUMIDITY, "71"),
    ):
        hass.states.async_set(entity_id, state)
    hass.states.async_set(LOOSE, "9.0", {"friendly_name": "Aussentemperatur Template"})

    return {"printer": printer.id, "weather": weather.id, "loose": loose.id}


@pytest.fixture
def own_device(hass: HomeAssistant) -> str:
    """
    Register a device and entity of a disabled receive entry of this integration, as mirrored entities have.

    Returns:
        The device ID.

    """
    receive_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Receiving from other.example.org",
        data={
            CONF_URL: "https://other.example.org",
            CONF_API_TOKEN: TOKEN,
            CONF_VERIFY_SSL: True,
            CONF_MODE: MODE_RECEIVE,
        },
        disabled_by=ConfigEntryDisabler.USER,
    )
    receive_entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=receive_entry.entry_id,
        identifiers={(DOMAIN, receive_entry.entry_id)},
        name="other.example.org",
    )
    domain, object_id = OWN_ENTITY.split(".")
    er.async_get(hass).async_get_or_create(
        domain,
        DOMAIN,
        f"{receive_entry.entry_id}_sensor.outdoor_temperature",
        suggested_object_id=object_id,
        config_entry=receive_entry,
        device_id=device.id,
    )
    hass.states.async_set(OWN_ENTITY, "12.5")
    return device.id


@pytest.fixture
def local_states(hass: HomeAssistant) -> None:
    """Create the local entities a share entry pushes."""
    hass.states.async_set(
        "sensor.living_room_temperature",
        "21.5",
        {"unit_of_measurement": "°C", "device_class": "temperature", "friendly_name": "Living room"},
    )
    hass.states.async_set("binary_sensor.window", "off", {"friendly_name": "Window"})


@pytest.fixture
def put_urls() -> list[str]:
    """Return the URLs a share entry pushes its entities to."""
    return [f"{ENTITIES_URL}/{entity_id}" for entity_id in SHARED]


@pytest.fixture
def mock_put(aioclient_mock: AiohttpClientMocker, put_urls: list[str]) -> AiohttpClientMocker:
    """
    Accept every push with 204, and answer the token check of a write-only token with 403.

    Returns:
        The mocker, so a test can inspect the pushes.

    """
    for url in put_urls:
        aioclient_mock.put(url, status=204)
    aioclient_mock.get(ENTITIES_URL, status=403)
    return aioclient_mock


@pytest.fixture
def mock_put_devices(mock_put: AiohttpClientMocker) -> AiohttpClientMocker:
    """
    Also accept pushes of every local_devices entity and of every remote ID in REMOTE_TARGETS.

    Returns:
        The mocker, so a test can inspect the pushes.

    """
    for entity_id in (
        PRINTER_STATUS,
        PRINTER_TOTAL,
        PRINTER_BLACK,
        PRINTER_CYAN,
        WEATHER_TEMPERATURE,
        WEATHER_HUMIDITY,
        LOOSE,
        "sensor.wetterstation_outdoor",
        *REMOTE_TARGETS,
    ):
        mock_put.put(f"{ENTITIES_URL}/{entity_id}", status=204)
    return mock_put


@pytest.fixture
async def init_share(
    hass: HomeAssistant,
    local_states: None,
    mock_put: AiohttpClientMocker,
    share_entry: MockConfigEntry,
) -> MockConfigEntry:
    """
    Set up a share entry and let it push its initial states.

    Returns:
        The config entry, now loaded.

    """
    share_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(share_entry.entry_id)
    await hass.async_block_till_done()
    return share_entry


@pytest.fixture
async def init_integration(
    hass: HomeAssistant,
    mock_server: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> MockConfigEntry:
    """
    Set up the integration from a config entry.

    Returns:
        The config entry, now loaded.

    """
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry
