"""The library: what was downloaded, watch progress and disk usage."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select

from autotorrent.clients.qbittorrent import QBittorrentClient, Torrent
from autotorrent.clients.tmdb import MediaType, TmdbClient
from autotorrent.config import Settings
from autotorrent.db import Database, LibraryItem, utcnow
from autotorrent.errors import InvalidInputError, NotFoundError
from autotorrent.magnet import info_hash
from autotorrent.streaming.ffmpeg import AudioChoice
from autotorrent.streaming.manager import StreamManager, StreamSession

logger = logging.getLogger(__name__)
WATCHED_FRACTION = 0.9


@dataclass(frozen=True)
class MediaRef:
    media_type: MediaType
    tmdb_id: int
    season: int | None = None
    episode: int | None = None

    def __post_init__(self) -> None:
        has_episode = self.season is not None and self.episode is not None
        if (self.media_type == "tv") != has_episode:
            raise InvalidInputError("Season and episode are required for TV, and only for TV")


def episode_tag(season: int | None, episode: int | None) -> str | None:
    return None if season is None or episode is None else f"S{season:02d}E{episode:02d}"


@dataclass(frozen=True)
class LibraryEntry:
    item: LibraryItem
    torrent: Torrent | None  # None if it was removed directly in qBittorrent.


@dataclass(frozen=True)
class LibraryOverview:
    entries: list[LibraryEntry]
    downloads_bytes: int
    stream_cache_bytes: int
    limit_bytes: int | None


class LibraryService:
    def __init__(
        self,
        settings: Settings,
        database: Database,
        client: QBittorrentClient,
        tmdb: TmdbClient,
        streams: StreamManager,
    ) -> None:
        self._settings = settings
        self._db = database
        self._client = client
        self._tmdb = tmdb
        self._streams = streams

    async def add(self, ref: MediaRef, magnet: str, release_name: str) -> LibraryItem:
        torrent_hash = info_hash(magnet)
        detail = await self._tmdb.detail(ref.media_type, ref.tmdb_id)
        await self._client.add(magnet, self._settings.qbittorrent_downloads_dir)
        async with self._db.session() as session:
            item = await session.get(LibraryItem, torrent_hash)
            identity = (ref.media_type, ref.tmdb_id, ref.season, ref.episode)
            changed = item is not None and identity != (
                *(item.media_type, item.tmdb_id),
                *(item.season, item.episode),
            )
            if item is None:
                item = LibraryItem(torrent_hash=torrent_hash, position_seconds=0)
                session.add(item)
            item.media_type, item.tmdb_id, item.season, item.episode = identity
            item.title = detail.title
            item.release_name = release_name
            item.poster_path = detail.poster_path
            item.backdrop_path = detail.backdrop_path
            if changed:  # Another episode from the same season pack.
                item.position_seconds = 0
                item.duration_seconds = None
                item.watched_at = None
        if changed:
            await self._streams.stop(torrent_hash)
        return item

    async def _items(self) -> Sequence[LibraryItem]:
        async with self._db.session() as session:
            query = select(LibraryItem).order_by(LibraryItem.added_at.desc())
            return (await session.scalars(query)).all()

    async def get(self, torrent_hash: str) -> LibraryItem:
        async with self._db.session() as session:
            item = await session.get(LibraryItem, torrent_hash)
        if item is None:
            raise NotFoundError("Not in the library")
        return item

    async def overview(self) -> LibraryOverview:
        torrents = {torrent.hash: torrent for torrent in await self._client.torrents()}
        entries = [
            LibraryEntry(item, torrents.get(item.torrent_hash)) for item in await self._items()
        ]
        return LibraryOverview(
            entries=entries,
            # The full size, because a running download will grow to it.
            downloads_bytes=sum(entry.torrent.size for entry in entries if entry.torrent),
            stream_cache_bytes=await self._streams.output_bytes(),
            limit_bytes=self._settings.max_library_bytes or None,
        )

    async def play(
        self, torrent_hash: str, position: float | None, audio: AudioChoice
    ) -> StreamSession:
        item = await self.get(torrent_hash)
        if position is None:
            position = 0 if item.watched_at else item.position_seconds
        return await self._streams.play(
            torrent_hash, position, episode_tag(item.season, item.episode), audio
        )

    async def save_progress(
        self, torrent_hash: str, position: float, duration: float | None
    ) -> LibraryItem:
        async with self._db.session() as session:
            item = await session.get(LibraryItem, torrent_hash)
            if item is None:
                raise NotFoundError("Not in the library")
            item.position_seconds = position
            item.duration_seconds = duration or item.duration_seconds
            item.last_watched_at = utcnow()
            finished = bool(
                item.duration_seconds and position >= item.duration_seconds * WATCHED_FRACTION
            )
            # Starting over makes it unwatched again, which protects it from cleanup.
            item.watched_at = (item.watched_at or utcnow()) if finished else None
        return item

    async def delete(self, torrent_hash: str) -> None:
        await self.get(torrent_hash)
        await self._streams.stop(torrent_hash)
        await self._client.delete(torrent_hash)
        async with self._db.session() as session:
            item = await session.get(LibraryItem, torrent_hash)
            if item is not None:
                await session.delete(item)

    async def delete_all(self) -> int:
        items = await self._items()
        for item in items:
            await self.delete(item.torrent_hash)
        return len(items)

    async def enforce_limit(self) -> list[str]:
        """Delete the oldest watched items until usage fits the limit.

        Unwatched items and items being streamed are never deleted.
        """
        overview = await self.overview()
        if overview.limit_bytes is None:
            return []
        excess = overview.downloads_bytes + overview.stream_cache_bytes - overview.limit_bytes
        candidates = sorted(
            (
                (entry.item.watched_at, entry.item.torrent_hash, entry.torrent.size)
                for entry in overview.entries
                if entry.item.watched_at
                and entry.torrent
                and not self._streams.is_active(entry.item.torrent_hash)
            ),
        )
        deleted = []
        for _, torrent_hash, size in candidates:
            if excess <= 0:
                break
            logger.info("Over the disk limit, deleting watched item %s", torrent_hash)
            await self.delete(torrent_hash)
            deleted.append(torrent_hash)
            excess -= size
        if excess > 0:
            logger.warning("Still %d bytes over the limit; nothing else is watched", excess)
        return deleted
