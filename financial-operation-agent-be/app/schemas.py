from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .models import CaseType, Role

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class _Strict(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class CreateCase(_Strict):
    case_type: CaseType
    customer_name: str = Field(min_length=2, max_length=120)
    customer_ref: str = Field(min_length=2, max_length=80)
    transaction_id: str | None = Field(default=None, max_length=80)
    amount: Decimal = Field(gt=0, le=Decimal("1000000000000"), max_digits=18, decimal_places=2)
    currency: Literal["VND", "USD"] = "VND"
    description: str = Field(min_length=10, max_length=5000)

    @field_validator("transaction_id")
    @classmethod
    def empty_to_none(cls, value: str | None) -> str | None:
        return value or None

    @model_validator(mode="after")
    def whole_dong(self) -> CreateCase:
        if self.currency == "VND" and self.amount != self.amount.to_integral_value():
            raise ValueError("VND amounts must be whole numbers")
        return self


class Decision(_Strict):
    decision: Literal["approved", "rejected", "escalated", "closed"]
    note: str = Field(default="", max_length=1000)
    # The case version the person was looking at; a newer version means someone else acted first.
    version: int = Field(ge=1)


class Analyse(_Strict):
    version: int | None = Field(default=None, ge=1)


class _Credentials(BaseModel):
    # Passwords are used exactly as typed, so whitespace is not stripped here.
    model_config = ConfigDict(extra="forbid")

    @field_validator("email", "name", mode="before", check_fields=False)
    @classmethod
    def strip_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("email", check_fields=False)
    @classmethod
    def lower_email(cls, value: str) -> str:
        return value.lower()


class Register(_Credentials):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(max_length=160, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=8, max_length=128)


class Login(_Credentials):
    email: str = Field(max_length=160)
    password: str = Field(min_length=1, max_length=128)


class UserUpdate(_Strict):
    role: Role | None = None
    is_active: bool | None = None


class ChangePassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=10, max_length=128)


class CreateUser(_Credentials):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(max_length=160, pattern=EMAIL_PATTERN)
    role: Role
    # Temporary password; the user must change it at first sign-in.
    password: str = Field(min_length=10, max_length=128)


class ResetPassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=10, max_length=128)
