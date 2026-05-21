from pathlib import Path

from ost.settings import Settings


def test_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("OST_HOME", str(tmp_path))
    s = Settings.load()
    assert s.home == tmp_path
    assert s.db_path == tmp_path / "data" / "statements.db"
    assert s.pass_conf == tmp_path / "config" / "pass.conf"
    assert s.user_conf == tmp_path / "config" / "user.conf"
    assert s.categories_conf == tmp_path / "config" / "categories.yml"
    assert s.llm_conf == tmp_path / "config" / "llm.conf"


def test_uses_cwd_when_unset(monkeypatch, tmp_path):
    monkeypatch.delenv("OST_HOME", raising=False)
    monkeypatch.chdir(tmp_path)
    s = Settings.load()
    assert s.home == tmp_path
