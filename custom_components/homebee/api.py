"""Asynchronous client for the Beeminder API."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import aiohttp

from .const import API_BASE_URL, API_TIMEOUT, MIN_CHARGE_AMOUNT

_LOGGER = logging.getLogger(__name__)


class BeeminderError(Exception):
    """Base exception for Beeminder API errors."""


class BeeminderAuthError(BeeminderError):
    """Raised when authentication fails (invalid token/username)."""


class BeeminderApiError(BeeminderError):
    """Raised when the Beeminder API returns an error response."""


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
        :raises BeeminderApiError: if amount is below the minimum or the API rejects.
        """
        if amount < MIN_CHARGE_AMOUNT:
            raise BeeminderApiError(f"Amount must be at least ${MIN_CHARGE_AMOUNT:.2f}")

        data: dict[str, Any] = {"user_id": self._username, "amount": str(amount)}
        if note is not None:
            data["note"] = note

        result = await self._request("POST", "/charges.json", data=data)
        return ChargeResult(
            id=result["id"],
            amount=float(result["amount"]),
            note=result.get("note", ""),
            username=result.get("username", self._username),
        )

    async def _request(
        self,
        method: str,
        path: str,
        *,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self._base_url}{path}"
        params: dict[str, str] = {"auth_token": self._auth_token}

        _LOGGER.debug("Beeminder %s %s", method, url)

        try:
            async with self._session.request(
                method,
                url,
                params=params,
                data=data,
                timeout=self._timeout,
            ) as resp:
                body = await resp.json()
        except aiohttp.ClientError as err:
            raise BeeminderApiError(f"Error communicating with Beeminder: {err}") from err
        except TimeoutError as err:
            raise BeeminderApiError("Timed out contacting Beeminder") from err

        if resp.status == 401:
            raise BeeminderAuthError("Invalid Beeminder credentials")
        if not resp.ok:
            message = _extract_error(body, resp.status)
            raise BeeminderApiError(f"Beeminder API error: {message}")

        return dict(body)

    async def close(self) -> None:
        """Close the underlying HTTP session if we own it."""
        if not self._session.closed:
            await self._session.close()


def _extract_error(body: Any, status: int) -> str:
    """Pull a human-readable message out of a Beeminder error response."""
    if isinstance(body, dict):
        for key in ("errors", "error", "message"):
            val = body.get(key)
            if isinstance(val, str) and val:
                return val
            if isinstance(val, list) and val:
                return "; ".join(str(v) for v in val)
    return f"HTTP {status}"
