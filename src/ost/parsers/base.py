from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import Account, Transaction


class Parser(ABC):
    bank_code: str = "GENERIC"

    @abstractmethod
    def parse(
        self,
        pages: list[str],
        *,
        account: Account | None,
        source_file: str,
    ) -> list[Transaction]:
        ...
