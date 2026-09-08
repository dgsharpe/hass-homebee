"""Pytest configuration for the Beeminder integration tests.

Stubs out the minimal Home Assistant modules the integration imports at
module load time so that we can import the custom_component without a full
HA installation.  Real HA integration tests would use the
``pytest-homeassistant-custom-component`` package, but that pulls in a large
dependency tree; these lightweight stubs are sufficient for the logic in
this minimal integration.
"""

from __future__ import annotations

import sys
import types
from typing import Any

# ---------------------------------------------------------------------------
# Minimal stubs for homeassistant.* modules used at import time.
# ---------------------------------------------------------------------------

def _make_module(name: str, attrs: dict[str, Any] | None = None) -> types.ModuleType:
    mod = types.ModuleType(name)
    if attrs:
        for k, v in attrs.items():
            setattr(mod, k, v)
    sys.modules[name] = mod
    return mod


# --- homeassistant ---------------------------------------------------------
ha = _make_module("homeassistant")

# homeassistant.const
_make_module("homeassistant.const", {"CONF_USERNAME": "username"})

# homeassistant.core
core_attrs = {
    "callback": lambda f: f,
    "HomeAssistant": type("HomeAssistant", (), {}),
    "ServiceCall": type("ServiceCall", (), {}),
}
_make_module("homeassistant.core", core_attrs)
ha.core = sys.modules["homeassistant.core"]  # type: ignore[attr-defined]

# homeassistant.config_entries
class _ConfigEntry:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
        self.runtime_data: Any = None
        self.entry_id = "test-entry-id"
        self.title = ""
        self.version = 1

class _ConfigEntries:
    def __init__(self) -> None:
        self._entries: list[_ConfigEntry] = []
        self._forward_setups: list[tuple] = []
        self._unload_platforms: list[tuple] = []
    def async_entries(self, domain: str):
        return list(self._entries)
    async def async_forward_entry_setups(self, entry, platforms):
        self._forward_setups.append((entry, platforms))
        return True
    async def async_unload_platforms(self, entry, platforms):
        self._unload_platforms.append((entry, platforms))
        return True

class _ConfigFlow:
    def __init_subclass__(cls, **kwargs):
        pass

    VERSION = 1
    def __init__(self) -> None:
        self._unique_id = None
    async def async_set_unique_id(self, uid):
        self._unique_id = uid
        return None
    def _abort_if_unique_id_configured(self):
        return None
    def async_create_entry(self, title, data):
        return {"type": "create_entry", "title": title, "data": data}
    def async_show_form(self, step_id, data_schema, errors):
        return {"type": "form", "step_id": step_id, "data_schema": data_schema, "errors": errors}

_make_module(
    "homeassistant.config_entries",
    {
        "ConfigEntry": _ConfigEntry,
        "ConfigFlow": _ConfigFlow,
        "config_entries": types,  # placeholder
    },
)
ha.config_entries = sys.modules["homeassistant.config_entries"]  # type: ignore[attr-defined]

# homeassistant.data_entry_flow
_make_module("homeassistant.data_entry_flow", {"FlowResult": Any})
ha.data_entry_flow = sys.modules["homeassistant.data_entry_flow"]  # type: ignore[attr-defined]

# homeassistant.exceptions
class _HomeAssistantError(Exception):
    pass

_make_module("homeassistant.exceptions", {"HomeAssistantError": _HomeAssistantError})
ha.exceptions = sys.modules["homeassistant.exceptions"]  # type: ignore[attr-defined]

# homeassistant.helpers
helpers = _make_module("homeassistant.helpers")

# homeassistant.helpers.config_validation
def _positive_float(value):
    f = float(value)
    if f < 0:
        raise ValueError("must be positive")
    return f

def _string(value):
    return str(value)

_make_module(
    "homeassistant.helpers.config_validation",
    {"positive_float": _positive_float, "string": _string},
)
helpers.config_validation = sys.modules["homeassistant.helpers.config_validation"]

# Make hass.config_entries / hass.services behave like simple containers on a
# dummy HomeAssistant instance.
class _Services:
    def __init__(self) -> None:
        self._services: dict[str, dict[str, Any]] = {}
    def has_service(self, domain, service):
        return domain in self._services and service in self._services[domain]
    def async_register(self, domain, service, handler, schema=None):
        self._services.setdefault(domain, {})[service] = (handler, schema)
    def async_remove(self, domain, service):
        self._services.get(domain, {}).pop(service, None)
    async def async_call(self, domain, service, data=None):
        handler, schema = self._services[domain][service]
        if schema is not None:
            data = schema(data)
        call = types.SimpleNamespace(data=data or {})
        result = handler(call)
        if hasattr(result, "__await__"):
            return await result  # type: ignore[no-any-return]

class _HomeAssistantInstance:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
        self.services = _Services()
        self.config_entries = _ConfigEntries()

# Patch the HomeAssistant type to be our concrete instance class.
sys.modules["homeassistant.core"].HomeAssistant = _HomeAssistantInstance  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# pytest fixtures
# ---------------------------------------------------------------------------
import pytest  # noqa: E402


@pytest.fixture
def hass():
    return _HomeAssistantInstance()


@pytest.fixture
def make_entry():
    def _make(username="alice", auth_token="abc123"):
        entry = _ConfigEntry()
        entry.data = {"username": username, "auth_token": auth_token}
        entry.title = f"Beeminder ({username})"
        return entry
    return _make
