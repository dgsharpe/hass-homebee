"""Tests for the Beeminder API client."""

from __future__ import annotations

import aiohttp
import pytest
from aioresponses import aioresponses

from custom_components.homebee.api import (
    BeeminderApiError,
    BeeminderAuthError,
    BeeminderClient,
)
from custom_components.homebee.const import API_BASE_URL

TOKEN_QS = "?auth_token=abc123"


@pytest.fixture
async def session():
    async with aiohttp.ClientSession() as s:
        yield s


@pytest.fixture
def client(session):
    return BeeminderClient("alice", "abc123", session)


@pytest.mark.asyncio
async def test_get_user_success(client):
    with aioresponses() as m:
        m.get(f"{API_BASE_URL}/users/alice.json{TOKEN_QS}", payload={"username": "alice"})
        result = await client.async_get_user()
        assert result == {"username": "alice"}


@pytest.mark.asyncio
async def test_get_user_auth_error(client):
    with aioresponses() as m:
        m.get(
            f"{API_BASE_URL}/users/alice.json{TOKEN_QS}",
            status=401,
            payload={"errors": "bad token"},
        )
        with pytest.raises(BeeminderAuthError):
            await client.async_get_user()


@pytest.mark.asyncio
async def test_get_user_api_error(client):
    with aioresponses() as m:
        m.get(
            f"{API_BASE_URL}/users/alice.json{TOKEN_QS}",
            status=500,
            payload={"errors": "boom"},
        )
        with pytest.raises(BeeminderApiError):
            await client.async_get_user()


@pytest.mark.asyncio
async def test_create_charge_success(client):
    with aioresponses() as m:
        m.post(
            f"{API_BASE_URL}/charges.json{TOKEN_QS}",
            payload={
                "id": "charge123",
                "amount": 5,
                "note": "test",
                "username": "alice",
            },
        )
        result = await client.async_create_charge(amount=5.0, note="test")
        assert result.id == "charge123"
        assert result.amount == 5.0
        assert result.note == "test"
        assert result.username == "alice"


@pytest.mark.asyncio
async def test_create_charge_below_minimum(client):
    with pytest.raises(BeeminderApiError, match="at least"):
        await client.async_create_charge(amount=0.50)


@pytest.mark.asyncio
async def test_create_charge_api_error(client):
    with aioresponses() as m:
        m.post(
            f"{API_BASE_URL}/charges.json{TOKEN_QS}",
            status=400,
            payload={"errors": "nope"},
        )
        with pytest.raises(BeeminderApiError, match="nope"):
            await client.async_create_charge(amount=1.0)


@pytest.mark.asyncio
async def test_create_charge_no_note(client):
    with aioresponses() as m:
        m.post(
            f"{API_BASE_URL}/charges.json{TOKEN_QS}",
            payload={"id": "c2", "amount": 1, "username": "alice"},
        )
        result = await client.async_create_charge(amount=1.0)
        assert result.note == ""
