"""Tests for the configuration."""

from pathlib import Path

from groove_mcp.config import Settings


def test_home_is_expanded_in_the_cache_path(monkeypatch):
    monkeypatch.setenv("CACHE_DB_PATH", "~/somewhere/cache.db")

    path = Settings(_env_file=None).cache_db_path

    assert path == str(Path.home() / "somewhere" / "cache.db")


def test_default_cache_path(monkeypatch):
    monkeypatch.delenv("CACHE_DB_PATH", raising=False)

    path = Path(Settings(_env_file=None).cache_db_path)

    assert path == Path.home() / ".cache" / "groove-mcp" / "cache.db"
