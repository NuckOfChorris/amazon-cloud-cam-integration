"""Repairs of the Cloud Cam integration: the restart after a first install."""

from __future__ import annotations

import probatio

from homeassistant.components.repairs import RepairsFlow, RepairsFlowResult
from homeassistant.core import HomeAssistant

from .restart import async_restart_home_assistant


class RestartRequiredFlow(RepairsFlow):
    """Restart Home Assistant when the owner says so."""

    async def async_step_init(
        self, user_input: dict[str, str] | None = None
    ) -> RepairsFlowResult:
        """Start with the question."""
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, str] | None = None
    ) -> RepairsFlowResult:
        """Ask, and restart on yes."""
        if user_input is not None:
            await async_restart_home_assistant(self.hass)
            return self.async_create_entry(data={})
        return self.async_show_form(step_id="confirm", data_schema=probatio.Schema({}))


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, str | int | float | None] | None,
) -> RepairsFlow:
    """Make the flow for the one repair this integration raises."""
    return RestartRequiredFlow()
