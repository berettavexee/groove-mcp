"""Configuration for groove-mcp."""

from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

CONFIG_DIR = Path.home() / ".config" / "groove-mcp"


class Settings(BaseSettings):
    """Application settings, loaded from environment variables.

    `.env` files are read from `~/.config/groove-mcp/.env`, then from the current
    directory. MCP clients start servers from an arbitrary directory, so the first
    location is the reliable one. Real environment variables always win.
    """

    lastfm_api_key: str = ""
    lastfm_api_secret: str = ""
    listenbrainz_token: str = ""
    genius_access_token: str = ""
    theaudiodb_api_key: str = ""

    cache_db_path: str = "~/.cache/groove-mcp/cache.db"
    cache_enabled: bool = True

    # Comma-separated tool groups to expose; empty means every usable group.
    groove_services: str = ""
    # Return Deezer JSON untouched instead of trimming redundant fields.
    deezer_raw_output: bool = False
    # Overrides the User-Agent sent to every API.
    http_user_agent: str = ""

    model_config = SettingsConfigDict(
        env_file=(CONFIG_DIR / ".env", ".env"), extra="ignore"
    )

    @field_validator("cache_db_path")
    @classmethod
    def _expand_home(cls, value: str) -> str:
        return str(Path(value).expanduser())


settings = Settings()
