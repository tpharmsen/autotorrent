"""Builds everything the API needs from the settings."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx

from autotorrent.auth import LoginLimiter, PasswordVerifier, SessionSigner
from autotorrent.clients.qbittorrent import QBittorrentClient
from autotorrent.clients.tmdb import TmdbClient
from autotorrent.config import Settings, SourceName
from autotorrent.db import Database
from autotorrent.library import LibraryService
from autotorrent.sources.base import TorrentSource
from autotorrent.sources.scraper import ScraperSource
from autotorrent.sources.service import SourceService
from autotorrent.sources.torznab import TorznabSource
from autotorrent.streaming.ffmpeg import select_encoder
from autotorrent.streaming.manager import StreamManager


@dataclass(frozen=True)
class Services:
    settings: Settings
    passwords: PasswordVerifier
    sessions: SessionSigner
    limiter: LoginLimiter
    qbittorrent: QBittorrentClient
    tmdb: TmdbClient
    sources: SourceService
    streams: StreamManager
    library: LibraryService


def build_sources(settings: Settings, http: httpx.AsyncClient) -> list[TorrentSource]:
    sources: list[TorrentSource] = []
    for name in settings.sources:
        if name is SourceName.SCRAPER and settings.scraper_url:
            sources.append(ScraperSource(http, settings.scraper_url))
        elif name is SourceName.TORZNAB and settings.torznab_url and settings.torznab_api_key:
            key = settings.torznab_api_key.get_secret_value()
            sources.append(TorznabSource(http, settings.torznab_url, key))
    return sources


@asynccontextmanager
async def open_services(settings: Settings) -> AsyncIterator[Services]:
    database = Database(settings.database_url)
    # Torznab proxies query many trackers, so searches can be slow.
    async with httpx.AsyncClient(timeout=httpx.Timeout(30, connect=5)) as http:
        qbittorrent = QBittorrentClient(
            http,
            settings.qbittorrent_url,
            settings.qbittorrent_username,
            settings.qbittorrent_password.get_secret_value(),
        )
        tmdb = TmdbClient(
            http, settings.tmdb_url, settings.tmdb_token.get_secret_value(), settings.tmdb_language
        )
        encoder = await select_encoder(settings.encoder, settings.ffmpeg_path)
        streams = StreamManager(settings, qbittorrent, encoder)
        await streams.start()
        try:
            yield Services(
                settings=settings,
                passwords=PasswordVerifier(settings.password_hash.get_secret_value()),
                sessions=SessionSigner(
                    settings.session_secret.get_secret_value(), settings.session_ttl_seconds
                ),
                limiter=LoginLimiter(),
                qbittorrent=qbittorrent,
                tmdb=tmdb,
                sources=SourceService(build_sources(settings, http)),
                streams=streams,
                library=LibraryService(settings, database, qbittorrent, tmdb, streams),
            )
        finally:
            await streams.close()
            await database.close()
