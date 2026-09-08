"""Tests for the Beeminder config flow."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from custom_components.homebee.config_flow import HomeBeeConfigFlow


async def _noop_async(*a, **kw):
    return None


def _make_flow(hass):
    flow = HomeBeeConfigFlow.__new__(HomeBeeConfigFlow)
    flow.hass = hass
    flow.VERSION = 1
    flow.async_set_unique_id = _noop_async
    flow._abort_if_unique_id_configured = lambda: None
    flow.async_create_entry = lambda title, data: {"type": "create_entry", "title": title, "data": data}
    flow.async_show_form = lambda step_id, data_schema, errors: {
        "type": "form", "step_id": step_id, "data_schema": data_schema, "errors": errors
    }
    return flow


@pytest.mark.asyncio
async def test_form_success(hass):
    flow = _make_flow(hass)

    with patch.object(flow, "_validate_credentials", return_value=None):
        result = await flow.async_step_user({"username": "alice", "auth_token": "abc123"})

    assert result["type"] == "create_entry"
    assert result["title"] == "HomeBee (alice)"
    assert result["data"] == {"username": "alice", "auth_token": "abc123"}


@pytest.mark.asyncio
async def test_form_auth_error(hass):
    from custom_components.homebee.api import BeeminderAuthError

    flow = _make_flow(hass)

    async def fail(*a, **kw):
        raise BeeminderAuthError("bad")

    with patch.object(flow, "_validate_credentials", side_effect=fail):
        result = await flow.async_step_user({"username": "alice", "auth_token": "bad"})

    assert result["type"] == "form"
    assert result["errors"]["base"] == "auth"


@pytest.mark.asyncio
async def test_form_api_error(hass):
    from custom_components.homebee.api import BeeminderApiError

    flow = _make_flow(hass)

    async def fail(*a, **kw):
        raise BeeminderApiError("boom")

    with patch.object(flow, "_validate_credentials", side_effect=fail):
        result = await flow.async_step_user({"username": "alice", "auth_token": "abc"})

    assert result["errors"]["base"] == "cannot_connect"


@pytest.mark.asyncio
async def test_form_unknown_error(hass):
    flow = _make_flow(hass)

    async def fail(*a, **kw):
        raise RuntimeError("unexpected")

    with patch.object(flow, "_validate_credentials", side_effect=fail):
        result = await flow.async_step_user({"username": "alice", "auth_token": "abc"})

    assert result["errors"]["base"] == "unknown"


@pytest.mark.asyncio
async def test_form_no_input_shows_form(hass):
    flow = _make_flow(hass)

    result = await flow.async_step_user(None)
    assert result["type"] == "form"
    assert result["step_id"] == "user"
