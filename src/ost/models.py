from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Account(BaseModel):
    id: str
    type: Literal["bank", "card"]
    bank: str
    account_number: str | None = None
    card_number_last4: str | None = None
    last4: str | None = None
    name_on_account: str | None = None
    nickname: str | None = None

    @property
    def effective_last4(self) -> str | None:
        if self.last4:
            return self.last4
        if self.card_number_last4:
            return self.card_number_last4
        if self.account_number and len(self.account_number) >= 4:
            return self.account_number[-4:]
        return None


class UserProfile(BaseModel):
    full_name: str
    dob: date | None = None
    pan: str | None = None
    mobile: str | None = None


class Transaction(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    id: str
    account_id: str
    txn_date: date
    posted_date: date | None = None
    amount: Decimal
    currency: str = "INR"
    description: str
    merchant: str | None = None
    reference: str | None = None
    utr: str | None = None
    balance_after: Decimal | None = None
    category: str | None = None
    raw_row: dict = Field(default_factory=dict)
    source_file: str
    source_page: int | None = None
    is_duplicate: bool = False
    duplicate_of: str | None = None
    dedup_reason: str | None = None

    @classmethod
    def from_fields(cls, **kwargs) -> "Transaction":
        # Quantize amounts to 2dp so '−250' and '−250.00' produce the same id.
        from decimal import Decimal as _D
        amt = kwargs["amount"]
        if not isinstance(amt, _D):
            amt = _D(str(amt))
        kwargs["amount"] = amt.quantize(_D("0.01"))
        bal = kwargs.get("balance_after")
        if bal is not None:
            if not isinstance(bal, _D):
                bal = _D(str(bal))
            kwargs["balance_after"] = bal.quantize(_D("0.01"))
        # Truncate / sanitize description.
        desc = (kwargs.get("description") or "").strip()
        kwargs["description"] = desc[:2000]
        seed = "|".join([
            str(kwargs["account_id"]),
            str(kwargs["txn_date"]),
            str(kwargs["amount"]),
            str(kwargs.get("reference") or ""),
            desc,
        ])
        kwargs["id"] = hashlib.sha256(seed.encode()).hexdigest()[:16]
        return cls(**kwargs)
