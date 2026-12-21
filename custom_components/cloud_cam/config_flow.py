"""Config flow for the Cloud Cam integration."""

from __future__ import annotations

import asyncio
from http import HTTPStatus
from collections.abc import Mapping
from ipaddress import IPv4Address
import secrets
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
from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.httpx_client import get_async_client
from homeassistant.helpers.selector import (
    FileSelector,
    FileSelectorConfig,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .restart import async_check_restart, async_restart_home_assistant
from .zones import zones_editor_path
from .api import (
    format_zone,
    parse_zone,
    WIFI_PASSWORD_MAX,
    CloudCamResponseError,
    CloudCamWifi,
    WIFI_PASSWORD_MIN,
    WIFI_RESULT_REMOVED,
    WIFI_RESULT_STORED,
    WIFI_SSID_MAX_BYTES,
    wpa2_key,
    CAMERA_ID_RE,
    CloudCamAlreadyClaimed,
    CloudCamAuthError,
    CloudCamClaimWindowClosed,
    CloudCamClient,
    CloudCamError,
    CloudCamInfo,
    async_claim,
    async_get_claim_state,
)
from .firmware import (
    FIRMWARE_SUFFIX,
    SIGNAL_FIRMWARE_STORED,
    FirmwareFileError,
    StoredFirmware,
    firmware_path,
    store,
)
from .const import (
    API_WITH_UPDATE,
    API_WITH_WIFI,
    API_WITH_ZONES,
    CONF_MOTION_INTERVAL,
    CONF_PROBLEM_TEMPERATURE,
    CONF_PROBLEM_TMP_USED,
    CONF_SET_CLOCK,
    CONF_SIREN_DURATION,
    DEFAULT_MOTION_INTERVAL,
    DEFAULT_PROBLEM_TEMPERATURE,
    DEFAULT_PROBLEM_TMP_USED,
    DEFAULT_SET_CLOCK,
    DEFAULT_SIREN_DURATION,
    MAX_MOTION_INTERVAL,
    MAX_PROBLEM_TEMPERATURE,
    MAX_PROBLEM_TMP_USED,
    MAX_SIREN_DURATION,
    MIN_MOTION_INTERVAL,
    MIN_PROBLEM_TEMPERATURE,
    MIN_PROBLEM_TMP_USED,
    MIN_SIREN_DURATION,
    WIFI_RESULT_INTERVAL,
    WIFI_RESULT_TIMEOUT,
    CLAIM_PASSWORD_BYTES,
    CLAIM_SETTLE_INTERVAL,
    CLAIM_SETTLE_TIMEOUT,
    CLAIM_USERNAME,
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
# TXT key that is "0" while the camera has no login and waits to be claimed.
ZEROCONF_CLAIMED = "claimed"
ZEROCONF_UNCLAIMED_VALUE = "0"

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
# The steps of the options dialog, in the order of its menu, each with the
# version of the camera's control service it needs.
OPTIONS_MENU = {
    "settings": 0,
    "motion_zones": API_WITH_ZONES,
    "firmware": API_WITH_UPDATE,
    "wifi": API_WITH_WIFI,
    "wifi_remove": API_WITH_WIFI,
}
# The fields of the zones dialog: one zone each, as many as there are texts
# for (the camera says how many it takes; it is not offered more).
ZONE_FIELDS = ("zone_1", "zone_2", "zone_3", "zone_4")
CONF_WIFI_SSID = "wifi_ssid"
CONF_WIFI_PASSWORD = "wifi_password"
WIFI_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_WIFI_SSID): TextSelector(),
        probatio.Required(probatio.Secret(CONF_WIFI_PASSWORD)): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)
