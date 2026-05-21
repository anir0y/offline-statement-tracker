from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .models import Account, UserProfile


@dataclass(frozen=True)
class PasswordRule:
    bank: str | None
    last4: str | None
    password: str | None
    default: str | None = None


def load_passwords(path: Path) -> list[PasswordRule]:
    data = yaml.safe_load(Path(path).read_text()) or {}
    out: list[PasswordRule] = []
    for row in data.get("passwords", []):
        if "default" in row and row.get("default"):
            out.append(PasswordRule(bank=None, last4=None, password=None, default=row["default"]))
            continue
        out.append(PasswordRule(
            bank=row.get("bank"),
            last4=str(row["last4"]) if row.get("last4") is not None else None,
            password=row.get("password"),
        ))
    return out


def resolve_password(rules: list[PasswordRule], *, bank: str, last4: str | None) -> str | None:
    for r in rules:
        if r.bank == bank and r.last4 == last4 and r.password:
            return r.password
    for r in rules:
        if r.bank == bank and r.last4 is None and r.password:
            return r.password
    for r in rules:
        if r.bank is None and r.last4 == last4 and r.password:
            return r.password
    for r in rules:
        if r.default:
            return r.default
    return None


@dataclass
class UserConf:
    profile: UserProfile
    accounts: list[Account] = field(default_factory=list)

    @property
    def internal_account_numbers(self) -> set[str]:
        return {a.account_number for a in self.accounts if a.account_number}

    @property
    def internal_card_last4(self) -> set[str]:
        return {a.card_number_last4 for a in self.accounts if a.card_number_last4}

    def find_account(self, *, bank: str, last4: str | None) -> Account | None:
        if last4 is None:
            return None
        for a in self.accounts:
            if a.bank != bank:
                continue
            if a.effective_last4 == last4:
                return a
        return None


def load_user_conf(path: Path) -> UserConf:
    data = yaml.safe_load(Path(path).read_text()) or {}
    return UserConf(
        profile=UserProfile(**data["user"]),
        accounts=[Account(**a) for a in data.get("accounts", [])],
    )
