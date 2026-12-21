"""probatio schemas for choosing what a share entry shares: devices, their entities, and loose entities."""

from collections.abc import Iterable

import probatio

from custom_components.hofmaetteli_telemetry.const import CONF_DEVICE_IDS, CONF_ENTITIES
from custom_components.hofmaetteli_telemetry.utils.share_selection import device_entities, device_name
from homeassistant.const import CONF_DEVICE_ID, CONF_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector


def get_share_devices_schema() -> probatio.Schema:
    """
    Build the first share selection: devices, and entities picked one by one.

    Returns:
        The probatio schema for the device and entity pickers.

    """
    return probatio.Schema(
        {
            probatio.Optional(CONF_DEVICE_IDS, default=[]): selector.DeviceSelector(
                selector.DeviceSelectorConfig(multiple=True),
            ),
            probatio.Optional(CONF_ENTITIES, default=[]): selector.EntitySelector(
                selector.EntitySelectorConfig(multiple=True),
            ),
        },
    )


def get_device_entities_schema(
    hass: HomeAssistant,
    device_ids: Iterable[str],
    selected: Iterable[str],
) -> probatio.Schema:
    """
    Build one checkbox list of the enabled entities of the given devices.

    A ticked entity the device no longer offers stays in the list, so the user can see and untick it.

    Args:
        hass: The Home Assistant instance.
        device_ids: The devices whose entities to offer.
        selected: The entity IDs ticked when the form opens.

    Returns:
        The probatio schema for the entity checkboxes.

    """
    options = [
        selector.SelectOptionDict(
            value=registry_entry.entity_id,
            label=f"{device_name(hass, device_id)} › {registry_entry.entity_name or registry_entry.entity_id} "
            f"({registry_entry.entity_id})",
        )
        for device_id in device_ids
        for registry_entry in device_entities(hass, device_id)
    ]
    selected = list(selected)
    offered = {option["value"] for option in options}
    options.extend(
        selector.SelectOptionDict(value=entity_id, label=entity_id)
        for entity_id in selected
        if entity_id not in offered
    )
    return probatio.Schema(
        {
            probatio.Required(CONF_ENTITIES, default=list(selected)): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=options,
                    multiple=True,
                    mode=selector.SelectSelectorMode.LIST,
                ),
            ),
        },
    )


def get_share_device_schema() -> probatio.Schema:
    """
    Build the picker of the one device a device subentry shares.

    Returns:
        The probatio schema for the device picker.

    """
    return probatio.Schema({probatio.Required(CONF_DEVICE_ID): selector.DeviceSelector()})


def get_share_entity_schema(exclude: Iterable[str]) -> probatio.Schema:
    """
    Build the picker of the one entity an entity subentry shares.

    Args:
        exclude: The entities already shared, which the picker hides.

    Returns:
        The probatio schema for the entity picker.

    """
    return probatio.Schema(
        {
            probatio.Required(CONF_ENTITY_ID): selector.EntitySelector(
                selector.EntitySelectorConfig(exclude_entities=sorted(exclude)),
            ),
        },
    )


__all__ = [
    "get_device_entities_schema",
    "get_share_device_schema",
    "get_share_devices_schema",
    "get_share_entity_schema",
]
