"""Config flow for the Cloud Cam integration."""

from __future__ import annotations

from collections.abc import Mapping
from ipaddress import IPv4Address
from typing import Any

import probatio

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
)
from homeassistant.core import callback
from homeassistant.helpers.httpx_client import get_async_client
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .api import (
    CAMERA_ID_RE,
    CloudCamAuthError,
    CloudCamClient,
    CloudCamError,
    CloudCamInfo,
)
from .const import (
    CONF_RTSP_PORT,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LOGGER,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)

# TXT key of the discovery announcement that holds the camera's id.
ZEROCONF_ID = "id"

LOGIN_FIELDS = {
    probatio.Required(CONF_USERNAME): TextSelector(
        TextSelectorConfig(autocomplete="username")
    ),
    probatio.Required(probatio.Secret(CONF_PASSWORD)): TextSelector(
        TextSelectorConfig(
            type=TextSelectorType.PASSWORD, autocomplete="current-password"
        )
    ),
}
LOGIN_SCHEMA = probatio.Schema(LOGIN_FIELDS)
CONNECTION_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): TextSelector(),
        probatio.Required(CONF_PORT, default=DEFAULT_PORT): probatio.Port(),
        **LOGIN_FIELDS,
    }
)
OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Required(
            CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL
        ): probatio.All(
            probatio.Coerce(int),
            probatio.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
        ),
    }
)


class CloudCamConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a camera, or change how one is reached."""

    VERSION = 1

    _discovered: dict[str, Any]
    _discovered_name: str

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> CloudCamOptionsFlow:
        """Return the options flow."""
        return CloudCamOptionsFlow()

    async def _async_probe(
        self, data: Mapping[str, Any], expected_id: str | None = None
    ) -> tuple[CloudCamInfo | None, dict[str, str]]:
        """Log in to the camera; return what it is, or the error to show."""
        client = CloudCamClient(
            get_async_client(self.hass),
            data[CONF_HOST],
            data[CONF_PORT],
            data[CONF_USERNAME],
            data[CONF_PASSWORD],
        )
        try:
            info = await client.get_info()
        except CloudCamAuthError:
            return None, {"base": "invalid_auth"}
        except CloudCamError:
            return None, {"base": "cannot_connect"}
        except Exception:  # noqa: BLE001
            LOGGER.exception("Unexpected error while checking the camera")
            return None, {"base": "unknown"}
        if expected_id is not None and info.id != expected_id:
            return None, {"base": "wrong_device"}
        return info, {}

    @callback
    def _async_create(
        self, info: CloudCamInfo, data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Create the entry for a camera that accepted the login."""
        return self.async_create_entry(
            title=info.name,
            data={
                CONF_HOST: data[CONF_HOST],
                CONF_PORT: data[CONF_PORT],
                CONF_USERNAME: data[CONF_USERNAME],
                CONF_PASSWORD: data[CONF_PASSWORD],
                CONF_RTSP_PORT: info.rtsp_port,
            },
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a camera by its address."""
        errors: dict[str, str] = {}
        if user_input is not None:
            info, errors = await self._async_probe(user_input)
            if info is not None:
                await self.async_set_unique_id(info.id, raise_on_progress=False)
                self._abort_if_unique_id_configured()
                return self._async_create(info, user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                CONNECTION_SCHEMA, user_input
            ),
            errors=errors,
        )

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Handle a camera that announced itself on the network."""
        camera_id = discovery_info.properties.get(ZEROCONF_ID)
        host = next(
            (
                str(address)
                for address in discovery_info.ip_addresses
                if isinstance(address, IPv4Address)
            ),
            None,
        )
        port = discovery_info.port
        if (
            not isinstance(camera_id, str)
            or not CAMERA_ID_RE.fullmatch(camera_id)
            or host is None
            or port is None
        ):
            return self.async_abort(reason="invalid_discovery_info")

        await self.async_set_unique_id(camera_id)
        # A known camera at a new address: store the address and reload.
        self._abort_if_unique_id_configured(
            updates={CONF_HOST: host, CONF_PORT: port}
        )

        self._discovered = {CONF_HOST: host, CONF_PORT: port}
        self._discovered_name = discovery_info.name.removesuffix(
            f".{discovery_info.type}"
        )
        self.context["title_placeholders"] = {"name": self._discovered_name}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the login of a discovered camera."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**self._discovered, **user_input}
            info, errors = await self._async_probe(data, self.unique_id)
            if info is not None:
                return self._async_create(info, data)
        return self.async_show_form(
            step_id="zeroconf_confirm",
            data_schema=self.add_suggested_values_to_schema(LOGIN_SCHEMA, user_input),
            errors=errors,
            description_placeholders={"name": self._discovered_name},
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle a login the camera no longer accepts."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the user name and password again."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            info, errors = await self._async_probe(
                {**entry.data, **user_input}, entry.unique_id
            )
            if info is not None:
                return self.async_update_reload_and_abort(
                    entry, data_updates=user_input
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=self.add_suggested_values_to_schema(
                LOGIN_SCHEMA,
                user_input or {CONF_USERNAME: entry.data[CONF_USERNAME]},
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address or the login of a camera."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            info, errors = await self._async_probe(user_input, entry.unique_id)
            if info is not None:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={**user_input, CONF_RTSP_PORT: info.rtsp_port},
                )
        # The stored password is not sent back to the form.
        suggested = user_input or {
            key: entry.data[key] for key in (CONF_HOST, CONF_PORT, CONF_USERNAME)
        }
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                CONNECTION_SCHEMA, suggested
            ),
            errors=errors,
            description_placeholders={"name": entry.title},
        )


class CloudCamOptionsFlow(OptionsFlowWithReload):
    """Change the polling interval; the entry reloads when it changes."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the polling interval."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, self.config_entry.options
            ),
        )
