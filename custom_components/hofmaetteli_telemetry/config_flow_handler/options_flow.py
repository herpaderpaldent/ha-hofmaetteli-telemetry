"""Options flow for hofmaetteli_telemetry: change which entities are mirrored or shared, and their remote IDs."""

from typing import Any

from custom_components.hofmaetteli_telemetry.const import (
    CONF_ENTITIES,
    CONF_ENTITY_MAPPING,
    CONF_MODE,
    MODE_RECEIVE,
    MODE_SHARE,
)
from homeassistant import config_entries

from .schemas import get_entities_schema, get_entity_mapping_schema, get_local_entities_schema
from .validators import validate_entity_mapping


class HofmaetteliTelemetryOptionsFlow(config_entries.OptionsFlowWithReload):
    """Let the user change the entity selection and remote IDs after setup; the reload applies them."""

    def __init__(self) -> None:
        """Keep the shared selection between the share steps."""
        super().__init__()
        self._shared_entities: list[str] = []

    async def async_step_init(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """
        Route to the selection that matches the entry's mode.

        Returns:
            The receive or share selection step.

        """
        if self.config_entry.data.get(CONF_MODE, MODE_RECEIVE) == MODE_SHARE:
            return await self.async_step_share()
        return await self.async_step_receive()

    async def async_step_receive(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """
        Show the remote entities, offering what the server reported on the last poll.

        Returns:
            The form, or the stored options.

        """
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        coordinator = self.config_entry.runtime_data.coordinator
        remote_entities = (coordinator.data or {}).values() if coordinator else ()

        return self.async_show_form(
            step_id="receive",
            data_schema=get_entities_schema(
                remote_entities,
                selected=self.config_entry.options.get(CONF_ENTITIES, []),
            ),
        )

    async def async_step_share(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """
        Show the local entity picker with the current selection.

        Returns:
            The form, or the remote ID step.

        """
        if user_input is not None:
            self._shared_entities = user_input[CONF_ENTITIES]
            return await self.async_step_share_remote_ids()

        return self.async_show_form(
            step_id="share",
            data_schema=get_local_entities_schema(self.config_entry.options.get(CONF_ENTITIES, [])),
        )

    async def async_step_share_remote_ids(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """
        Show the remote IDs of the selected entities; deselected entities lose theirs.

        Returns:
            The form, or the stored options.

        """
        errors: dict[str, str] = {}

        if user_input is not None:
            entity_mapping, errors = validate_entity_mapping(self._shared_entities, user_input)
            if not errors:
                return self.async_create_entry(
                    title="",
                    data={CONF_ENTITIES: self._shared_entities, CONF_ENTITY_MAPPING: entity_mapping},
                )

        return self.async_show_form(
            step_id="share_remote_ids",
            data_schema=get_entity_mapping_schema(
                self._shared_entities,
                user_input or self.config_entry.options.get(CONF_ENTITY_MAPPING, {}),
            ),
            errors=errors,
        )


__all__ = ["HofmaetteliTelemetryOptionsFlow"]
