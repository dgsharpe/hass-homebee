"""The HomeBee Home Assistant integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import aiohttp
import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_USERNAME
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .api import (
    BeeminderApiError,
    BeeminderAuthError,
    BeeminderChargeUncertainError,
    BeeminderClient,
)
from .const import (
    ATTR_AMOUNT,
    ATTR_NOTE,
    CONF_AUTH_TOKEN,
    DOMAIN,
    MIN_CHARGE_AMOUNT,
    PLATFORMS,
    SERVICE_CREATE_CHARGE,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class BeeminderEntryData:
    """Runtime data stored per config entry.

    Kept as a dataclass so future platforms (sensors, coordinator) can hang
    additional state off of it without restructuring.
    """

    client: BeeminderClient


type BeeminderConfigEntry = ConfigEntry[BeeminderEntryData]


async def async_setup_entry(hass: HomeAssistant, entry: BeeminderConfigEntry) -> bool:
    """Set up a Beeminder config entry."""
    username = entry.data[CONF_USERNAME]
    auth_token = entry.data[CONF_AUTH_TOKEN]

    session = aiohttp.ClientSession()
    client = BeeminderClient(username, auth_token, session)

    entry.runtime_data = BeeminderEntryData(client=client)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = entry.runtime_data

    await async_register_services(hass)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BeeminderConfigEntry) -> bool:
    """Unload a Beeminder config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    data: BeeminderEntryData = entry.runtime_data
    await data.client.close()

    hass.data[DOMAIN].pop(entry.entry_id, None)
    if not hass.data[DOMAIN]:
        hass.data.pop(DOMAIN, None)

    return bool(unload_ok)


async def async_register_services(hass: HomeAssistant) -> None:
    """Register integration services.

    Idempotent — safe to call from every config entry setup.
    """
    if hass.services.has_service(DOMAIN, SERVICE_CREATE_CHARGE):
        return

    async def handle_create_charge(call: ServiceCall) -> None:
        """Handle the homebee.create_charge service."""
        amount: float = call.data[ATTR_AMOUNT]
        note: str | None = call.data.get(ATTR_NOTE)

        if amount < MIN_CHARGE_AMOUNT:
            raise HomeAssistantError(
                f"Amount must be at least ${MIN_CHARGE_AMOUNT:.2f}"
            )

        entries = hass.config_entries.async_entries(DOMAIN)
        if not entries:
            raise HomeAssistantError("No Beeminder account configured")

        entry: BeeminderConfigEntry = entries[0]
        client: BeeminderClient = entry.runtime_data.client

        try:
            result = await client.async_create_charge(amount, note)
        except BeeminderAuthError as err:
            raise HomeAssistantError("Invalid Beeminder credentials") from err
        except BeeminderChargeUncertainError as err:
            raise HomeAssistantError(str(err)) from err
        except BeeminderApiError as err:
            raise HomeAssistantError(f"Charge failed: {err}") from err

        _LOGGER.info(
            "HomeBee charge created: id=%s amount=%.2f note=%s",
            result.id,
            result.amount,
            result.note,
        )

    hass.services.async_register(
        DOMAIN,
        SERVICE_CREATE_CHARGE,
        handle_create_charge,
        schema=vol.Schema(
            {
                vol.Required(ATTR_AMOUNT): cv.positive_float,
                vol.Optional(ATTR_NOTE): cv.string,
            }
        ),
    )


async def async_remove_services(hass: HomeAssistant) -> None:
    """Unregister integration services."""
    if hass.services.has_service(DOMAIN, SERVICE_CREATE_CHARGE):
        hass.services.async_remove(DOMAIN, SERVICE_CREATE_CHARGE)


def _get_entry_data(hass: HomeAssistant, entry_id: str) -> BeeminderEntryData:
    """Helper for future platforms to grab runtime data."""
    data: BeeminderEntryData = hass.data[DOMAIN][entry_id]
    return data
