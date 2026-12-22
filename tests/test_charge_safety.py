"""Tests that charges are reported honestly and the token never leaks."""

from __future__ import annotations

import logging
import traceback
from unittest.mock import AsyncMock, Mock
from urllib.parse import quote

import aiohttp
import pytest
from aioresponses import aioresponses
from homeassistant.exceptions import HomeAssistantError
from yarl import URL

from custom_components.homebee import async_register_services
from custom_components.homebee.api import (
    BeeminderApiError,
    BeeminderAuthError,
    BeeminderClient,
)
from custom_components.homebee.const import API_BASE_URL, DOMAIN, SERVICE_CREATE_CHARGE

# Not a real token. The odd characters make its URL-encoded form differ.
TOKEN = "FAKE-token/+=&not real"
MAYBE = "may have gone through"
HTML = "<html><body>Something went wrong</body></html>"


@pytest.fixture
async def session():
    async with aiohttp.ClientSession() as s:
        yield s


@pytest.fixture
def client(session):
    return BeeminderClient("alice", TOKEN, session)


@pytest.fixture
def api(client):
    """Fake the server; every request must go through this."""
    with aioresponses() as m:
        base = API_BASE_URL
        query = {"auth_token": TOKEN}
        m.charge_url = URL(f"{base}/charges.json").with_query(query)
        m.user_url = URL(f"{base}/users/alice.json").with_query(query)
        yield m


@pytest.fixture
async def charge(hass, make_entry, client):
    """Call the real service with the real client."""
    entry = make_entry()
    entry.runtime_data = Mock(client=client)
    hass.config_entries._entries.append(entry)
    await async_register_services(hass)

    async def _charge():
        await hass.services.async_call(DOMAIN, SERVICE_CREATE_CHARGE, {"amount": 5, "note": "n"})

    return _charge


def request_count(api) -> int:
    return sum(len(calls) for calls in api.requests.values())


def linked_errors(err: BaseException | None) -> list[BaseException]:
    """The error and everything attached to it, even if hidden from tracebacks."""
    found: list[BaseException] = []
    todo = [err]
    while todo:
        item = todo.pop()
        if item is not None and item not in found:
            found.append(item)
            todo += [item.__cause__, item.__context__]
    return found


def assert_no_token(err: BaseException, caplog) -> None:
    text = "".join(traceback.format_exception(err)) + caplog.text
    for item in linked_errors(err):
        text += f"{item} {item!r} {item.args} {vars(item)}"
    in_url = str(URL("http://x").with_query({"t": TOKEN})).split("t=", 1)[1]
    for form in (TOKEN, quote(TOKEN, safe=""), quote(TOKEN), in_url):
        assert form.lower() not in text.lower()


def error_quoting_url(url) -> aiohttp.ClientError:
    return aiohttp.ClientError(f"400, message='bad', url='{url}'")


# --- the token -------------------------------------------------------------


@pytest.mark.parametrize("status", [200, 404, 500])
async def test_html_page_does_not_leak_token(client, api, caplog, status):
    caplog.set_level(logging.DEBUG)
    api.get(api.user_url, status=status, body=HTML, content_type="text/html")
    with pytest.raises(BeeminderApiError) as err:
        await client.async_get_user()
    assert_no_token(err.value, caplog)


async def test_transport_error_does_not_leak_token(client, api, caplog):
    caplog.set_level(logging.DEBUG)
    api.get(api.user_url, exception=error_quoting_url(api.user_url))
    with pytest.raises(BeeminderApiError, match="bad") as err:
        await client.async_get_user()
    assert_no_token(err.value, caplog)


@pytest.mark.parametrize("sent", [TOKEN, quote(TOKEN, safe=""), quote(TOKEN, safe="").lower()])
@pytest.mark.parametrize("status", [200, 422, 500])
async def test_server_text_does_not_leak_token(client, api, caplog, status, sent):
    caplog.set_level(logging.DEBUG)
    api.post(api.charge_url, status=status, payload={"errors": [f"bad {sent}", "nope"]})
    with pytest.raises(BeeminderApiError, match="nope") as err:
        await client.async_create_charge(5)
    assert_no_token(err.value, caplog)


