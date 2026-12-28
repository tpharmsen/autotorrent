import httpx
import pytest

from autotorrent.config import Settings
from autotorrent.errors import InvalidInputError, UpstreamError
from autotorrent.magnet import info_hash
from autotorrent.sources.base import Release
from autotorrent.sources.scraper import ScraperSource, parse_results, parse_size
from autotorrent.sources.service import SourceService
from autotorrent.sources.torznab import TorznabSource, parse_feed

HASH = "0123456789abcdef0123456789abcdef01234567"
ROW = f"""<table><tr><th>Name</th></tr><tr><td></td><td>
<a class="detLink" href="/t/1">Open.Film.2010.1080p.WEB</a>
<a href="magnet:?xt=urn:btih:{HASH.upper()}&dn=x">m</a>
<font class="detDesc">Uploaded 01-01, Size 1.50&nbsp;GiB, ULed by x</font></td>
<td>12</td><td>3</td></tr>
<tr><td><a class="detLink" href="/t/2">No magnet</a></td><td>1</td><td>1</td></tr></table>"""


def feed(items: str) -> bytes:
    return (
        '<?xml version="1.0"?><rss xmlns:torznab="http://torznab.com/schemas/2015/feed">'
        f"<channel>{items}</channel></rss>"
    ).encode()


def test_scraper_parsing() -> None:
    [release] = parse_results(ROW, "scraper")
    assert release.name == "Open Film 2010 1080p WEB"
    assert release.quality == "1080p"
    assert release.size_bytes == int(1.5 * 1024**3)
    assert (release.seeders, release.leechers, release.info_hash) == (12, 3, HASH)


def test_size_parsing() -> None:
    assert parse_size("Size 700 MiB") == 700 * 1024**2
    assert parse_size("Size 1.2.3 GiB") is None
    assert parse_size("nothing") is None


def test_torznab_builds_magnet_from_hash_and_skips_unusable_items() -> None:
    [release] = parse_feed(
        feed(
            f"<item><title>Film 720p</title><size>1000</size><link>http://x/1</link>"
            f'<torznab:attr name="infohash" value="{HASH}"/>'
            '<torznab:attr name="seeders" value="5"/><torznab:attr name="peers" value="8"/></item>'
            "<item><title>Only a file</title><link>http://x/2.torrent</link></item>"
        ),
        "torznab",
    )
    assert info_hash(release.magnet) == HASH
    assert (release.seeders, release.leechers, release.size_bytes) == (5, 3, 1000)


def test_torznab_errors() -> None:
    with pytest.raises(UpstreamError, match="Bad key"):
        parse_feed(b'<error code="100" description="Bad key"/>', "torznab")
    with pytest.raises(UpstreamError):
        parse_feed(b"<html>", "torznab")
    bomb = b'<!DOCTYPE a [<!ENTITY b "c">]><a>&b;</a>'
    with pytest.raises(UpstreamError):
        parse_feed(bomb, "torznab")


@pytest.mark.parametrize("magnet", ["", "http://x", "magnet:?dn=x", "magnet:?xt=urn:btih:zz"])
def test_bad_magnets(magnet: str) -> None:
    with pytest.raises(InvalidInputError):
        info_hash(magnet)


def test_base32_magnet() -> None:
    assert info_hash("magnet:?xt=urn:btih:" + "A" * 32) == "0" * 40


class Stub:
    def __init__(self, name: str, seeders: int | None) -> None:
        self.name = name
        self.seeders = seeders

    async def search(self, query: str) -> list[Release]:
        if self.seeders is None:
            raise UpstreamError("down")
        return [
            release.model_copy(update={"seeders": self.seeders, "source": self.name})
            for release in parse_results(ROW, self.name)
        ]


async def test_merging_sources() -> None:
    [release] = await SourceService([Stub("a", 1), Stub("down", None), Stub("b", 9)]).search("x")
    assert (release.source, release.seeders) == ("b", 9)
    with pytest.raises(UpstreamError):
        await SourceService([Stub("down", None)]).search("x")


async def test_scraper_escapes_the_query() -> None:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.raw_path)
        return httpx.Response(200, text=ROW)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        await ScraperSource(http, "http://s/search").search("AC/DC ?x")
    assert seen == [b"/search/AC%2FDC%20%3Fx"]


async def test_torznab_search_sends_the_api_key_and_parses_the_feed() -> None:
    request: httpx.Request | None = None
    item = f'<item><title>720p</title><torznab:attr name="infohash" value="{HASH}"/></item>'

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal request
        request = req
        return httpx.Response(200, content=feed(item))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        [release] = await TorznabSource(http, "http://s/1/api", "k-123").search("AC/DC")
    assert request is not None
    assert request.url.query == b"t=search&q=AC%2FDC&cat=2000%2C5000&apikey=k-123"
    assert release.info_hash == HASH


async def test_torznab_search_reports_failures() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(UpstreamError, match="401"):
            await TorznabSource(http, "http://s/1/api", "bad").search("x")


def test_source_settings(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    values = settings.model_dump()
    assert Settings(_env_file=None, **{**values, "sources": "scraper"}).sources == ("scraper",)
    with pytest.raises(ValueError, match="TORZNAB_URL"):
        Settings(_env_file=None, **{**values, "sources": "scraper, torznab"})
