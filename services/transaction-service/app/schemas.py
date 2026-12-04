from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

Amount = Annotated[Decimal, Field(gt=0, le=Decimal("10000000"), max_digits=15, decimal_places=2)]
RequestId = Annotated[str, Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_\-]+$")]


class DepositRequest(BaseModel):
    account_id: int
    amount: Amount
    description: str | None = Field(default=None, max_length=140)
    request_id: RequestId | None = Field(default=None, alias="requestId")
    model_config = ConfigDict(populate_by_name=True)


class WithdrawRequest(DepositRequest):
    pass


class TransferRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    request_id: RequestId = Field(alias="requestId")
    source_account_id: int
    dest_account_number: str | None = Field(default=None, pattern=r"^\d{12}$")
    dest_account_id: int | None = None
    amount: Amount
    description: str | None = Field(default=None, max_length=140)

    @model_validator(mode="after")
    def need_destination(self):
        if not self.dest_account_number and not self.dest_account_id:
            raise ValueError("dest_account_number or dest_account_id is required")
        return self


class TransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    request_id: str
    txn_type: str
    status: str
    amount: Decimal
    source_account_id: int | None
    dest_account_id: int | None
    source_account_number: str | None
    dest_account_number: str | None
    description: str | None
    failure_reason: str | None = None
    created_at: datetime | None
    completed_at: datetime | None = None
    source_balance_after: Decimal | None = None
    dest_balance_after: Decimal | None = None
    replayed: bool = False


class LedgerEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    transaction_id: int
    account_id: int
    account_number: str
    entry_type: str
    category: str
    amount: Decimal
    balance_after: Decimal
    counterparty_account_number: str | None
    description: str | None
    created_at: datetime | None


class StatementOut(BaseModel):
    account_id: int
    account_number: str
    from_date: date | None
    to_date: date | None
    opening_balance: Decimal
    closing_balance: Decimal
    total_credits: Decimal
    total_debits: Decimal
    entries: list[LedgerEntryOut]