async def test_service_does_not_leak_token(charge, api, caplog):
    caplog.set_level(logging.DEBUG)
    api.post(api.charge_url, exception=error_quoting_url(api.charge_url))
    with pytest.raises(HomeAssistantError) as err:
        await charge()
    assert_no_token(err.value, caplog)


# --- status before body ----------------------------------------------------


async def test_401_with_html_is_an_auth_error(client, api):
    api.get(api.user_url, status=401, body=HTML, content_type="text/html")
    with pytest.raises(BeeminderAuthError):
        await client.async_get_user()


@pytest.mark.parametrize("body", ["{not json", "", "[]", "null", b"\xff\xfe\xfa"])
async def test_malformed_body_is_an_api_error(client, api, body):
    api.get(api.user_url, status=200, body=body)
    with pytest.raises(BeeminderApiError):
        await client.async_get_user()


# --- charges that may have gone through ------------------------------------


@pytest.mark.parametrize(
    "reply",
    [
        {"exception": TimeoutError()},
        {"exception": aiohttp.ServerDisconnectedError()},
        {"exception": aiohttp.ClientOSError(104, "Connection reset by peer")},
        {"exception": aiohttp.SocketTimeoutError("read")},
        {"status": 500, "payload": {"errors": "boom"}},
        {"status": 502, "body": HTML, "content_type": "text/html"},
        {"status": 302, "headers": {"Location": "https://example.invalid/"}},
        {"status": 200, "body": HTML, "content_type": "text/html"},
        {"status": 200, "body": "{not json"},
        {"status": 200, "body": ""},
        {"status": 200, "payload": []},
        {"status": 200, "payload": {}},
        {"status": 200, "payload": {"id": "c1"}},
        {"status": 200, "payload": {"id": "c1", "amount": None}},
        {"status": 200, "payload": {"id": "c1", "amount": "lots"}},
        {"status": 200, "payload": {"amount": 5}},
    ],
    ids=str,
)
async def test_unclear_result_says_check_beeminder(charge, api, reply):
    api.post(api.charge_url, repeat=True, **reply)
    with pytest.raises(HomeAssistantError, match=MAYBE) as err:
        await charge()
    assert "Check Beeminder before trying again" in str(err.value)
    assert "failed" not in str(err.value).lower()
    assert request_count(api) == 1, "a charge must never be repeated"


async def test_unclear_result_has_its_own_error_type(client, api):
    from custom_components.homebee.api import BeeminderChargeUncertainError

    api.post(api.charge_url, exception=TimeoutError())
    with pytest.raises(BeeminderChargeUncertainError) as err:
        await client.async_create_charge(5)
    assert isinstance(err.value, BeeminderApiError)


# --- charges that definitely failed ----------------------------------------


@pytest.mark.parametrize(
    "reply",
    [
        {"exception": aiohttp.ClientConnectorError(Mock(ssl=True), OSError(113, "No route"))},
        {"exception": aiohttp.InvalidURL("nope")},
        {"status": 400, "payload": {"errors": "nope"}},
        {"status": 404, "body": HTML, "content_type": "text/html"},
        {"status": 422, "body": ""},
    ],
    ids=str,
)
async def test_definite_failure_says_failed(charge, api, reply):
    api.post(api.charge_url, repeat=True, **reply)
    with pytest.raises(HomeAssistantError, match="Charge failed") as err:
        await charge()
    assert MAYBE not in str(err.value)
    assert request_count(api) == 1


async def test_rejected_token_is_a_definite_failure(charge, api):
    api.post(api.charge_url, status=401, body=HTML, content_type="text/html")
    with pytest.raises(HomeAssistantError, match="Invalid Beeminder credentials"):
        await charge()


async def test_reading_a_user_never_mentions_a_charge(client, api):
    api.get(api.user_url, exception=TimeoutError())
    with pytest.raises(BeeminderApiError) as err:
        await client.async_get_user()
    assert "charge" not in str(err.value)


async def test_good_charge_is_sent_once(charge, api, client):
    client.async_create_charge = AsyncMock(wraps=client.async_create_charge)
    api.post(api.charge_url, repeat=True, payload={"id": "c1", "amount": "5.0", "note": None})
    await charge()
    assert request_count(api) == 1
    client.async_create_charge.assert_awaited_once_with(5.0, "n")
