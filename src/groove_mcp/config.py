"""Configuration for groove-mcp."""

from pathlib import Path

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings, loaded from environment variables."""

    lastfm_api_key: str = ""
    lastfm_api_secret: str = ""
    listenbrainz_token: str = ""
    genius_access_token: str = ""
    theaudiodb_api_key: str = ""
    cache_db_path: str = str(Path.home() / ".cache" / "groove-mcp" / "cache.db")
    cache_enabled: bool = True

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
