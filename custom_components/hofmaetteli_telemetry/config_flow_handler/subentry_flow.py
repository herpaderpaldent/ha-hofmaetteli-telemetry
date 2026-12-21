"""
Subentry flows of a share entry: add or change one shared device, or one shared entity without a device.

Adding, changing or removing a subentry fires the share entry's update listener, which reloads it;
these flows therefore only store, and never reload themselves.
"""

from typing import Any

from custom_components.hofmaetteli_telemetry.const import CONF_ENTITIES, CONF_ENTITY_MAPPING
from custom_components.hofmaetteli_telemetry.utils.share_selection import (
    device_entities,
    device_subentry_title,
    entity_device_id,
    entity_name,
    entity_subentry_unique_id,
    is_own_device,
    is_own_entity,
    subentry_entities,
    taken_remote_ids,
)
from homeassistant import config_entries
from homeassistant.const import CONF_DEVICE_ID, CONF_ENTITY_ID

from .schemas import (
    get_device_entities_schema,
    get_entity_mapping_schema,
    get_share_device_schema,
    get_share_entity_schema,
)
from .validators import validate_entity_mapping


class HofmaetteliTelemetrySubentryFlow(config_entries.ConfigSubentryFlow):
    """The remote ID step both subentry types end with."""

    def __init__(self) -> None:
        """Keep the selection between the steps."""
        self._entity_ids: list[str] = []
        self._entity_mapping: dict[str, str] = {}

    def _is_reconfigure(self) -> bool:
        return self.source == config_entries.SOURCE_RECONFIGURE

    def _own_subentry_id(self) -> str | None:
        return self._reconfigure_subentry_id if self._is_reconfigure() else None

    def _async_finish(self, data: dict[str, Any], title: str, unique_id: str) -> config_entries.SubentryFlowResult:
        """
        Store the subentry, new or reconfigured.

        Returns:
            The created subentry, or the abort that follows the update.

        """
        if self._is_reconfigure():
            return self.async_update_and_abort(
                self._get_entry(),
                self._get_reconfigure_subentry(),
                title=title,
                data=data,
            )
        return self.async_create_entry(title=title, data=data, unique_id=unique_id)

    def _async_data(self, entity_mapping: dict[str, str]) -> tuple[dict[str, Any], str, str]:
        """
        Build what the subentry stores.

        Returns:
            The data, the title and the unique ID.

        """
        raise NotImplementedError

    async def async_step_remote_ids(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.SubentryFlowResult:
        """
        Optionally publish the entities under other IDs, unique across the whole share entry.

        Returns:
            The form, or the stored subentry.

        """
        errors: dict[str, str] = {}

        if user_input is not None:
            entity_mapping, errors = validate_entity_mapping(
                self._entity_ids,
                user_input,
                taken=taken_remote_ids(self._get_entry().subentries.values(), exclude=self._own_subentry_id()),
            )
            if not errors:
                return self._async_finish(*self._async_data(entity_mapping))

        return self.async_show_form(
            step_id="remote_ids",
            data_schema=get_entity_mapping_schema(self._entity_ids, user_input or self._entity_mapping),
            errors=errors,
        )


class HofmaetteliTelemetryDeviceSubentryFlow(HofmaetteliTelemetrySubentryFlow):
    """Share one device: pick it, tick its entities, then their remote IDs."""

    def __init__(self) -> None:
        """Keep the device between the steps."""
        super().__init__()
        self._device_id = ""

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.SubentryFlowResult:
        """
        Pick the device; one already shared, or one of this integration, is refused here.

        Its entities start ticked unless they are diagnostic, configuration, or shared by another subentry.

        Returns:
            The form, or the entity step.

        """
        subentries = self._get_entry().subentries.values()
        errors: dict[str, str] = {}

        if user_input is not None:
            device_id = user_input[CONF_DEVICE_ID]
            if any(subentry.unique_id == device_id for subentry in subentries):
                errors[CONF_DEVICE_ID] = "device_already_shared"
            elif is_own_device(self.hass, device_id):
                errors[CONF_DEVICE_ID] = "own_device"
            else:
                shared = {entity_id for subentry in subentries for entity_id in subentry_entities(subentry)}
                self._device_id = device_id
                self._entity_ids = [
                    registry_entry.entity_id
                    for registry_entry in device_entities(self.hass, device_id)
                    if registry_entry.entity_category is None and registry_entry.entity_id not in shared
                ]
                return await self.async_step_entities()

        return self.async_show_form(step_id="user", data_schema=get_share_device_schema(), errors=errors)

    async def async_step_reconfigure(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.SubentryFlowResult:
        """
        Start from the stored selection and remote IDs.

        Returns:
            The entity step.

        """
        subentry = self._get_reconfigure_subentry()
        self._device_id = subentry.data[CONF_DEVICE_ID]
        self._entity_ids = subentry_entities(subentry)
        self._entity_mapping = dict(subentry.data[CONF_ENTITY_MAPPING])
        return await self.async_step_entities()

    async def async_step_entities(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.SubentryFlowResult:
        """
        Tick the device's entities to share.

        Returns:
            The form, or the remote ID step.

        """
        errors: dict[str, str] = {}

        if user_input is not None:
            if user_input[CONF_ENTITIES]:
                self._entity_ids = list(user_input[CONF_ENTITIES])
                return await self.async_step_remote_ids()
            errors["base"] = "nothing_selected"

        return self.async_show_form(
            step_id="entities",
            data_schema=get_device_entities_schema(self.hass, [self._device_id], self._entity_ids),
            errors=errors,
        )

    def _async_data(self, entity_mapping: dict[str, str]) -> tuple[dict[str, Any], str, str]:
        data = {
            CONF_DEVICE_ID: self._device_id,
            CONF_ENTITIES: self._entity_ids,
            CONF_ENTITY_MAPPING: entity_mapping,
        }
        previous = self._get_reconfigure_subentry().title if self._is_reconfigure() else None
        title = device_subentry_title(self.hass, self._device_id, self._entity_ids, previous)
        return data, title, self._device_id


class HofmaetteliTelemetryEntitySubentryFlow(HofmaetteliTelemetrySubentryFlow):
    """Share one entity that has no device: pick it, then its remote ID."""

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.SubentryFlowResult:
        """
        Pick the entity; one that belongs to a device is shared through that device instead.

        Returns:
            The form, or the remote ID step.

        """
        entry = self._get_entry()
        shared = {entity_id for subentry in entry.subentries.values() for entity_id in subentry_entities(subentry)}
        errors: dict[str, str] = {}

        if user_input is not None:
            entity_id = user_input[CONF_ENTITY_ID]
            if entity_id in shared:
                errors[CONF_ENTITY_ID] = "entity_already_shared"
            elif is_own_entity(self.hass, entity_id):
                errors[CONF_ENTITY_ID] = "own_device"
            elif entity_device_id(self.hass, entity_id) is not None:
                errors[CONF_ENTITY_ID] = "entity_has_device"
            else:
                self._entity_ids = [entity_id]
                return await self.async_step_remote_ids()

        return self.async_show_form(step_id="user", data_schema=get_share_entity_schema(shared), errors=errors)

    async def async_step_reconfigure(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.SubentryFlowResult:
        """
        Change the remote ID of the shared entity.

        Returns:
            The remote ID step.

        """
        subentry = self._get_reconfigure_subentry()
        self._entity_ids = subentry_entities(subentry)
        self._entity_mapping = dict(subentry.data[CONF_ENTITY_MAPPING])
        return await self.async_step_remote_ids()

    def _async_data(self, entity_mapping: dict[str, str]) -> tuple[dict[str, Any], str, str]:
        entity_id = self._entity_ids[0]
        data = {CONF_ENTITY_ID: entity_id, CONF_ENTITY_MAPPING: entity_mapping}
        return data, entity_name(self.hass, entity_id), entity_subentry_unique_id(self.hass, entity_id)


__all__ = ["HofmaetteliTelemetryDeviceSubentryFlow", "HofmaetteliTelemetryEntitySubentryFlow"]
