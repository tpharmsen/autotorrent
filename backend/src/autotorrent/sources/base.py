"""The interface every torrent source implements, plus shared parsing."""

import re
from typing import Protocol

from pydantic import BaseModel

_QUALITY = re.compile(r"\b(2160p|1080p|720p|480p)\b", re.IGNORECASE)
_BRACKETED = re.compile(r"\[.*?\]|\(.*?\)")


class Release(BaseModel):
    name: str
    quality: str | None
    size_bytes: int | None
    seeders: int
    leechers: int
    magnet: str
    info_hash: str
    source: str


class TorrentSource(Protocol):
    name: str

    async def search(self, query: str) -> list[Release]: ...


def parse_quality(title: str) -> str | None:
    match = _QUALITY.search(title)
    return match.group(1).lower() if match else None


def clean_title(title: str) -> str:
    cleaned = _BRACKETED.sub("", title).replace(".", " ").replace("_", " ")
    return " ".join(cleaned.split()) or title
