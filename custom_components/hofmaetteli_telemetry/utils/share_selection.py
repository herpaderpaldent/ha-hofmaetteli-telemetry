"""
What a share entry shares: local entities grouped by device, and the subentries that store them.

A share entry has one `device` subentry per shared device, listing the ticked entities, and one
`entity` subentry per shared entity without a device. Each carries the remote IDs of its own entities.
"""

from collections.abc import Iterable, Mapping
from typing import Any

from custom_components.hofmaetteli_telemetry.const import (
    CONF_ENTITIES,
    CONF_ENTITY_MAPPING,
    DOMAIN,
    SUBENTRY_DEVICE,
    SUBENTRY_ENTITY,
)
from homeassistant.config_entries import ConfigSubentry, ConfigSubentryData
from homeassistant.const import CONF_DEVICE_ID, CONF_ENTITY_ID
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er


@callback
def _is_own_config_entry(hass: HomeAssistant, config_entry_id: str | None) -> bool:
    entry = hass.config_entries.async_get_entry(config_entry_id) if config_entry_id else None
    return entry is not None and entry.domain == DOMAIN


@callback
def is_own_device(hass: HomeAssistant, device_id: str) -> bool:
    """
    Tell whether a device belongs to this integration, whose entities mirror another server.

    Sharing one back would publish what was received, and the receiver would mirror it again.

    Returns:
        True for a device owned by a hofmaetteli_telemetry config entry.

    """
    device = dr.async_get(hass).async_get(device_id)
    return device is not None and _is_own_config_entry(hass, device.config_entry_id)


@callback
def is_own_entity(hass: HomeAssistant, entity_id: str) -> bool:
    """
    Tell whether an entity belongs to this integration, directly or through its device.

    Returns:
        True for an entity of a hofmaetteli_telemetry config entry or device.

    """
    registry_entry = er.async_get(hass).async_get(entity_id)
    if registry_entry is None:
        return False
    if registry_entry.platform == DOMAIN or _is_own_config_entry(hass, registry_entry.config_entry_id):
        return True
    return registry_entry.device_id is not None and is_own_device(hass, registry_entry.device_id)


@callback
def entity_device_id(hass: HomeAssistant, entity_id: str) -> str | None:
    """
    Return the device an entity belongs to.

    Returns:
        The device ID, or None for an entity without a device or outside the entity registry.

    """
    registry_entry = er.async_get(hass).async_get(entity_id)
    return registry_entry.device_id if registry_entry else None


@callback
def group_by_device(hass: HomeAssistant, entity_ids: Iterable[str]) -> tuple[dict[str, list[str]], list[str]]:
    """
    Sort entities into the devices they belong to.

    Returns:
        The entities per device ID, and the entities without a device, each in the given order.

    """
    devices: dict[str, list[str]] = {}
    loose: list[str] = []
    for entity_id in dict.fromkeys(entity_ids):
        if (device_id := entity_device_id(hass, entity_id)) is not None:
            devices.setdefault(device_id, []).append(entity_id)
        else:
            loose.append(entity_id)
    return devices, loose


@callback
def device_entities(hass: HomeAssistant, device_id: str) -> list[er.RegistryEntry]:
    """
    Return the enabled entities of a device, sorted by entity ID.

    Returns:
        The entity registry entries.

    """
    return sorted(
        (
            registry_entry
            for registry_entry in er.async_entries_for_device(er.async_get(hass), device_id)
            if not registry_entry.disabled
        ),
        key=lambda registry_entry: registry_entry.entity_id,
    )


@callback
def device_name(hass: HomeAssistant, device_id: str) -> str:
    """
    Return the name the user sees for a device.

    Returns:
        The user's name for it, else the integration's, else the device ID.

    """
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        return device_id
    return device.name_by_user or device.name or device_id


@callback
def entity_name(hass: HomeAssistant, entity_id: str) -> str:
    """
    Return the name the user sees for an entity.

    Returns:
        The friendly name of its state, else its registry name, else the entity ID.

    """
    if (state := hass.states.get(entity_id)) is not None and state.attributes.get("friendly_name"):
        return state.name
    registry_entry = er.async_get(hass).async_get(entity_id)
    return (registry_entry.entity_name if registry_entry else "") or entity_id


@callback
def device_subentry_title(
    hass: HomeAssistant,
    device_id: str,
    entity_ids: Iterable[str],
    previous: str | None = None,
) -> str:
    """
    Title a device subentry with how many of the device's enabled entities it shares.

    Ticked entities that were disabled or removed since are not counted.

    Args:
        hass: The Home Assistant instance.
        device_id: The shared device.
        entity_ids: The entities the subentry shares.
        previous: The current title, kept when the device no longer exists.

    Returns:
        For example `Drucker Büro (5/8)`.

    """
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        return previous or device_id
    enabled = {registry_entry.entity_id for registry_entry in device_entities(hass, device_id)}
    return f"{device_name(hass, device_id)} ({len(enabled.intersection(entity_ids))}/{len(enabled)})"