# What stands for "none" in a sentence of a dialog.
NOTHING = "-"
CONF_FIRMWARE_FILE = "firmware_file"
FIRMWARE_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_FIRMWARE_FILE): FileSelector(
            FileSelectorConfig(accept=FIRMWARE_SUFFIX)
        ),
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
        probatio.Required(
            CONF_MOTION_INTERVAL, default=DEFAULT_MOTION_INTERVAL
        ): probatio.All(
            probatio.Coerce(int),
            probatio.Range(min=MIN_MOTION_INTERVAL, max=MAX_MOTION_INTERVAL),
        ),
        probatio.Required(
            CONF_SIREN_DURATION, default=DEFAULT_SIREN_DURATION
        ): probatio.All(
            probatio.Coerce(int),
            probatio.Range(min=MIN_SIREN_DURATION, max=MAX_SIREN_DURATION),
        ),
        probatio.Required(CONF_SET_CLOCK, default=DEFAULT_SET_CLOCK): bool,
        probatio.Required(
            CONF_PROBLEM_TEMPERATURE, default=DEFAULT_PROBLEM_TEMPERATURE
        ): probatio.All(
            probatio.Coerce(int),
            probatio.Range(min=MIN_PROBLEM_TEMPERATURE, max=MAX_PROBLEM_TEMPERATURE),
        ),
        probatio.Required(
            CONF_PROBLEM_TMP_USED, default=DEFAULT_PROBLEM_TMP_USED
        ): probatio.All(
            probatio.Coerce(int),
            probatio.Range(min=MIN_PROBLEM_TMP_USED, max=MAX_PROBLEM_TMP_USED),
        ),
    }
)


class CloudCamConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a camera, or change how one is reached."""

    VERSION = 1

    _discovered: dict[str, Any]
    _restart_offered: bool = False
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

    async def _async_is_unclaimed(self, host: str, port: int) -> bool:
        """Ask the camera whether it is waiting to be given a login."""
        try:
            state = await async_get_claim_state(get_async_client(self.hass), host, port)
        except CloudCamError:
            return False
        return state.unclaimed

    async def _async_claim(
        self, host: str, port: int, expected_id: str | None
    ) -> tuple[CloudCamInfo | None, dict[str, Any], dict[str, str]]:
        """Give the camera a login made here; return what it is and the login."""
        login = {
            CONF_USERNAME: CLAIM_USERNAME,
            CONF_PASSWORD: secrets.token_urlsafe(CLAIM_PASSWORD_BYTES),
        }
        data = {CONF_HOST: host, CONF_PORT: port, **login}
        try:
            await async_claim(
                get_async_client(self.hass),
                host,
                port,
                login[CONF_USERNAME],
                login[CONF_PASSWORD],
            )
        except CloudCamClaimWindowClosed:
            return None, data, {"base": "press_button"}
        except CloudCamAlreadyClaimed:
            return None, data, {"base": "already_claimed"}
        except CloudCamError:
            return None, data, {"base": "cannot_connect"}
        # The camera starts its services again with the new login; wait for that.
        errors: dict[str, str] = {"base": "claim_failed"}
        info: CloudCamInfo | None = None
        async with asyncio.timeout(CLAIM_SETTLE_TIMEOUT + CLAIM_SETTLE_INTERVAL):
            for _ in range(int(CLAIM_SETTLE_TIMEOUT / CLAIM_SETTLE_INTERVAL)):
                await asyncio.sleep(CLAIM_SETTLE_INTERVAL)
                info, errors = await self._async_probe(data, expected_id)
                if info is not None or errors.get("base") == "wrong_device":
                    break
        if info is None and errors.get("base") != "wrong_device":
            errors = {"base": "claim_failed"}
        return info, data, errors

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
        if user_input is None and not self._restart_offered:
            self._restart_offered = True
            if async_check_restart(self.hass):
                # Installed since Home Assistant started: nothing is being
                # discovered yet. Offer the restart before the address form.
                return await self.async_step_restart_needed()
        if user_input is not None:
            info, errors = await self._async_probe(user_input)
            if info is not None:
                await self.async_set_unique_id(info.id, raise_on_progress=False)
                self._abort_if_unique_id_configured()
                return self._async_create(info, user_input)
            if errors.get("base") == "invalid_auth" and await self._async_is_unclaimed(
                user_input[CONF_HOST], user_input[CONF_PORT]
            ):
                # No login can be right: the camera has none. Offer to claim it.
                self._discovered = {
                    CONF_HOST: user_input[CONF_HOST],
                    CONF_PORT: user_input[CONF_PORT],
                }
                self._discovered_name = user_input[CONF_HOST]
                return await self.async_step_claim()
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                CONNECTION_SCHEMA, user_input
            ),
            errors=errors,
        )

    async def async_step_restart_needed(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Offer a restart of Home Assistant, or going on by hand."""
        return self.async_show_menu(
            step_id="restart_needed", menu_options=["restart_now", "user"]
        )

    async def async_step_restart_now(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Restart Home Assistant; the cameras are discovered after it."""
        await async_restart_home_assistant(self.hass)
        return self.async_abort(reason="restarting")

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
        if discovery_info.properties.get(ZEROCONF_CLAIMED) == ZEROCONF_UNCLAIMED_VALUE:
            return await self.async_step_claim()
        return await self.async_step_zeroconf_confirm()

    async def async_step_claim(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Give a camera that has no login one made by Home Assistant."""
        errors: dict[str, str] = {}
        host, port = self._discovered[CONF_HOST], self._discovered[CONF_PORT]
        if user_input is not None:
            info, data, errors = await self._async_claim(host, port, self.unique_id)
            if info is not None:
                if self.unique_id is None:
                    await self.async_set_unique_id(info.id, raise_on_progress=False)
                    self._abort_if_unique_id_configured()
                return self._async_create(info, data)
            if errors.get("base") == "already_claimed":
                # Somebody gave it a login in the meantime: ask for that one.
                if self.unique_id is None:
                    return await self.async_step_user()
                return await self.async_step_zeroconf_confirm()
        return self.async_show_form(
            step_id="claim",
            data_schema=probatio.Schema({}),
            errors=errors,
            description_placeholders={"name": self._discovered_name},
        )

    async def async_step_zeroconf_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the login of a discovered camera."""
        errors: dict[str, str] = {}
        host, port = self._discovered[CONF_HOST], self._discovered[CONF_PORT]
        if user_input is not None:
            data = {**self._discovered, **user_input}
            info, errors = await self._async_probe(data, self.unique_id)
            if info is not None:
                return self._async_create(info, data)
        # The camera may have been reset since it was discovered (or since this
        # form was shown): then it has no login to ask for, and is claimed instead.
        if (
            user_input is None or errors.get("base") == "invalid_auth"
        ) and await self._async_is_unclaimed(host, port):
            return await self.async_step_claim()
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
        if user_input is None and await self._async_is_unclaimed(
            entry.data[CONF_HOST], entry.data[CONF_PORT]
        ):
            # The camera was reset with its button: it has no login to ask for.
            return await self.async_step_reauth_claim()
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

    async def async_step_reauth_claim(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Give a camera that was reset a new login."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            info, data, errors = await self._async_claim(
                entry.data[CONF_HOST], entry.data[CONF_PORT], entry.unique_id
            )
            if info is not None:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_USERNAME: data[CONF_USERNAME],
                        CONF_PASSWORD: data[CONF_PASSWORD],
                    },
                )
            if errors.get("base") == "already_claimed":
                return await self.async_step_reauth_confirm({})
        return self.async_show_form(
            step_id="reauth_claim",
            data_schema=probatio.Schema({}),
            errors=errors,
            description_placeholders={"name": entry.title},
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


def _store_uploaded_firmware(hass: HomeAssistant, file_id: str) -> StoredFirmware:
    """Keep an uploaded update file for the cameras. Blocking."""
    with process_uploaded_file(hass, file_id) as path:
        return store(path, firmware_path(hass))


class CloudCamOptionsFlow(OptionsFlowWithReload):
    """The camera's options: the polling interval, and a firmware file.

    The entry reloads when the polling interval changes.
    """

    def _client(self) -> CloudCamClient | None:
        """Return the camera's client, or None while the entry is not set up."""
        coordinator = getattr(self.config_entry, "runtime_data", None)
        return None if coordinator is None else coordinator.client

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask what to do: what the camera's firmware can do is on offer."""
        coordinator = getattr(self.config_entry, "runtime_data", None)
        api = 0 if coordinator is None else coordinator.info.api
        return self.async_show_menu(
            step_id="init",
            menu_options=[step for step, needs in OPTIONS_MENU.items() if api >= needs],
        )

    async def _async_wifi_or_none(self, client: CloudCamClient) -> CloudCamWifi | None:
        """Read the camera's Wi-Fi state, or None when it does not answer."""
        try:
            return await client.get_wifi()
        except CloudCamError:
            return None

    async def _async_wifi_result(self, client: CloudCamClient, seq: int) -> str | None:
        """Wait for the camera to deal with a Wi-Fi request; return what it says.

        None when it did not say in time. A camera that is reached over Wi-Fi
        may be out of reach for a moment right after a change: that is not an
        error, so a failed look is simply followed by the next.
        """
        for _ in range(int(WIFI_RESULT_TIMEOUT / WIFI_RESULT_INTERVAL)):
            await asyncio.sleep(WIFI_RESULT_INTERVAL)
            try:
                wifi = await client.get_wifi()
            except CloudCamError:
                continue
            if wifi.seq != seq:
                return wifi.result
        return None

    async def async_step_wifi(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Give the camera another Wi-Fi network, beside those it has."""
        client = self._client()
        if client is None:
            return self.async_abort(reason="not_loaded")
        errors: dict[str, str] = {}
        detail = NOTHING
        wifi_before = await self._async_wifi_or_none(client)
        if wifi_before is None:
            return self.async_abort(reason="cannot_connect")
        wifi = wifi_before
        try:
            if user_input is not None:
                ssid = user_input[CONF_WIFI_SSID]
                password = user_input[CONF_WIFI_PASSWORD]
                if not 0 < len(ssid.encode()) <= WIFI_SSID_MAX_BYTES:
                    errors[CONF_WIFI_SSID] = "wifi_ssid_length"
                elif not WIFI_PASSWORD_MIN <= len(password.encode()) <= WIFI_PASSWORD_MAX:
                    errors[CONF_WIFI_PASSWORD] = "wifi_password_length"
                else:
                    key = await self.hass.async_add_executor_job(wpa2_key, ssid, password)
                    await client.add_wifi(wifi, ssid, key, self.hass.config.country)
                    result = await self._async_wifi_result(client, wifi.seq)
                    if result == WIFI_RESULT_STORED:
                        return self.async_abort(
                            reason="wifi_stored", description_placeholders={"name": ssid}
                        )
                    if result is None:
                        return self.async_abort(reason="wifi_no_answer")
                    errors["base"] = "wifi_refused"
                    detail = result
        except CloudCamResponseError as err:
            if err.status != HTTPStatus.CONFLICT:
                return self.async_abort(reason="cannot_connect")
            errors["base"] = "wifi_busy"
            wifi = await self._async_wifi_or_none(client) or wifi_before
        except CloudCamError:
            return self.async_abort(reason="cannot_connect")
        return self.async_show_form(
            step_id="wifi",
            data_schema=self.add_suggested_values_to_schema(
                WIFI_SCHEMA,
                {CONF_WIFI_SSID: (user_input or {}).get(CONF_WIFI_SSID, "")},
            ),
            errors=errors,
            description_placeholders={
                "networks": ", ".join(wifi.networks) or NOTHING,
                "max": str(wifi.max_networks),
                "state": wifi.state,
                "connected": (
                    wifi.networks[wifi.current]
                    if wifi.current is not None and wifi.current < len(wifi.networks)
                    else NOTHING
                ),
                "detail": detail,
            },
        )

    async def async_step_motion_zones(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set the areas of the picture in which the camera ignores motion."""
        coordinator = getattr(self.config_entry, "runtime_data", None)
        if coordinator is None:
            return self.async_abort(reason="not_loaded")
        errors: dict[str, str] = {}
        try:
            status = await coordinator.client.get_status()
        except CloudCamError:
            return self.async_abort(reason="cannot_connect")
        fields = ZONE_FIELDS[: status.motion_zones_max or 0]
        if user_input is not None:
            zones = []
            for field in fields:
                text = (user_input.get(field) or "").strip()
                if not text:
                    continue
                try:
                    zones.append(parse_zone(text))
                except ValueError:
                    errors[field] = "zone_invalid"
            if not errors:
                try:
                    await coordinator.client.set_motion_zones(tuple(zones))
                except CloudCamError:
                    return self.async_abort(reason="cannot_connect")
                await coordinator.async_request_refresh()
                return self.async_abort(
                    reason="zones_stored",
                    description_placeholders={"count": str(len(zones))},
                )
            suggested = user_input
        else:
            suggested = {
                field: format_zone(zone)
                for field, zone in zip(fields, status.motion_zones or (), strict=False)
            }
        return self.async_show_form(
            step_id="motion_zones",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(
                    {probatio.Optional(field): TextSelector() for field in fields}
                ),
                suggested,
            ),
            description_placeholders={
                "editor": zones_editor_path(self.config_entry.entry_id)
            },
            errors=errors,
        )

    async def async_step_wifi_remove(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Have the camera forget one of its Wi-Fi networks."""
        client = self._client()
        if client is None:
            return self.async_abort(reason="not_loaded")
        errors: dict[str, str] = {}
        detail = NOTHING
        wifi = await self._async_wifi_or_none(client)
        if wifi is None:
            return self.async_abort(reason="cannot_connect")
        if not wifi.networks:
            return self.async_abort(reason="wifi_none")
        try:
            if user_input is not None:
                ssid_hex = user_input[CONF_WIFI_SSID]
                await client.remove_wifi(wifi, ssid_hex)
                result = await self._async_wifi_result(client, wifi.seq)
                if result == WIFI_RESULT_REMOVED:
                    return self.async_abort(
                        reason="wifi_removed",
                        description_placeholders={
                            "name": bytes.fromhex(ssid_hex).decode("utf-8", "replace")
                        },
                    )
                if result is None:
                    return self.async_abort(reason="wifi_no_answer")
                errors["base"] = "wifi_refused"
                detail = result
                wifi = await self._async_wifi_or_none(client) or wifi
        except CloudCamResponseError as err:
            if err.status != HTTPStatus.CONFLICT:
                return self.async_abort(reason="cannot_connect")
            errors["base"] = "wifi_busy"
        except (CloudCamError, ValueError):
            return self.async_abort(reason="cannot_connect")
        connected = (
            wifi.networks[wifi.current]
            if wifi.current is not None and wifi.current < len(wifi.networks)
            else NOTHING
        )
        return self.async_show_form(
            step_id="wifi_remove",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_WIFI_SSID): SelectSelector(
                        SelectSelectorConfig(
                            # the value is the name as the camera has it (it
                            # need not be text); a name stored twice, with
                            # two keys, is offered once
                            options=[
                                SelectOptionDict(value=name_hex, label=name)
                                for name_hex, name in dict(
                                    zip(wifi.networks_hex, wifi.networks, strict=False)
                                ).items()
                            ]
                        )
                    )
                }
            ),
            errors=errors,
            description_placeholders={"connected": connected, "detail": detail},
        )

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the polling interval."""
        if user_input is not None:
            # Beside these the entry keeps options that have no field here
            # (the archive's size and age, set by their entities).
            return self.async_create_entry(
                data={**self.config_entry.options, **user_input}
            )
        return self.async_show_form(
            step_id="settings",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, self.config_entry.options
            ),
        )

    async def async_step_firmware(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Take an update file and keep it; the Firmware entities offer it."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                stored = await self.hass.async_add_executor_job(
                    _store_uploaded_firmware, self.hass, user_input[CONF_FIRMWARE_FILE]
                )
            except FirmwareFileError:
                errors["base"] = "not_firmware"
            except OSError:
                errors["base"] = "upload_failed"
            else:
                async_dispatcher_send(self.hass, SIGNAL_FIRMWARE_STORED)
                return self.async_abort(
                    reason="firmware_stored",
                    description_placeholders={"name": stored.release},
                )
        return self.async_show_form(
            step_id="firmware", data_schema=FIRMWARE_SCHEMA, errors=errors
        )
