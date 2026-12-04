from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

PHONE_RE = re.compile(r"^(\+91)?[6-9]\d{9}$")


def _validate_phone(v: str) -> str:
    v = v.replace(" ", "").replace("-", "")
    if not PHONE_RE.match(v):
        raise ValueError("Phone must be a valid 10-digit Indian mobile number")
    return v


class CustomerCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str
    date_of_birth: date
    address_line: str = Field(min_length=3, max_length=255)
    city: str = Field(min_length=2, max_length=80)
    postal_code: str = Field(pattern=r"^\d{6}$")

    _phone = field_validator("phone")(classmethod(lambda cls, v: _validate_phone(v)))

    @field_validator("date_of_birth")
    @classmethod
    def adult(cls, v: date) -> date:
        today = date.today()
        age = today.year - v.year - ((today.month, today.day) < (v.month, v.day))
        if age < 18:
            raise ValueError("Customer must be at least 18 years old")
        if age > 120:
            raise ValueError("Invalid date of birth")
        return v


class CustomerUpdate(BaseModel):
    phone: str | None = None
    address_line: str | None = Field(default=None, min_length=3, max_length=255)
    city: str | None = Field(default=None, min_length=2, max_length=80)
    postal_code: str | None = Field(default=None, pattern=r"^\d{6}$")

    @field_validator("phone")
    @classmethod
    def phone_ok(cls, v: str | None) -> str | None:
        return None if v is None else _validate_phone(v)


class KycUpdate(BaseModel):
    kyc_status: Literal["PENDING", "VERIFIED", "REJECTED"]
    kyc_remarks: str | None = Field(default=None, max_length=255)


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    full_name: str
    email: str
    phone: str
    date_of_birth: date
    address_line: str
    city: str
    postal_code: str
    kyc_status: str
    kyc_remarks: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
