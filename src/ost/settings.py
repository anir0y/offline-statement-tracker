from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    home: Path
    db_path: Path
    pass_conf: Path
    user_conf: Path
    categories_conf: Path
    llm_conf: Path

    @classmethod
    def load(cls) -> "Settings":
        home = Path(os.environ.get("OST_HOME", Path.cwd())).resolve()
        return cls(
            home=home,
            db_path=home / "data" / "statements.db",
            pass_conf=home / "config" / "pass.conf",
            user_conf=home / "config" / "user.conf",
            categories_conf=home / "config" / "categories.yml",
            llm_conf=home / "config" / "llm.conf",
        )
