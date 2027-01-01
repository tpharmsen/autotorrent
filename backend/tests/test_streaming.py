"""End-to-end tests of the pipeline with a real ffmpeg."""

import asyncio
import re
import subprocess
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from fakes import HASH, PIECE, FakeQBittorrent

from autotorrent.config import EncoderChoice, Settings
from autotorrent.errors import NotFoundError
from autotorrent.streaming.ffmpeg import AudioChoice, encoded_seconds
from autotorrent.streaming.manager import Phase, StreamManager, StreamSession

pytestmark = pytest.mark.ffmpeg


@asynccontextmanager
async def running(settings: Settings, client: FakeQBittorrent) -> AsyncIterator[StreamManager]:
    manager = StreamManager(settings, client, EncoderChoice.CPU, poll_interval=0.05)  # type: ignore[arg-type]
    await manager.start()
    try:
        yield manager
    finally:
        await manager.close()


async def until(condition: Callable[[], bool], limit: float = 40) -> None:
    deadline = time.monotonic() + limit
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        await asyncio.sleep(0.05)


async def finish(session: StreamSession) -> None:
    await until(lambda: session.finished or session.phase is Phase.FAILED)
    assert session.error is None


def decode_errors(playlist: Path) -> str:
    result = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(playlist), "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    return result.stderr


@pytest.mark.parametrize("lead", [0, PIECE + 12_345])
async def test_mp4_with_trailing_index(
    settings: Settings, media: dict[str, Path], lead: int
) -> None:
    client = FakeQBittorrent(settings.downloads_dir, media["mp4"], lead=lead)
    async with running(settings, client) as manager:
        session = await manager.play(HASH, 0)
        await finish(session)
        assert session.duration == pytest.approx(30, abs=0.2)
        assert encoded_seconds(session.playlist) == pytest.approx(30, abs=0.5)
        assert decode_errors(session.playlist) == ""


async def test_plays_before_the_download_finishes(
    settings: Settings, media: dict[str, Path]
) -> None:
    client = FakeQBittorrent(settings.downloads_dir, media["mkv"], per_poll=1)
    settings.stall_timeout_seconds = 60
    client.limit = client.count * 3 // 4
    async with running(settings, client) as manager:
        session = await manager.play(HASH, 0)
        await until(lambda: session.phase in (Phase.READY, Phase.FAILED))
        assert session.phase is Phase.READY
        assert len(client.done) < client.count
        client.limit = client.count
        await finish(session)
        assert encoded_seconds(session.playlist) == pytest.approx(30, abs=0.5)


async def test_subtitles_and_resume(settings: Settings, media: dict[str, Path]) -> None:
    client = FakeQBittorrent(settings.downloads_dir, media["mkv"], per_poll=1000)
    async with running(settings, client) as manager:
        first = await manager.play(HASH, 0)
        await finish(first)
        assert [track.language for track in first.subtitles] == ["eng"]
        assert "Line 14" in (first.directory / "sub_0.vtt").read_text()
        assert await manager.play(HASH, 12) is first

        await manager.stop(HASH)
        # 17 s lies between keyframes, which are 10 s apart in this clip.
        resumed = await manager.play(HASH, 17)
        await finish(resumed)
        assert encoded_seconds(resumed.playlist) == pytest.approx(13, abs=0.5)
        subtitles = (resumed.directory / "sub_0.vtt").read_text()
        assert "Line 8" not in subtitles
        # The line at 18 s is shown one second into the resumed video.
        assert re.search(r"00:01\.0\d\d --> 00:02\.0\d\d\nLine 9", subtitles)
        # Seeking back before the resume point needs a new session.
        assert await manager.play(HASH, 5) is not resumed


def add_silent_track(source: Path, target: Path) -> None:
    """An English tone as first audio track, Dutch silence as second."""
    subprocess.run(
        [
            *("ffmpeg", "-v", "error", "-i", str(source)),
            *("-f", "lavfi", "-i", "anullsrc=d=30", "-map", "0", "-map", "1:a"),
            *("-c:v", "copy", "-c:a", "aac", "-metadata:s:a:0", "language=eng"),
            *("-metadata:s:a:1", "language=dut", "-metadata:s:a:1", "title=Dub", str(target)),
        ],
        check=True,
    )


def volume(playlist: Path) -> float:
    result = subprocess.run(
        ["ffmpeg", "-i", str(playlist), "-vn", "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(result.stderr.split("max_volume: ")[1].split(" dB")[0])


async def test_audio_track_selection(
    settings: Settings, media: dict[str, Path], tmp_path: Path
) -> None:
    clip = tmp_path / "two_audio.mkv"
    add_silent_track(media["mp4"], clip)
    client = FakeQBittorrent(settings.downloads_dir, clip, per_poll=1000)
    async with running(settings, client) as manager:
        first = await manager.play(HASH, 0)
        await finish(first)
        assert [(t.language, t.title) for t in first.audio] == [("eng", ""), ("dut", "Dub")]
        assert first.audio_track == 0
        assert volume(first.playlist) > -40
        # A choice that resolves to the playing track keeps the session.
        assert await manager.play(HASH, 0, audio=AudioChoice(language="eng")) is first
        assert await manager.play(HASH, 0, audio=AudioChoice(language="fre")) is first

        dutch = await manager.play(HASH, 0, audio=AudioChoice(language="nld"))
        assert dutch is not first
        await finish(dutch)
        assert dutch.audio_track == 1
        assert volume(dutch.playlist) < -60  # The second track is silent.

        english = await manager.play(HASH, 0, audio=AudioChoice(track=0, language="nld"))
        await finish(english)
        assert english.audio_track == 0


async def test_stalled_download_fails_clearly(settings: Settings, media: dict[str, Path]) -> None:
    client = FakeQBittorrent(settings.downloads_dir, media["mkv"])
    client.limit = client.count // 2
    settings.stall_timeout_seconds = 1
    async with running(settings, client) as manager:
        session = await manager.play(HASH, 0)
        await until(lambda: session.phase is Phase.FAILED)
        assert "stalled" in (session.error or "")


async def test_stop_removes_output_and_rejects_unknown_files(
    settings: Settings, media: dict[str, Path]
) -> None:
    client = FakeQBittorrent(settings.downloads_dir, media["mp4"], per_poll=1000)
    async with running(settings, client) as manager:
        session = await manager.play(HASH, 0)
        await until(lambda: session.phase is Phase.READY)
        assert manager.output_file(HASH, session.id, "index.m3u8").is_file()
        for name in ("ffmpeg.log", "../index.m3u8", "seg_00000.ts/.."):
            with pytest.raises(NotFoundError):
                manager.output_file(HASH, session.id, name)
        await manager.stop(HASH)
        assert not session.output_dir.exists()
