import shutil
import subprocess
from pathlib import Path

import pytest

from autotorrent.auth import hash_password
from autotorrent.config import EncoderChoice, Settings

PASSWORD = "correct horse"


@pytest.fixture(scope="session")
def password_hash() -> str:
    return hash_password(PASSWORD, iterations=100_000)


@pytest.fixture
def settings(tmp_path: Path, password_hash: str) -> Settings:
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    return Settings(
        _env_file=None,
        password_hash=password_hash,
        session_secret="s" * 32,
        data_dir=tmp_path / "data",
        downloads_dir=downloads,
        qbittorrent_url="http://qb.test",
        qbittorrent_password="qb",
        tmdb_token="token",
        tmdb_url="http://tmdb.test/3",
        scraper_url="http://scraper.test/search",
        encoder=EncoderChoice.CPU,
        initial_buffer_mb=1,
        stall_timeout_seconds=5,
    )


SRT = "\n".join(
    f"{i + 1}\n00:00:{i * 2:02d},000 --> 00:00:{i * 2 + 1:02d},000\nLine {i}\n" for i in range(15)
)


@pytest.fixture(scope="session")
def media(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """A 30 s clip as MP4 (index at the end) and as MKV with subtitles."""
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg is not installed")
    root = tmp_path_factory.mktemp("media")
    (root / "subs.srt").write_text(SRT)
    mp4, mkv = root / "clip.mp4", root / "clip.mkv"
    subprocess.run(
        [
            *("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=30"),
            *("-f", "lavfi", "-i", "sine=d=30", "-c:v", "libx264", "-preset", "ultrafast"),
            *("-b:v", "1500k", "-pix_fmt", "yuv420p", "-c:a", "aac", str(mp4)),
        ],
        check=True,
    )
    subprocess.run(
        [
            *("ffmpeg", "-v", "error", "-i", str(mp4), "-i", str(root / "subs.srt")),
            *("-map", "0", "-map", "1", "-c", "copy", "-c:s", "srt"),
            *("-metadata:s:s:0", "language=eng", str(mkv)),
        ],
        check=True,
    )
    return {"mp4": mp4, "mkv": mkv}
