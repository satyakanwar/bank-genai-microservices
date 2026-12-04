"""Function-calling tool: get_recent_transactions(account_id).

The model can only REQUEST the tool. This service decides whether to run it:
* the account must belong to the authenticated user (checked with account-service);
* transaction-service is queried with the authenticated user's id (double scoping);
* only minimal fields are returned to the model; counterparty numbers are masked;
* there is no tool that moves money -- the LLM can never execute transactions.
"""
from __future__ import annotations

import json

from app.config import settings
from app.core.http_client import call_service

TOOLS = [{
    "type": "function",
    "function": {
        "name": "get_recent_transactions",
        "description": ("Fetch the most recent transactions (newest first) for ONE of the authenticated "
                        "customer's own accounts. Use the account_id values listed in the conversation."),
        "parameters": {
            "type": "object",
            "properties": {
                "account_id": {"type": "integer", "description": "Internal id of the customer's own account"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 10, "default": 3,
                          "description": "How many recent transactions to fetch"},
            },
            "required": ["account_id"],
            "additionalProperties": False,
        },
    },
}]
ALLOWED_TOOLS = {"get_recent_transactions"}


class ToolAccessDenied(Exception):
    pass


class ToolInputError(Exception):
    pass


def _mask(n: str | None) -> str | None:
    return f"XXXX{n[-4:]}" if n else None


async def list_user_accounts(user_id: int) -> list[dict]:
    r = await call_service("GET", f"{settings.account_service_url}/internal/accounts/by-owner/{user_id}",
                           service="account-service")
    r.raise_for_status()
    return r.json()


async def assert_owner(user_id: int, account_id: int) -> dict:
    r = await call_service("GET", f"{settings.account_service_url}/internal/accounts/{account_id}",
                           service="account-service")
    if r.status_code == 404 or (r.status_code == 200 and r.json()["owner_user_id"] != user_id):
        # same message for "not found" and "not yours": never confirm another customer's account exists
        raise ToolAccessDenied("Account not found for this customer")
    r.raise_for_status()
    return r.json()


def parse_args(raw: str) -> dict:
    try:
        args = json.loads(raw or "{}")
    except json.JSONDecodeError:
        raise ToolInputError("Arguments are not valid JSON")
    if not isinstance(args, dict) or set(args) - {"account_id", "limit"}:
        raise ToolInputError("Unexpected arguments")
    try:
        account_id = int(args["account_id"])
        limit = int(args.get("limit", 3))
    except (KeyError, TypeError, ValueError):
        raise ToolInputError("account_id must be an integer")
    return {"account_id": account_id, "limit": max(1, min(limit, 10))}


async def get_recent_transactions(user_id: int, account_id: int, limit: int = 3) -> dict:
    account = await assert_owner(user_id, account_id)
    r = await call_service("GET", f"{settings.transaction_service_url}/internal/transactions/recent",
                           params={"user_id": user_id, "account_id": account_id, "limit": limit},
                           service="transaction-service")
    r.raise_for_status()
    items = [{"date": e["created_at"][:19].replace("T", " "), "type": e["category"],
              "direction": "money in" if e["entry_type"] == "CREDIT" else "money out",
              "amount_inr": e["amount"], "balance_after_inr": e["balance_after"],
              "counterparty_account": _mask(e.get("counterparty_account_number")),
              "description": e.get("description")} for e in r.json()]
    return {"account": {"account_id": account_id, "account_type": account["account_type"],
                        "account_number": _mask(account["account_number"]), "currency": account["currency"]},
            "transactions": items, "count": len(items)}
