from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Amount = Annotated[Decimal, Field(gt=0, max_digits=15, decimal_places=2)]


class AccountCreate(BaseModel):
    account_type: Literal["SAVINGS", "CURRENT"]


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    account_number: str
    owner_user_id: int
    customer_id: int
    account_type: str
    currency: str
    balance: Decimal
    status: str
    created_at: datetime | None = None


class BalanceOut(BaseModel):
    account_id: int
    account_number: str
    balance: Decimal
    currency: str


class MovementRequest(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=64)
    movement_type: Literal["DEPOSIT", "WITHDRAWAL", "TRANSFER"]
    amount: Amount
    source_account_id: int | None = None
    dest_account_id: int | None = None

    @model_validator(mode="after")
    def check_accounts(self):
        t = self.movement_type
        if t == "DEPOSIT" and not self.dest_account_id:
            raise ValueError("DEPOSIT requires dest_account_id")
        if t == "WITHDRAWAL" and not self.source_account_id:
            raise ValueError("WITHDRAWAL requires source_account_id")
        if t == "TRANSFER":
            if not (self.source_account_id and self.dest_account_id):
                raise ValueError("TRANSFER requires source and destination accounts")
            if self.source_account_id == self.dest_account_id:
                raise ValueError("Cannot transfer to the same account")
        return self


class MovementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    idempotency_key: str
    movement_type: str
    amount: Decimal
    source_account_id: int | None
    dest_account_id: int | None
    source_balance_after: Decimal | None
    dest_balance_after: Decimal | None
    created_at: datetime | None = None
    replayed: bool = False
