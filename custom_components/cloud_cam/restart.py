"""Noticing that Home Assistant has to be restarted before cameras are found.

Home Assistant makes its list of network services to look for once, when it
starts. An integration installed since then can be set up by hand at once,
but its cameras are not discovered, and a camera whose address changes is not
followed, until the next start. HACS asks for a restart after an update and
not after a first install; this fills that gap.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN, ISSUE_RESTART_REQUIRED, ZEROCONF_TYPE


def discovery_ready(hass: HomeAssistant) -> bool | None:
    """Say whether Home Assistant is looking for cameras on the network.

    None when that cannot be told. The list is kept by the zeroconf
    integration and is not a published interface, so anything unexpected
    there counts as "cannot be told" and nobody is asked to restart.
    """
    try:
        from homeassistant.components.zeroconf.const import (  # noqa: PLC0415
            DATA_DISCOVERY,
        )

        discovery = hass.data.get(DATA_DISCOVERY)
        if discovery is None:
            return None
        return ZEROCONF_TYPE in discovery.zeroconf_types
    except Exception:  # noqa: BLE001
        return None


@callback
def async_check_restart(hass: HomeAssistant) -> bool:
    """Raise the repair that asks for a restart, or clear it; True when one is needed."""
    if discovery_ready(hass) is False:
        # Not persistent: the restart it asks for is what makes it go away.
        ir.async_create_issue(
            hass,
            DOMAIN,
            ISSUE_RESTART_REQUIRED,
            is_fixable=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_RESTART_REQUIRED,
        )
        return True
    ir.async_delete_issue(hass, DOMAIN, ISSUE_RESTART_REQUIRED)
    return False


async def async_restart_home_assistant(hass: HomeAssistant) -> None:
    """Ask Home Assistant to restart, without waiting for it."""
    from homeassistant.components.homeassistant import (  # noqa: PLC0415
        DOMAIN as HASS_DOMAIN,
        SERVICE_HOMEASSISTANT_RESTART,
    )

    await hass.services.async_call(HASS_DOMAIN, SERVICE_HOMEASSISTANT_RESTART)
