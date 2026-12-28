"""Scrapes search results from a site that uses the classic result table."""

import re
from urllib.parse import quote

import httpx
from bs4 import BeautifulSoup, Tag

from autotorrent.errors import InvalidInputError, UpstreamError
from autotorrent.magnet import info_hash
from autotorrent.sources.base import Release, clean_title, parse_quality

_SIZE = re.compile(r"Size\s+([\d.]+)\s*([KMGT]?)i?B", re.IGNORECASE)
_UNITS = {"": 0, "K": 1, "M": 2, "G": 3, "T": 4}


def parse_size(text: str) -> int | None:
    match = _SIZE.search(text.replace("\xa0", " "))
    if not match:
        return None
    try:
        return int(float(match.group(1)) * 1024 ** _UNITS[match.group(2).upper()])
    except ValueError:
        return None


def _count(cell: Tag) -> int:
    text = cell.get_text(strip=True)
    return int(text) if text.isdecimal() else 0


def parse_results(html: str, source: str) -> list[Release]:
    releases = []
    for row in BeautifulSoup(html, "html.parser").find_all("tr"):
        title = row.select_one("a.detLink")
        magnet = row.select_one('a[href^="magnet:"]')
        cells = row.find_all("td")
        if not title or not magnet or len(cells) < 2:
            continue
        link = str(magnet["href"])
        try:
            torrent_hash = info_hash(link)
        except InvalidInputError:
            continue
        raw_title = title.get_text(strip=True)
        description = row.select_one("font.detDesc")
        releases.append(
            Release(
                name=clean_title(raw_title),
                quality=parse_quality(raw_title),
                size_bytes=parse_size(description.get_text()) if description else None,
                seeders=_count(cells[-2]),
                leechers=_count(cells[-1]),
                magnet=link,
                info_hash=torrent_hash,
                source=source,
            )
        )
    return releases


class ScraperSource:
    name = "scraper"

    def __init__(self, http: httpx.AsyncClient, url: str) -> None:
        self._http = http
        self._url = url

    async def search(self, query: str) -> list[Release]:
        try:
            response = await self._http.get(
                f"{self._url}/{quote(query, safe='')}",
                headers={"User-Agent": "Mozilla/5.0"},
                follow_redirects=True,
            )
        except httpx.HTTPError as exc:
            raise UpstreamError(f"Scraper source is unreachable: {type(exc).__name__}") from exc
        if not response.is_success:
            raise UpstreamError(f"Scraper source returned {response.status_code}")
        return parse_results(response.text, self.name)
