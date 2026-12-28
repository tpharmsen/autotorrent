import pytest

from autotorrent.clients.qbittorrent import TorrentFile
from autotorrent.streaming.pieces import FileLayout


def test_offset_of_a_file_that_starts_inside_a_piece() -> None:
    files = [
        TorrentFile(name="a", size=130, piece_range=(0, 1)),
        TorrentFile(name="b", size=300, piece_range=(1, 4)),
    ]
    layout = FileLayout.of(files, files[1], 100)
    assert layout.offset == 30
    # Pieces 1 and 2 hold 200 bytes, but only 170 of them belong to this file.
    assert layout.readable_until([True, True, True, False, False], 0) == 170


@pytest.mark.parametrize("offset", [0, 1, 37, 99, None])
def test_never_reports_a_missing_byte_as_readable(offset: int | None) -> None:
    real_offset = 50 if offset is None else offset
    size = 420
    last = (real_offset + size - 1) // 100
    layout = FileLayout(size, 100, 0, last, offset)
    for mask in range(2 ** (last + 1)):
        downloaded = [bool(mask >> piece & 1) for piece in range(last + 1)]
        for start in range(0, size, 7):
            end = layout.readable_until(downloaded, start)
            assert start <= end <= size
            assert all(downloaded[(real_offset + byte) // 100] for byte in range(start, end))


def test_complete_file_is_fully_readable() -> None:
    assert FileLayout(420, 100, 0, 4, 30).readable_until([True] * 5, 0) == 420
