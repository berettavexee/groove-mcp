"""Configuration for groove-mcp."""

import re
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

CONFIG_DIR = Path.home() / ".config" / "groove-mcp"


def music_dir() -> Path:
    """The music folder of the desktop, whatever its language ("~/Musique")."""
    try:
        text = (Path.home() / ".config" / "user-dirs.dirs").read_text()
    except OSError:
        text = ""
    match = re.search(r'^XDG_MUSIC_DIR="\$HOME/(.+)"', text, re.MULTILINE)
    folder = Path.home() / (match[1] if match else "Music")
    return folder if folder.is_dir() else Path.home()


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
    fanarttv_api_key: str = ""
    discogs_token: str = ""

    cache_db_path: str = "~/.cache/groove-mcp/cache.db"
    cache_enabled: bool = True
    cache_max_mb: int = 200  # 0 for no limit

    # Comma-separated tool groups to expose; empty means every usable group.
    groove_services: str = ""
    # Return Deezer JSON untouched instead of trimming redundant fields.
    deezer_raw_output: bool = False
    # Where playlists are written; empty means the music folder of the desktop.
    playlist_dir: str = ""
    # Overrides the User-Agent sent to every API.
    http_user_agent: str = ""

    model_config = SettingsConfigDict(
        env_file=(CONFIG_DIR / ".env", ".env"), extra="ignore"
    )

    @field_validator("cache_db_path", "playlist_dir")
    @classmethod
    def _expand_home(cls, value: str) -> str:
        return value and str(Path(value).expanduser())


settings = Settings()
