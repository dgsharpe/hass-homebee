# hass-homebee

An unofficial [Beeminder](https://www.beeminder.com) integration for [Home Assistant](https://www.home-assistant.io), named **HomeBee**.

It currently does exactly one thing: charges a configured Beeminder account a specified amount of money. If you want to add financial incentives to your Home Assistant automations, this will do the trick.

## Installation via HACS

1. Ensure [HACS](https://hacs.xyz) is installed on your Home Assistant instance.
2. Click the button below to add this repository to HACS:

   [![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=dgsharpe&repository=hass-homebee&category=integration)

   Alternatively, add it manually: HACS → Integrations → ⋮ → **Custom repositories**, enter `https://github.com/dgsharpe/hass-homebee`, and set the category to **Integration**.
3. Find **HomeBee** in the HACS integrations list and click **Install**.
4. Restart Home Assistant (Settings → System → Power → Restart).
5. Add the integration: **Settings → Devices & Services → Add Integration** → search for "HomeBee" → enter your Beeminder username and personal auth token. You can get your auth token by logging in to [Beeminder](https://www.beeminder.com) and visiting [https://www.beeminder.com/api/v1/auth_token.json](https://www.beeminder.com/api/v1/auth_token.json).

## Services

### `homebee.create_charge`

Charge the configured Beeminder account a specified amount.

| Field    | Required | Description                                   |
| -------- | -------- | --------------------------------------------- |
| `amount` | yes      | Amount in USD to charge. Must be at least 1.00. |
| `note`   | no       | Explanation of why the charge was made.       |

Example:

```yaml
action: homebee.create_charge
data:
  amount: 1
  note: "Charged by Home Assistant automation"
```

> Note: this creates a direct charge via Beeminder's [Charge API](https://www.beeminder.com/api#charge), which charges your payment method immediately. Beeminder's minimum charge amount is $1.00.

If a charge fails, the error says which kind of failure it was:

- **"Charge failed"** or **"Invalid Beeminder credentials"**: you were not charged.
- **"The charge may have gone through"**: the request was sent but no clear answer came back (timeout, dropped connection, server error). Check Beeminder before trying again.

HomeBee never retries a charge by itself. An automation that repeats the action after an error can charge you twice.

## Development

Run the tests:

```sh
python -m venv .venv
source .venv/bin/activate
pip install 'aiohttp<3.12' aioresponses pytest pytest-asyncio voluptuous
python -m pytest tests/
```

The test suite uses lightweight stubs of the Home Assistant modules (see `tests/conftest.py`) so it runs without a full Home Assistant installation. If you plan to iterate heavily or publish to HACS, consider switching to [`pytest-homeassistant-custom-component`](https://github.com/MatthewFlamm/pytest-homeassistant-custom-component) for full HA test fixtures.

## License

MIT
