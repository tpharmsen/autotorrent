"""Torznab client, the search API offered by Prowlarr and Jackett."""

import logging
from xml.etree.ElementTree import Element, ParseError

import httpx
from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from autotorrent.errors import InvalidInputError, UpstreamError
from autotorrent.magnet import build_magnet, info_hash, normalize_hash
from autotorrent.sources.base import Release, clean_title, parse_quality

logger = logging.getLogger(__name__)
_ATTR = "{http://torznab.com/schemas/2015/feed}attr"


def _int(value: str | None) -> int | None:
    return int(value) if value and value.isdecimal() else None


def _magnet(item: Element, attrs: dict[str, str], title: str) -> tuple[str, str] | None:
    """Find a magnet and its hash, building one from the hash if needed."""
    enclosure = item.find("enclosure")
    candidates = (
        attrs.get("magneturl"),
        item.findtext("link"),
        item.findtext("guid"),
        enclosure.get("url") if enclosure is not None else None,
    )
    for candidate in candidates:
        if candidate and candidate.startswith("magnet:"):
            try:
                return candidate, info_hash(candidate)
            except InvalidInputError:
                continue
    torrent_hash = normalize_hash(attrs.get("infohash", ""))
    return (build_magnet(torrent_hash, title), torrent_hash) if torrent_hash else None


def parse_feed(xml: bytes, source: str) -> list[Release]:
    try:
        root: Element = fromstring(xml)
    except (ParseError, DefusedXmlException) as exc:
        raise UpstreamError("Torznab source returned invalid XML") from exc
    if root.tag == "error":
        raise UpstreamError(f"Torznab error: {root.get('description', 'unknown')}")

    releases = []
    skipped = 0
    for item in root.iter("item"):
        title = item.findtext("title") or ""
        attrs = {a.get("name", "").lower(): a.get("value", "") for a in item.findall(_ATTR)}
        found = _magnet(item, attrs, title)
        if not title or not found:
            skipped += 1
            continue
        magnet, torrent_hash = found
        seeders = _int(attrs.get("seeders")) or 0
        releases.append(
            Release(
                name=clean_title(title),
                quality=parse_quality(title),
                size_bytes=_int(item.findtext("size")) or _int(attrs.get("size")),
                seeders=seeders,
                # Torznab's "peers" counts seeders and leechers together.
                leechers=max((_int(attrs.get("peers")) or 0) - seeders, 0),
                magnet=magnet,
                info_hash=torrent_hash,
                source=source,
            )
        )
    if skipped:
        logger.info("Skipped %d Torznab results without a magnet or info hash", skipped)
    return releases


class TorznabSource:
    name = "torznab"

    def __init__(self, http: httpx.AsyncClient, url: str, api_key: str) -> None:
        self._http = http
        self._url = url
        self._api_key = api_key

    async def search(self, query: str) -> list[Release]:
        try:
            response = await self._http.get(
                self._url,
                params={"t": "search", "q": query, "cat": "2000,5000", "apikey": self._api_key},
            )
        except httpx.HTTPError as exc:
            raise UpstreamError(f"Torznab source is unreachable: {type(exc).__name__}") from exc
        if not response.is_success:
            raise UpstreamError(f"Torznab source returned {response.status_code}")
        return parse_feed(response.content, self.name)
