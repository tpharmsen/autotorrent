"""All configuration comes from the environment and is validated once at startup."""

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class EncoderChoice(StrEnum):
    AUTO = "auto"
    NVENC = "nvenc"
    CPU = "cpu"


class SourceName(StrEnum):
    SCRAPER = "scraper"
    TORZNAB = "torznab"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AUTOTORRENT_", extra="ignore")

    # Auth. The hash format is unchanged, so an existing hash keeps working.
    password_hash: SecretStr
    session_secret: SecretStr = Field(min_length=32)
    session_ttl_seconds: int = Field(default=8 * 60 * 60, gt=0)
    cookie_secure: bool = True
    # Browser-visible origin, e.g. https://host.tailnet.ts.net. When unset, the
    # Origin header is compared with the Host header instead.
    public_origin: str | None = None

    # Storage
    data_dir: Path = Path("/data")
    # Where this app sees the downloads, and where qBittorrent sees the same folder.
    downloads_dir: Path = Path("/downloads")
    qbittorrent_downloads_dir: str = "/downloads"
    # 0 disables automatic cleanup.
    max_library_gb: float = Field(default=0, ge=0)
    cleanup_interval_seconds: int = Field(default=300, gt=0)

    qbittorrent_url: str = "http://localhost:8080"
    qbittorrent_username: str = "admin"
    qbittorrent_password: SecretStr

    tmdb_token: SecretStr
    tmdb_url: str = "https://api.themoviedb.org/3"
    tmdb_language: str = "en-US"

    sources: Annotated[tuple[SourceName, ...], NoDecode] = (SourceName.SCRAPER,)
    scraper_url: str | None = None
    torznab_url: str | None = None
    torznab_api_key: SecretStr | None = None

    encoder: EncoderChoice = EncoderChoice.AUTO
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    initial_buffer_mb: int = Field(default=16, gt=0)
    stall_timeout_seconds: float = Field(default=180, gt=0)

    frontend_dir: Path | None = None
    log_level: str = "INFO"

    @field_validator("sources", mode="before")
    @classmethod
    def _split_sources(cls, value: object) -> object:
        if isinstance(value, str):
            return tuple(part.strip() for part in value.split(",") if part.strip())
        return value

    @field_validator("public_origin", "qbittorrent_url", "tmdb_url", "scraper_url", "torznab_url")
    @classmethod
    def _strip_slash(cls, value: str | None) -> str | None:
        return value.rstrip("/") or None if value else None

    @model_validator(mode="after")
    def _sources_are_configured(self) -> Self:
        if SourceName.SCRAPER in self.sources and not self.scraper_url:
            raise ValueError("AUTOTORRENT_SCRAPER_URL is required when 'scraper' is enabled")
        if SourceName.TORZNAB in self.sources and not (self.torznab_url and self.torznab_api_key):
            raise ValueError(
                "AUTOTORRENT_TORZNAB_URL and AUTOTORRENT_TORZNAB_API_KEY are required "
                "when 'torznab' is enabled"
            )
        return self

    @property
    def hls_dir(self) -> Path:
        return self.data_dir / "hls"

    @property
    def database_url(self) -> str:
        return f"sqlite+aiosqlite:///{self.data_dir / 'autotorrent.db'}"

    @property
    def initial_buffer_bytes(self) -> int:
        return self.initial_buffer_mb * 1024 * 1024

    @property
    def max_library_bytes(self) -> int:
        return int(self.max_library_gb * 1024**3)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
