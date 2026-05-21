from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from ._logging import get as _log
from .config_loader import PasswordRule, UserConf, resolve_password
from .models import Transaction
from .parsers.registry import autoload_parsers, detect_bank, get_parser
from .pdf_utils import WrongPasswordError, unlock_and_extract

_logger = _log()


@dataclass
class IngestResult:
    bank: str
    last4: str | None
    transactions: list[Transaction]
    file_hash: str
    used_password: bool


def _file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()[:32]


def _candidate_passwords(rules: list[PasswordRule]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for r in rules:
        for p in (r.password, r.default):
            if p and p not in seen:
                seen.add(p)
                out.append(p)
    return out


def ingest_pdf(path: Path, *, passwords: list[PasswordRule], user: UserConf) -> IngestResult:
    """Unlock a PDF (trying any necessary password), detect the bank, route to the right parser."""
    autoload_parsers()
    path = Path(path)

    pages: list[str] | None = None
    used_pwd = False

    # 1. Try without password first (some statements aren't encrypted).
    try:
        pages = unlock_and_extract(path, password=None)
    except WrongPasswordError:
        pages = None

    # 2. Walk the configured passwords.
    if pages is None:
        for candidate in _candidate_passwords(passwords):
            try:
                pages = unlock_and_extract(path, password=candidate)
                used_pwd = True
                break
            except WrongPasswordError:
                continue

    if pages is None:
        raise WrongPasswordError(
            f"Could not unlock {path.name} with any configured password. "
            "Check config/pass.conf."
        )

    text = "\n".join(pages)
    if not text.strip():
        _logger.warning("PDF %s produced no extractable text", path.name)
        return IngestResult(
            bank="GENERIC", last4=None, transactions=[],
            file_hash=_file_hash(path), used_password=used_pwd,
        )
    bank, last4 = detect_bank(text)

    # 3. If we have a more specific password (bank+last4 known now), try it for canonical extraction.
    specific = resolve_password(passwords, bank=bank, last4=last4)
    if specific and used_pwd:
        try:
            pages = unlock_and_extract(path, password=specific)
            text = "\n".join(pages)
        except WrongPasswordError:
            pass  # fall back to what we already have

    account = user.find_account(bank=bank, last4=last4)
    parser = get_parser(bank)
    try:
        txns = parser.parse(pages, account=account, source_file=path.name)
    except Exception:  # noqa: BLE001
        _logger.exception("Parser %s failed on %s — returning zero transactions", bank, path.name)
        txns = []

    _logger.info("Ingested %s · bank=%s · last4=%s · txns=%d", path.name, bank, last4, len(txns))
    return IngestResult(
        bank=bank,
        last4=last4,
        transactions=txns,
        file_hash=_file_hash(path),
        used_password=used_pwd,
    )
