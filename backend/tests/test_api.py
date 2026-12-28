"""API tests against simulated TMDB, qBittorrent and scraper servers."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
import respx
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from conftest import PASSWORD
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from test_sources import HASH, ROW

from autotorrent.app import create_app
from autotorrent.config import Settings
from autotorrent.db import Base
from autotorrent.magnet import build_magnet, info_hash
from autotorrent.migrate import migrate

ORIGIN = {"Origin": "http://testserver"}
GB = 1024**3


class World:
    """The outside services, holding torrents by hash."""

    def __init__(self) -> None:
        self.torrents: dict[str, dict[str, Any]] = {}

    def qbittorrent(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v2/")
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        if path == "torrents/add":
            torrent_hash = info_hash(form["urls"])
            self.torrents[torrent_hash] = {
                **{"hash": torrent_hash, "name": "t", "save_path": form["savepath"]},
                **{"size": GB, "completed": GB, "state": "uploading"},
            }
        elif path == "torrents/delete":
            del self.torrents[form["hashes"]]
        elif path == "torrents/info":
            wanted = request.url.params.get("hashes")
            found = [t for h, t in self.torrents.items() if wanted in (None, h)]
            return httpx.Response(200, json=found)
        elif path == "torrents/files":
            return httpx.Response(200, json=[])
        return httpx.Response(200, text="Ok.")

    def tmdb(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/3/")
        if path.endswith("/404"):
            return httpx.Response(404)
        if "season" in path:
            return httpx.Response(200, json={"episodes": [{"episode_number": 1, "name": "One"}]})
        kind = "name" if "tv" in path else "title"
        media = {"id": 1, kind: "Open Film", "release_date": "", "vote_average": 0.0}
        if path.startswith(("trending", "search")):
            return httpx.Response(200, json={"results": [media]})
        seasons = [
            {"season_number": 0, "episode_count": 3},
            {"season_number": 1, "episode_count": 1, "name": "Winter"},
        ]
        return httpx.Response(200, json={**media, "seasons": seasons})


@pytest.fixture
def world() -> Iterator[World]:
    world = World()
    with respx.mock(assert_all_called=False) as router:
        router.route(host="qb.test").mock(side_effect=world.qbittorrent)
        router.route(host="tmdb.test").mock(side_effect=world.tmdb)
        router.route(host="scraper.test").mock(return_value=httpx.Response(200, text=ROW))
        yield world


@pytest.fixture
def anonymous(settings: Settings, world: World, tmp_path: Path) -> Iterator[TestClient]:
    frontend = tmp_path / "frontend"
    (frontend / "assets").mkdir(parents=True)
    (frontend / "index.html").write_text("<title>app</title>")
    settings.frontend_dir = frontend
    settings.cookie_secure = False
    settings.max_library_gb = 2.5
    with TestClient(create_app(settings), headers=ORIGIN) as client:
        yield client


@pytest.fixture
def client(anonymous: TestClient) -> TestClient:
    assert anonymous.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
    return anonymous


def add(client: TestClient, torrent_hash: str = HASH, **extra: Any) -> httpx.Response:
    body = {"media_type": "movie", "tmdb_id": 1, "release_name": "r", **extra}
    return client.post("/api/library", json={**body, "magnet": build_magnet(torrent_hash, "x")})


def test_everything_private_needs_a_login(anonymous: TestClient) -> None:
    schema = anonymous.app.openapi()  # type: ignore[attr-defined]
    public = {"/api/health", "/api/auth/session", "/api/auth/login", "/api/auth/logout"}
    values = {"torrent_hash": HASH, "media_type": "movie", "media_id": 1, "season": 1}
    checked = 0
    for path, methods in schema["paths"].items():
        if path in public:
            continue
        url = path.format(**values, session_id="s", filename="index.m3u8")
        for method in methods:
            assert anonymous.request(method, url).status_code == 401, (method, path)
            checked += 1
    assert checked >= 15


def test_login_and_logout(anonymous: TestClient) -> None:
    assert anonymous.post("/api/auth/login", json={"password": "no"}).status_code == 401
    response = anonymous.post("/api/auth/login", json={"password": PASSWORD})
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert anonymous.get("/api/auth/session").json() == {"authenticated": True}
    anonymous.post("/api/auth/logout")
    assert anonymous.get("/api/auth/session").json() == {"authenticated": False}


def test_cross_site_requests_are_rejected(client: TestClient) -> None:
    for origin in ("http://evil.test", "null", ""):
        assert client.delete("/api/library", headers={"Origin": origin}).status_code == 403


def test_catalog(client: TestClient) -> None:
    assert client.get("/api/trending").json()["tv"][0]["title"] == "Open Film"
    assert client.get("/api/search", params={"q": "a/b"}).status_code == 200
    detail = client.get("/api/media/tv/1").json()
    assert detail["seasons"] == [{"number": 1, "name": "Winter", "episode_count": 1}]
    assert detail["rating"] is None
    assert client.get("/api/media/tv/1/seasons/1").json()[0]["name"] == "One"
    assert client.get("/api/media/movie/404").status_code == 404
    assert client.get("/api/media/movie/1/releases").json()[0]["info_hash"] == HASH
    assert client.get("/api/media/tv/1/releases").status_code == 422


def test_library_lifecycle(client: TestClient, world: World) -> None:
    assert add(client).status_code == 201
    assert add(client, media_type="tv").status_code == 422
    progress = f"/api/library/{HASH}/progress"
    assert client.put(progress, json={"position_seconds": 30, "duration_seconds": 100}).is_success
    add(client)  # Adding the same release again keeps the watch position.
    [item] = client.get("/api/library").json()["items"]
    assert (item["position_seconds"], item["watched"]) == (30, False)
    assert item["download"]["size_bytes"] == GB

    stream = client.post(f"/api/library/{HASH}/stream", json={}).json()
    assert (stream["phase"], stream["offset_seconds"]) == ("metadata", 30)
    assert client.get(f"/api/library/{HASH}/stream").json()["session_id"] == stream["session_id"]

    client.put(progress, json={"position_seconds": 95})
    assert client.get(f"/api/library/{HASH}").json()["watched"] is True
    assert client.delete(f"/api/library/{HASH}").status_code == 204
    assert world.torrents == {}
    assert client.get(f"/api/library/{HASH}/stream").status_code == 404
    assert client.delete("/api/library").json() == {"deleted": 0}


def test_season_pack_switches_episode(client: TestClient) -> None:
    add(client, media_type="tv", season=1, episode=1)
    client.put(f"/api/library/{HASH}/progress", json={"position_seconds": 30})
    add(client, media_type="tv", season=1, episode=2)
    item = client.get(f"/api/library/{HASH}").json()
    assert (item["episode"], item["position_seconds"]) == (2, 0)


def test_cleanup_deletes_only_the_oldest_watched(client: TestClient, world: World) -> None:
    hashes = [str(n) * 40 for n in range(1, 5)]
    for torrent_hash in hashes:  # 4 GB against a 2.5 GB limit.
        add(client, torrent_hash)
    world.torrents["f" * 40] = {"hash": "f" * 40, "name": "not ours", "save_path": "/x"}
    for torrent_hash in (hashes[2], hashes[0]):
        body = {"position_seconds": 95, "duration_seconds": 100}
        client.put(f"/api/library/{torrent_hash}/progress", json=body)
    enforce = client.app.state.services.library.enforce_limit  # type: ignore[attr-defined]
    assert client.portal is not None
    assert client.portal.call(enforce) == [hashes[2], hashes[0]]
    # Still at 2 GB: fits, and the unwatched items were never candidates.
    assert client.portal.call(enforce) == []
    assert set(world.torrents) == {hashes[1], hashes[3], "f" * 40}


def test_frontend_routes(anonymous: TestClient) -> None:
    response = anonymous.get("/library")
    assert "<title>app" in response.text
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert anonymous.get("/api/nope").status_code == 404
    assert "<title>app" in anonymous.get("/%2e%2e/%2e%2e/data/autotorrent.db").text


def test_migrations_match_the_models(tmp_path: Path) -> None:
    path = tmp_path / "with %.db"
    migrate(path)
    migrate(path)
    engine = create_engine(f"sqlite:///{path}")
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    engine.dispose()
    with sqlite3.connect(path) as raw:
        assert raw.execute("select version_num from alembic_version").fetchone() == ("0001",)
