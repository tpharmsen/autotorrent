"""Async client for the parts of the qBittorrent Web API that we use."""

import asyncio
from typing import Any

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from autotorrent.errors import UpstreamError

PIECE_DOWNLOADED = 2


class Torrent(BaseModel):
    hash: str
    name: str
    save_path: str
    size: int = 0
    completed: int = 0
    dlspeed: int = 0
    num_seeds: int = 0
    state: str = "unknown"


class TorrentFile(BaseModel):
    name: str
    size: int
    piece_range: tuple[int, int]


_torrents = TypeAdapter(list[Torrent])
_files = TypeAdapter(list[TorrentFile])
_pieces = TypeAdapter(list[int])


class QBittorrentClient:
    def __init__(self, http: httpx.AsyncClient, url: str, username: str, password: str) -> None:
        self._http = http
        self._url = url
        self._credentials = {"username": username, "password": password}
        self._login_lock = asyncio.Lock()
        self._login_count = 0

    async def _login(self, seen_login: int) -> None:
        async with self._login_lock:
            if self._login_count != seen_login:
                return  # Another request already logged in again.
            response = await self._send("POST", "auth/login", data=self._credentials)
            # Older versions answer 200 "Ok."/"Fails."; newer ones use 204/401.
            if not response.is_success or response.text.strip() == "Fails.":
                raise UpstreamError("qBittorrent rejected the username or password")
            self._login_count += 1

    async def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            return await self._http.request(method, f"{self._url}/api/v2/{path}", **kwargs)
        except httpx.HTTPError as exc:
            raise UpstreamError(f"qBittorrent is unreachable: {type(exc).__name__}") from exc

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        seen_login = self._login_count
        response = await self._send(method, path, **kwargs)
        if response.status_code in (401, 403):  # No session yet, or it expired.
            await self._login(seen_login)
            response = await self._send(method, path, **kwargs)
        return response

    async def _call(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        response = await self._request(method, path, **kwargs)
        if not response.is_success:
            raise UpstreamError(f"qBittorrent returned {response.status_code} for {path}")
        return response

    @staticmethod
    def _parse[T](adapter: TypeAdapter[T], response: httpx.Response) -> T:
        try:
            return adapter.validate_json(response.content)
        except ValidationError as exc:
            raise UpstreamError("qBittorrent returned an unexpected response") from exc

    async def version(self) -> str:
        return (await self._call("GET", "app/version")).text

    async def add(self, magnet: str, save_path: str) -> None:
        response = await self._request(
            "POST",
            "torrents/add",
            data={
                "urls": magnet,
                "savepath": save_path,
                "sequentialDownload": "true",
                # Containers keep indexes at either end of the file.
                "firstLastPiecePrio": "true",
            },
        )
        # 409 is how newer versions report a torrent that is already there.
        if response.status_code == 409:
            return
        if not response.is_success:
            raise UpstreamError(f"qBittorrent could not add the torrent ({response.status_code})")

    async def torrents(self) -> list[Torrent]:
        return self._parse(_torrents, await self._call("GET", "torrents/info"))

    async def torrent(self, torrent_hash: str) -> Torrent | None:
        response = await self._call("GET", "torrents/info", params={"hashes": torrent_hash})
        return next(iter(self._parse(_torrents, response)), None)

    async def files(self, torrent_hash: str) -> list[TorrentFile]:
        """Empty while qBittorrent is still fetching a magnet's metadata."""
        response = await self._request("GET", "torrents/files", params={"hash": torrent_hash})
        if response.status_code in (404, 409):
            return []
        if not response.is_success:
            raise UpstreamError(f"qBittorrent returned {response.status_code} for torrents/files")
        # Without metadata, entries can lack a usable piece range.
        entries = [entry for entry in response.json() if entry.get("piece_range")]
        try:
            return _files.validate_python(entries)
        except ValidationError as exc:
            raise UpstreamError("qBittorrent returned an unexpected response") from exc

    async def piece_size(self, torrent_hash: str) -> int:
        response = await self._call("GET", "torrents/properties", params={"hash": torrent_hash})
        return int(response.json().get("piece_size", 0))

    async def piece_states(self, torrent_hash: str) -> list[int]:
        response = await self._call("GET", "torrents/pieceStates", params={"hash": torrent_hash})
        return self._parse(_pieces, response)

    async def delete(self, torrent_hash: str) -> None:
        await self._call(
            "POST", "torrents/delete", data={"hashes": torrent_hash, "deleteFiles": "true"}
        )
