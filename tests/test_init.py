"""Tests for the Beeminder integration setup and services."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
import voluptuous as vol

from custom_components.homebee import (
    async_register_services,
    async_setup_entry,
    async_unload_entry,
)
from custom_components.homebee.api import BeeminderApiError, BeeminderAuthError, BeeminderClient
from custom_components.homebee.const import DOMAIN, SERVICE_CREATE_CHARGE


@pytest.mark.asyncio
async def test_setup_entry_creates_client_and_registers_service(hass, make_entry):
    entry = make_entry()
    hass.config_entries._entries.append(entry)

    mock_client = AsyncMock(spec=BeeminderClient)
    with patch(
        "custom_components.homebee.BeeminderClient",
        return_value=mock_client,
    ):
        await async_setup_entry(hass, entry)

    assert DOMAIN in hass.data
    assert entry.entry_id in hass.data[DOMAIN]
    assert hass.services.has_service(DOMAIN, SERVICE_CREATE_CHARGE)


@pytest.mark.asyncio
async def test_unload_entry_closes_client(hass, make_entry):
    entry = make_entry()
    hass.config_entries._entries.append(entry)

    mock_client = AsyncMock(spec=BeeminderClient)
    entry.runtime_data = type(
        "Data", (), {"client": mock_client}
    )()
    hass.data[DOMAIN] = {entry.entry_id: entry.runtime_data}

    ok = await async_unload_entry(hass, entry)
    assert ok
    mock_client.close.assert_awaited_once()
    assert entry.entry_id not in hass.data.get(DOMAIN, {})


@pytest.mark.asyncio
async def test_create_charge_service_success(hass, make_entry):
    entry = make_entry()
    entry.runtime_data = type(
        "Data", (), {"client": AsyncMock(spec=BeeminderClient)}
    )()
    entry.runtime_data.client.async_create_charge = AsyncMock(
        return_value=type("R", (), {"id": "c1", "amount": 1.0, "note": "n", "username": "alice"})()
    )
    hass.config_entries._entries.append(entry)
    hass.data[DOMAIN] = {entry.entry_id: entry.runtime_data}

    await async_register_services(hass)

    await hass.services.async_call(DOMAIN, SERVICE_CREATE_CHARGE, {"amount": 1.0, "note": "n"})

    entry.runtime_data.client.async_create_charge.assert_awaited_once_with(1.0, "n")


@pytest.mark.asyncio
async def test_create_charge_service_amount_too_low(hass, make_entry):

    entry = make_entry()
    entry.runtime_data = type("Data", (), {"client": AsyncMock(spec=BeeminderClient)})()
    hass.config_entries._entries.append(entry)
    hass.data[DOMAIN] = {entry.entry_id: entry.runtime_data}

    await async_register_services(hass)

    # voluptuous should reject negative values before reaching the handler
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, SERVICE_CREATE_CHARGE, {"amount": -1})


@pytest.mark.asyncio
async def test_create_charge_service_api_error(hass, make_entry):
    from homeassistant.exceptions import HomeAssistantError

    entry = make_entry()
    entry.runtime_data = type("Data", (), {"client": AsyncMock(spec=BeeminderClient)})()
    entry.runtime_data.client.async_create_charge = AsyncMock(
        side_effect=BeeminderApiError("boom")
    )
    hass.config_entries._entries.append(entry)
    hass.data[DOMAIN] = {entry.entry_id: entry.runtime_data}

    await async_register_services(hass)

    with pytest.raises(HomeAssistantError, match="boom"):
        await hass.services.async_call(DOMAIN, SERVICE_CREATE_CHARGE, {"amount": 1.0})


@pytest.mark.asyncio
async def test_create_charge_service_auth_error(hass, make_entry):
    from homeassistant.exceptions import HomeAssistantError

    entry = make_entry()
    entry.runtime_data = type("Data", (), {"client": AsyncMock(spec=BeeminderClient)})()
    entry.runtime_data.client.async_create_charge = AsyncMock(
        side_effect=BeeminderAuthError("bad")
    )
    hass.config_entries._entries.append(entry)
    hass.data[DOMAIN] = {entry.entry_id: entry.runtime_data}

    await async_register_services(hass)

    with pytest.raises(HomeAssistantError, match="Invalid Beeminder credentials"):
        await hass.services.async_call(DOMAIN, SERVICE_CREATE_CHARGE, {"amount": 1.0})
