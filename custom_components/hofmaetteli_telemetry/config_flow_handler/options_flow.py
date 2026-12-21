"""Options flow for hofmaetteli_telemetry: change which remote entities a receive entry mirrors."""

from typing import Any

from custom_components.hofmaetteli_telemetry.const import CONF_ENTITIES
from homeassistant import config_entries

from .schemas import get_entities_schema


class HofmaetteliTelemetryOptionsFlow(config_entries.OptionsFlowWithReload):
    """
    Let the user change the mirrored entities after setup; the reload applies them.

    Only receive entries offer it; a share entry changes through its subentries.
    """

    async def async_step_init(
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
            step_id="init",
            data_schema=get_entities_schema(
                remote_entities,
                selected=self.config_entry.options.get(CONF_ENTITIES, []),
            ),
        )


__all__ = ["HofmaetteliTelemetryOptionsFlow"]
