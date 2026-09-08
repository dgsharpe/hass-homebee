"""Constants for the HomeBee integration."""

DOMAIN = "homebee"

CONF_AUTH_TOKEN = "auth_token"
CONF_USERNAME = "username"

API_BASE_URL = "https://www.beeminder.com/api/v1"
API_TIMEOUT = 30

MIN_CHARGE_AMOUNT = 1.00

SERVICE_CREATE_CHARGE = "create_charge"
ATTR_AMOUNT = "amount"
ATTR_NOTE = "note"

PLATFORMS: list[str] = []
