"""Asynchronous client for the Beeminder API."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, quote_plus

import aiohttp
from yarl import URL

from .const import API_BASE_URL, API_TIMEOUT, MIN_CHARGE_AMOUNT

_LOGGER = logging.getLogger(__name__)

# Errors raised before a request goes out. Anything else may have reached Beeminder.
_NEVER_SENT = (
    aiohttp.ClientConnectorError,
    aiohttp.InvalidURL,
)


class BeeminderError(Exception):
    """Base exception for Beeminder API errors."""


class BeeminderAuthError(BeeminderError):
    """Raised when authentication fails (invalid token/username)."""


class BeeminderApiError(BeeminderError):
    """Raised when the Beeminder API returns an error response."""


class BeeminderChargeUncertainError(BeeminderApiError):
    """Raised when a charge may or may not have gone through."""

    def __init__(self, cause: str) -> None:
        super().__init__(
            f"{cause}. The charge may have gone through. Check Beeminder before trying again."
        )


@dataclass
class ChargeResult:
    """Result of a successful charge."""

    id: str
    amount: float
    note: str
    username: str


class BeeminderClient:
    """Thin async wrapper around the Beeminder REST API.

    Only the endpoints currently needed by the integration are implemented.
    Adding more capabilities (goals, datapoints, etc.) is a matter of adding
    methods here — the authentication and request plumbing is shared.
    """

    def __init__(
        self,
        username: str,
        auth_token: str,
        session: aiohttp.ClientSession,
        base_url: str = API_BASE_URL,
        timeout: int = API_TIMEOUT,
    ) -> None:
        self._username = username
        self._auth_token = auth_token
        self._session = session
        self._base_url = base_url.rstrip("/")
        self._timeout = aiohttp.ClientTimeout(total=timeout)

    @property
    def username(self) -> str:
        return self._username

    async def async_get_user(self) -> dict[str, Any]:
        """Fetch the authenticated user's info. Used to validate credentials."""
        return await self._request("GET", f"/users/{self._username}.json")

    async def async_create_charge(self, amount: float, note: str | None = None) -> ChargeResult:
        """Create a charge on the authenticated user's account.

        :param amount: USD amount to charge; must be >= 1.00.
        :param note: Optional human-readable explanation.
        :raises BeeminderChargeUncertainError: if the charge may have gone through.
        :raises BeeminderAuthError: if the credentials are rejected.
        :raises BeeminderApiError: if there was definitely no charge.
        """
        if amount < MIN_CHARGE_AMOUNT:
            raise BeeminderApiError(f"Amount must be at least ${MIN_CHARGE_AMOUNT:.2f}")

        data: dict[str, Any] = {"user_id": self._username, "amount": str(amount)}
        if note is not None:
            data["note"] = note

        result = await self._request(
            "POST", "/charges.json", data=data, unsure_error=BeeminderChargeUncertainError
        )
        try:
            charge_id = result["id"]
            charged = float(result["amount"])
        except (KeyError, TypeError, ValueError):
            charge_id = None
        if not charge_id:
            detail = self._scrub(_extract_error(result, "no charge details in the reply"))
            raise BeeminderChargeUncertainError(f"Unexpected reply from Beeminder: {detail}")

        return ChargeResult(
            id=charge_id,
            amount=charged,
            note=result.get("note") or "",
            username=result.get("username", self._username),
        )

    async def _request(
        self,
        method: str,
        path: str,
        *,
        data: dict[str, Any] | None = None,
        unsure_error: type[BeeminderApiError] = BeeminderApiError,
    ) -> dict[str, Any]:
        """Send one request, never retried, and return the JSON object in the reply.

        ``unsure_error`` is raised when Beeminder may have acted on the request.
        """
        url = f"{self._base_url}{path}"
        params: dict[str, str] = {"auth_token": self._auth_token}

        _LOGGER.debug("Beeminder %s %s", method, url)

        error: BeeminderApiError | None = None
        try:
            async with self._session.request(
                method,
                url,
                params=params,
                data=data,
                timeout=self._timeout,
                # A redirect could resend a charge, or fail after sending one.
                allow_redirects=method == "GET",
            ) as resp:
                status = resp.status
                body = None if status == 401 else await _read_json(resp)
        except _NEVER_SENT as err:
            error = BeeminderApiError(self._scrub(f"Could not connect to Beeminder: {err}"))
        except TimeoutError:
            error = unsure_error("Timed out contacting Beeminder")
        except aiohttp.ClientError as err:
            error = unsure_error(self._scrub(f"Error communicating with Beeminder: {err}"))
        if error is not None:
            # Raised out here so the original error, which can hold the token,
            # is not attached to it.
            raise error

        if status == 401:
            raise BeeminderAuthError("Invalid Beeminder credentials")
        if not 200 <= status < 300:
            message = self._scrub(f"Beeminder API error: {_extract_error(body, f'HTTP {status}')}")
            raise (BeeminderApiError if 400 <= status < 500 else unsure_error)(message)
        if not isinstance(body, dict):
            raise unsure_error("Unreadable reply from Beeminder")
        return body

    def _scrub(self, text: str) -> str:
        """Remove the auth token, which Beeminder takes in the URL."""
        token = self._auth_token
        if token:
            in_url = URL.build(query={"t": token}).raw_query_string[2:]
            for form in {token, quote(token, safe=""), quote(token), quote_plus(token), in_url}:
                text = re.sub(re.escape(form), "***", text, flags=re.IGNORECASE)
        return re.sub(r"(auth_token=)[^&\s'\")]+", r"\1***", text)

    async def close(self) -> None:
        """Close the underlying HTTP session if we own it."""
        if not self._session.closed:
            await self._session.close()


async def _read_json(resp: aiohttp.ClientResponse) -> Any:
    """Return the decoded body, or None if it can't be read."""
    try:
        return await resp.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError):
        return None


def _extract_error(body: Any, default: str) -> str:
    """Pull a human-readable message out of a Beeminder error response."""
    if isinstance(body, dict):
        for key in ("errors", "error", "message"):
            val = body.get(key)
            if isinstance(val, str) and val:
                return val
            if isinstance(val, list) and val:
                return "; ".join(str(v) for v in val)
    return default
