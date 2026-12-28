"""Searches every enabled source and merges the results."""

import asyncio
import logging
from collections.abc import Sequence

from autotorrent.errors import AutoTorrentError, UpstreamError
from autotorrent.sources.base import Release, TorrentSource

logger = logging.getLogger(__name__)


class SourceService:
    def __init__(self, sources: Sequence[TorrentSource]) -> None:
        self._sources = sources

    async def search(self, query: str) -> list[Release]:
        """One failing source is logged; only all of them failing is an error."""
        outcomes = await asyncio.gather(
            *(source.search(query) for source in self._sources), return_exceptions=True
        )
        best: dict[str, Release] = {}
        failures = 0
        for source, outcome in zip(self._sources, outcomes, strict=True):
            if isinstance(outcome, AutoTorrentError):
                failures += 1
                logger.warning("Source %s failed: %s", source.name, outcome)
                continue
            if isinstance(outcome, BaseException):
                raise outcome
            for release in outcome:
                known = best.get(release.info_hash)
                if known is None or release.seeders > known.seeders:
                    best[release.info_hash] = release
        if self._sources and failures == len(self._sources):
            raise UpstreamError("No torrent source could be reached")
        return sorted(best.values(), key=lambda release: release.seeders, reverse=True)
