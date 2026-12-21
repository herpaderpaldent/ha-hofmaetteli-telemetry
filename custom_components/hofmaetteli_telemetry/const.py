"""Constants for hofmaetteli_telemetry."""

from logging import Logger, getLogger

LOGGER: Logger = getLogger(__package__)

DOMAIN = "hofmaetteli_telemetry"
ATTRIBUTION = "Data provided by a Hofmätteli Telemetry server"

# Entry data key: whether this entry receives entities from the server or shares local ones to it.
CONF_MODE = "mode"
MODE_RECEIVE = "receive"
MODE_SHARE = "share"

# Receive entry options: the remote entity IDs to mirror. Device subentry data: the local entity IDs to push.
CONF_ENTITIES = "entities"

# Share subentry data: local entity ID -> the entity ID it is published under, for entities that differ.
CONF_ENTITY_MAPPING = "entity_mapping"

# Share setup form key: the devices picked to share, before their entities are ticked.
CONF_DEVICE_IDS = "device_ids"

# Subentry types of a share entry: one per shared device, one per shared entity that has no device.
SUBENTRY_DEVICE = "device"
SUBENTRY_ENTITY = "entity"

# Remote attributes that become entity properties instead of extra state attributes.
MAPPED_ATTRIBUTES = frozenset(
    {
        "device_class",
        "friendly_name",
        "icon",
        "state_class",
        "unit_of_measurement",
    },
)
