"""Configuration for groove-mcp."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings, loaded from environment variables."""

    lastfm_api_key: str = ""
    lastfm_api_secret: str = ""
    listenbrainz_token: str = ""

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