@callback
def entity_subentry_unique_id(hass: HomeAssistant, entity_id: str) -> str:
    """
    Return the unique ID of an entity subentry, which survives a rename of the entity.

    Returns:
        The entity registry entry ID, or the entity ID for an entity outside the registry.

    """
    registry_entry = er.async_get(hass).async_get(entity_id)
    return registry_entry.id if registry_entry else entity_id


def subentry_entities(subentry: ConfigSubentry) -> list[str]:
    """
    Return the local entities a share subentry pushes.

    Returns:
        The entity IDs.

    """
    if subentry.subentry_type == SUBENTRY_DEVICE:
        return list(subentry.data[CONF_ENTITIES])
    return [subentry.data[CONF_ENTITY_ID]]


def taken_remote_ids(subentries: Iterable[ConfigSubentry], exclude: str | None = None) -> set[str]:
    """
    Collect the remote IDs the subentries publish under, mapped or not.

    Args:
        subentries: The share entry's subentries.
        exclude: The ID of the subentry being edited, whose own remote IDs are free to reuse.

    Returns:
        The effective remote entity IDs.

    """
    taken: set[str] = set()
    for subentry in subentries:
        if subentry.subentry_id == exclude:
            continue
        mapping = subentry.data.get(CONF_ENTITY_MAPPING, {})
        taken.update(mapping.get(entity_id, entity_id) for entity_id in subentry_entities(subentry))
    return taken


@callback
def device_subentry_data(
    hass: HomeAssistant,
    device_id: str,
    entity_ids: Iterable[str],
    entity_mapping: Mapping[str, str],
) -> ConfigSubentryData:
    """
    Describe a shared device as a subentry.

    Returns:
        The subentry, with the slice of the mapping that concerns its entities.

    """
    entity_ids = list(entity_ids)
    return ConfigSubentryData(
        subentry_type=SUBENTRY_DEVICE,
        unique_id=device_id,
        title=device_subentry_title(hass, device_id, entity_ids),
        data={
            CONF_DEVICE_ID: device_id,
            CONF_ENTITIES: entity_ids,
            CONF_ENTITY_MAPPING: {key: value for key, value in entity_mapping.items() if key in entity_ids},
        },
    )


@callback
def entity_subentry_data(hass: HomeAssistant, entity_id: str, entity_mapping: Mapping[str, str]) -> ConfigSubentryData:
    """
    Describe a shared entity without a device as a subentry.

    Returns:
        The subentry, with the entity's remote ID if it has one.

    """
    return ConfigSubentryData(
        subentry_type=SUBENTRY_ENTITY,
        unique_id=entity_subentry_unique_id(hass, entity_id),
        title=entity_name(hass, entity_id),
        data={
            CONF_ENTITY_ID: entity_id,
            CONF_ENTITY_MAPPING: {key: value for key, value in entity_mapping.items() if key == entity_id},
        },
    )


@callback
def build_subentries(
    hass: HomeAssistant,
    entity_ids: Iterable[str],
    entity_mapping: Mapping[str, str],
) -> list[ConfigSubentryData]:
    """
    Group a flat selection into one subentry per device and one per entity without a device.

    Entities outside the entity registry become entity subentries, so nothing selected is lost.

    Returns:
        The subentries, devices first.

    """
    devices, loose = group_by_device(hass, entity_ids)
    return [
        *(device_subentry_data(hass, device_id, entities, entity_mapping) for device_id, entities in devices.items()),
        *(entity_subentry_data(hass, entity_id, entity_mapping) for entity_id in loose),
    ]


def renamed_subentry_data(subentry: ConfigSubentry, old_entity_id: str, new_entity_id: str) -> dict[str, Any] | None:
    """
    Follow a renamed entity, keeping the remote ID it was published under.

    An unmapped entity gains a mapping to its old ID, so receivers do not see a new entity.

    Returns:
        The subentry's new data, or None if the subentry does not share the entity.

    """
    if old_entity_id not in subentry_entities(subentry):
        return None
    mapping = dict(subentry.data.get(CONF_ENTITY_MAPPING, {}))
    if (remote_entity_id := mapping.pop(old_entity_id, old_entity_id)) != new_entity_id:
        mapping[new_entity_id] = remote_entity_id
    data = {**subentry.data, CONF_ENTITY_MAPPING: mapping}
    if subentry.subentry_type == SUBENTRY_DEVICE:
        data[CONF_ENTITIES] = [
            new_entity_id if entity_id == old_entity_id else entity_id for entity_id in data[CONF_ENTITIES]
        ]
    else:
        data[CONF_ENTITY_ID] = new_entity_id
    return data


__all__ = [
    "build_subentries",
    "device_entities",
    "device_name",
    "device_subentry_data",
    "device_subentry_title",
    "entity_device_id",
    "entity_name",
    "entity_subentry_data",
    "entity_subentry_unique_id",
    "group_by_device",
    "is_own_device",
    "is_own_entity",
    "renamed_subentry_data",
    "subentry_entities",
    "taken_remote_ids",
]
