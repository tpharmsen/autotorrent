import asyncio

import httpx
import pytest

from autotorrent.clients.qbittorrent import QBittorrentClient
from autotorrent.errors import UpstreamError


class Server:
    def __init__(self) -> None:
        self.sessions: set[str] = set()
        self.logins = 0
        self.accept = True

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("auth/login"):
            if not self.accept:
                return httpx.Response(200, text="Fails.")
            self.logins += 1
            self.sessions = {f"s{self.logins}"}
            cookie = {"Set-Cookie": f"SID=s{self.logins}; path=/"}
            return httpx.Response(200, text="Ok.", headers=cookie)
        cookie_header = request.headers.get("cookie", "")
        if not any(f"SID={s}" in cookie_header for s in self.sessions):
            return httpx.Response(403)
        return httpx.Response(200, json=[])


async def test_logs_in_again_after_the_session_expires() -> None:
    server = Server()
    async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as http:
        client = QBittorrentClient(http, "http://qb", "u", "p")
        await asyncio.gather(*(client.torrents() for _ in range(5)))
        assert server.logins == 1
        server.sessions.clear()
        assert await client.torrents() == []
        assert server.logins == 2


async def test_reports_wrong_credentials_and_downtime() -> None:
    server = Server()
    server.accept = False
    async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as http:
        with pytest.raises(UpstreamError, match="password"):
            await QBittorrentClient(http, "http://qb", "u", "p").torrents()

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    async with httpx.AsyncClient(transport=httpx.MockTransport(refuse)) as http:
        with pytest.raises(UpstreamError, match="unreachable"):
            await QBittorrentClient(http, "http://qb", "u", "p").torrents()
