"""Config flow for the HomeBee integration."""

from __future__ import annotations

from typing import Any

import aiohttp
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_USERNAME
from homeassistant.data_entry_flow import FlowResult

from .api import BeeminderApiError, BeeminderAuthError, BeeminderClient
from .const import CONF_AUTH_TOKEN, DOMAIN

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_AUTH_TOKEN): str,
    }
)


class HomeBeeConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for HomeBee."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial user step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            username = user_input[CONF_USERNAME]
            auth_token = user_input[CONF_AUTH_TOKEN]

            await self.async_set_unique_id(username)
            self._abort_if_unique_id_configured()

            try:
                await self._validate_credentials(username, auth_token)
            except BeeminderAuthError:
                errors["base"] = "auth"
            except BeeminderApiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                errors["base"] = "unknown"
            else:
                return self.async_create_entry(
                    title=f"HomeBee ({username})",
                    data=user_input,
                )

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
        )

    async def _validate_credentials(self, username: str, auth_token: str) -> None:
        """Validate credentials by fetching the user resource."""
        session = aiohttp.ClientSession()
        client = BeeminderClient(username, auth_token, session)
        try:
            await client.async_get_user()
        finally:
            await client.close()
