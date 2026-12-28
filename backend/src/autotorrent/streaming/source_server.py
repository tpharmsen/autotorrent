"""A loopback HTTP server that lets ffmpeg read a file while it downloads.

ffmpeg sees an ordinary seekable HTTP resource. Reads of bytes that are not on
disk yet simply wait, so it can never read a hole in a sparse file, and it can
still jump to the end of the file for an MP4 index.
"""

import asyncio
import logging
import os
import re
import secrets
from dataclasses import dataclass
from pathlib import Path

from autotorrent.errors import AutoTorrentError
from autotorrent.streaming.pieces import DownloadTracker

logger = logging.getLogger(__name__)
_CHUNK = 512 * 1024
_RANGE = re.compile(rb"^range:\s*bytes=(\d+)-(\d*)\s*$", re.IGNORECASE | re.MULTILINE)


@dataclass(frozen=True)
class Source:
    path: Path
    size: int
    tracker: DownloadTracker


class SourceServer:
    def __init__(self) -> None:
        self._sources: dict[str, Source] = {}
        self._server: asyncio.Server | None = None
        self._port = 0

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self._port = self._server.sockets[0].getsockname()[1]

    async def close(self) -> None:
        if self._server:
            self._server.close()
            self._server.close_clients()
            await self._server.wait_closed()

    def register(self, source: Source) -> tuple[str, str]:
        """Expose a file under an unguessable URL. Returns (token, url)."""
        token = secrets.token_urlsafe(24)
        self._sources[token] = source
        return token, f"http://127.0.0.1:{self._port}/{token}"

    def unregister(self, token: str) -> None:
        self._sources.pop(token, None)

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            await self._respond(await reader.readuntil(b"\r\n\r\n"), writer)
        except ConnectionError, asyncio.IncompleteReadError, asyncio.LimitOverrunError:
            pass  # ffmpeg closes the connection whenever it seeks.
        except (AutoTorrentError, OSError) as exc:
            logger.warning("Source read ended early: %s", exc)
        finally:
            writer.close()

    async def _respond(self, head: bytes, writer: asyncio.StreamWriter) -> None:
        parts = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ")
        source = self._sources.get(parts[1].lstrip("/")) if len(parts) == 3 else None
        if source is None or parts[0] != "GET":
            writer.write(
                b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
            )
            await writer.drain()
            return

        requested = _RANGE.search(head)
        start = int(requested[1]) if requested else 0
        end = int(requested[2]) + 1 if requested and requested[2] else source.size
        end = min(end, source.size)
        if start >= end:
            writer.write(
                b"HTTP/1.1 416 Range Not Satisfiable\r\nContent-Length: 0\r\n"
                b"Content-Range: bytes */%d\r\nConnection: close\r\n\r\n" % source.size
            )
            await writer.drain()
            return

        status = b"206 Partial Content" if requested else b"200 OK"
        writer.write(
            b"HTTP/1.1 %s\r\nAccept-Ranges: bytes\r\nContent-Length: %d\r\n" % (status, end - start)
        )
        if requested:
            writer.write(b"Content-Range: bytes %d-%d/%d\r\n" % (start, end - 1, source.size))
        writer.write(b"Connection: close\r\n\r\n")
        await self._send_file(source, start, end, writer)

    @staticmethod
    async def _send_file(
        source: Source, start: int, end: int, writer: asyncio.StreamWriter
    ) -> None:
        descriptor = await asyncio.to_thread(os.open, source.path, os.O_RDONLY)
        try:
            while start < end:
                readable = min(await source.tracker.wait_readable(start), end)
                while start < readable:
                    size = min(_CHUNK, readable - start)
                    chunk = await asyncio.to_thread(os.pread, descriptor, size, start)
                    if not chunk:
                        raise OSError(f"{source.path.name} is shorter than expected")
                    writer.write(chunk)
                    await writer.drain()
                    start += len(chunk)
        finally:
            os.close(descriptor)
