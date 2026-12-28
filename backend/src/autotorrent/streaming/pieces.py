"""Works out which bytes of a partially downloaded file are safe to read."""

import asyncio
import time
from collections.abc import Sequence
from dataclasses import dataclass

from autotorrent.clients.qbittorrent import PIECE_DOWNLOADED, QBittorrentClient, TorrentFile
from autotorrent.errors import UpstreamError


class DownloadStalledError(UpstreamError):
    pass


@dataclass(frozen=True)
class FileLayout:
    """Where a file sits in its torrent's pieces.

    In multi-file torrents a file usually starts partway through a piece.
    `offset` is that distance, or None if it could not be determined, in which
    case every estimate below is rounded in the safe direction.
    """

    size: int
    piece_size: int
    first_piece: int
    last_piece: int
    offset: int | None

    @classmethod
    def of(cls, files: Sequence[TorrentFile], target: TorrentFile, piece_size: int) -> FileLayout:
        first, last = target.piece_range
        start = 0
        for file in files:
            if file is target:
                break
            start += file.size
        consistent = start // piece_size == first
        return cls(target.size, piece_size, first, last, start % piece_size if consistent else None)

    def readable_until(self, downloaded: Sequence[bool], start: int) -> int:
        """End (exclusive) of the downloaded run that begins at byte `start`."""
        if start >= self.size:
            return self.size
        piece = self.first_piece + (start + (self.offset or 0)) // self.piece_size
        offset = self.piece_size - 1 if self.offset is None else self.offset
        end = start
        while piece <= self.last_piece and piece < len(downloaded) and downloaded[piece]:
            piece += 1
            end = (piece - self.first_piece) * self.piece_size - offset
        if piece > self.last_piece:
            return self.size
        return min(max(end, start), self.size)


class DownloadTracker:
    """Polls piece states on demand and lets readers wait for data."""

    def __init__(
        self,
        client: QBittorrentClient,
        torrent_hash: str,
        layout: FileLayout,
        stall_timeout: float,
        poll_interval: float = 1.0,
    ) -> None:
        self._client = client
        self._hash = torrent_hash
        self._layout = layout
        self._stall_timeout = stall_timeout
        self._poll_interval = poll_interval
        self._lock = asyncio.Lock()
        self._latest: list[bool] = []
        self._confirmed: list[bool] = []
        self._polled_at = 0.0
        self._progress_at = time.monotonic()
        self.stalled = False

    async def _refresh(self) -> None:
        async with self._lock:
            now = time.monotonic()
            if self._polled_at and now - self._polled_at < self._poll_interval:
                return
            states = await self._client.piece_states(self._hash)
            downloaded = [state == PIECE_DOWNLOADED for state in states]
            if sum(downloaded) > sum(self._latest):
                self._progress_at = now
            # qBittorrent can report a piece shortly before it is written to
            # disk, so a piece only counts once two polls in a row include it.
            if len(self._latest) == len(downloaded):
                self._confirmed = [a and b for a, b in zip(self._latest, downloaded, strict=True)]
            self._latest = downloaded
            self._polled_at = now

    async def readable_until(self, start: int) -> int:
        end = self._layout.readable_until(self._confirmed, start)
        if end <= start < self._layout.size:
            await self._refresh()
            end = self._layout.readable_until(self._confirmed, start)
        return end

    async def buffered(self) -> int:
        """Contiguous bytes available from the start of the file."""
        await self._refresh()
        return self._layout.readable_until(self._confirmed, 0)

    def check_stalled(self) -> None:
        if time.monotonic() - self._progress_at > self._stall_timeout:
            self.stalled = True
            raise DownloadStalledError("The download stalled. Try a release with more seeders.")

    async def wait_readable(self, start: int) -> int:
        """Wait until byte `start` can be read; return the end of that run."""
        while (end := await self.readable_until(start)) <= start:
            self.check_stalled()
            await asyncio.sleep(self._poll_interval)
        return end
