"""An in-memory qBittorrent whose files fill in piece by piece on disk."""

from pathlib import Path

from autotorrent.clients.qbittorrent import Torrent, TorrentFile

HASH = "a" * 40
PIECE = 64 * 1024


class FakeQBittorrent:
    def __init__(self, root: Path, source: Path, *, lead: int = 0, per_poll: int = 8) -> None:
        """`lead` is the size of another file that precedes the video."""
        self.data = b"\x01" * lead + source.read_bytes()
        self.lead = lead
        self.per_poll = per_poll
        self.count = -(-len(self.data) // PIECE)
        # First and last pieces first, then in order, like the real settings.
        self.order = [0, self.count - 1, *range(1, self.count - 1)]
        self.done: set[int] = set()
        self.limit = self.count
        self.path = root / source.name
        size = len(self.data) - lead
        with self.path.open("wb") as file:
            file.truncate(size)
        self.entries = [
            TorrentFile(name=source.name, size=size, piece_range=(lead // PIECE, self.count - 1))
        ]
        if lead:
            self.entries.insert(
                0, TorrentFile(name="readme.nfo", size=lead, piece_range=(0, (lead - 1) // PIECE))
            )

    def _write(self, piece: int) -> None:
        start = max(piece * PIECE, self.lead)
        with self.path.open("r+b") as file:
            file.seek(start - self.lead)
            file.write(self.data[start : (piece + 1) * PIECE])

    async def torrent(self, _hash: str) -> Torrent:
        return Torrent(hash=HASH, name="clip", save_path="/downloads", size=len(self.data))

    async def files(self, _hash: str) -> list[TorrentFile]:
        return self.entries

    async def piece_size(self, _hash: str) -> int:
        return PIECE

    async def piece_states(self, _hash: str) -> list[int]:
        for piece in self.order[len(self.done) : min(len(self.done) + self.per_poll, self.limit)]:
            self._write(piece)
            self.done.add(piece)
        return [2 if piece in self.done else 0 for piece in range(self.count)]
