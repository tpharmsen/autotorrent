"""Runs one transcoding session per torrent and reports its progress."""

import asyncio
import contextlib
import logging
import re
import secrets
import shutil
import time
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path, PurePosixPath

from autotorrent.clients.qbittorrent import QBittorrentClient, Torrent, TorrentFile
from autotorrent.config import EncoderChoice, Settings
from autotorrent.errors import AutoTorrentError, NotFoundError, TranscodeError
from autotorrent.streaming import ffmpeg
from autotorrent.streaming.pieces import DownloadStalledError, DownloadTracker, FileLayout
from autotorrent.streaming.source_server import Source, SourceServer

logger = logging.getLogger(__name__)

VIDEO_EXTENSIONS = (".mkv", ".mp4", ".m4v", ".avi", ".mov", ".wmv", ".webm", ".ts")
_OUTPUT_FILE = re.compile(r"index\.m3u8|seg_\d+\.ts|sub_\d+\.vtt")
# How far past the encoded part a seek may land before restarting there is quicker.
_REUSE_MARGIN_SECONDS = 30


class Phase(StrEnum):
    METADATA = "metadata"
    BUFFERING = "buffering"
    PREPARING = "preparing"
    READY = "ready"
    FAILED = "failed"


@dataclass
class StreamSession:
    torrent_hash: str
    offset: float
    output_dir: Path
    episode_tag: str | None = None
    audio_choice: ffmpeg.AudioChoice = ffmpeg.NO_AUDIO_CHOICE
    id: str = field(default_factory=lambda: secrets.token_hex(8))
    phase: Phase = Phase.METADATA
    error: str | None = None
    buffered_bytes: int = 0
    required_bytes: int = 0
    duration: float | None = None
    subtitles: tuple[ffmpeg.SubtitleTrack, ...] = ()
    audio: tuple[ffmpeg.AudioTrack, ...] = ()
    audio_track: int | None = None  # Known once the file has been probed.
    finished: bool = False
    last_access: float = field(default_factory=time.monotonic)
    task: asyncio.Task[None] | None = None

    @property
    def directory(self) -> Path:
        return self.output_dir / self.id

    @property
    def playlist(self) -> Path:
        return self.directory / ffmpeg.PLAYLIST_NAME

    def has_audio(self, choice: ffmpeg.AudioChoice) -> bool:
        """Whether this session plays, or will play, what the choice asks for."""
        if self.audio:
            return ffmpeg.choose_audio(self.audio, choice) == self.audio_track
        return choice == self.audio_choice

    def covers(self, position: float) -> bool:
        if self.phase is Phase.FAILED:
            return False
        if self.phase is not Phase.READY:
            return abs(position - self.offset) < 1
        encoded_until = self.offset + ffmpeg.encoded_seconds(self.playlist)
        return self.offset <= position <= encoded_until + _REUSE_MARGIN_SECONDS


def choose_video(files: list[TorrentFile], episode_tag: str | None) -> TorrentFile | None:
    """The largest video, preferring the wanted episode in a season pack."""
    videos = [file for file in files if file.name.lower().endswith(VIDEO_EXTENSIONS)]
    if episode_tag:
        tagged = [f for f in videos if episode_tag.lower() in PurePosixPath(f.name).name.lower()]
        videos = tagged or videos
    return max(videos, key=lambda file: file.size, default=None)


class StreamManager:
    def __init__(
        self,
        settings: Settings,
        client: QBittorrentClient,
        encoder: EncoderChoice,
        poll_interval: float = 1.0,
    ) -> None:
        self._settings = settings
        self._client = client
        self._encoder = encoder
        self._poll_interval = poll_interval
        self._sources = SourceServer()
        self._sessions: dict[str, StreamSession] = {}
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        # Sessions live in memory, so output from an earlier run is unusable.
        await asyncio.to_thread(shutil.rmtree, self._settings.hls_dir, ignore_errors=True)
        self._settings.hls_dir.mkdir(parents=True, exist_ok=True)
        await self._sources.start()

    async def close(self) -> None:
        await self.stop_all()
        await self._sources.close()

    async def play(
        self,
        torrent_hash: str,
        position: float,
        episode_tag: str | None = None,
        audio: ffmpeg.AudioChoice = ffmpeg.NO_AUDIO_CHOICE,
    ) -> StreamSession:
        """Return a session that can play `position`, starting one if needed."""
        async with self._lock:
            session = self._sessions.get(torrent_hash)
            if session and session.covers(position) and session.has_audio(audio):
                session.last_access = time.monotonic()
                return session
            await self._stop(torrent_hash)
            session = StreamSession(
                torrent_hash, position, self._settings.hls_dir / torrent_hash, episode_tag, audio
            )
            session.directory.mkdir(parents=True)
            session.task = asyncio.create_task(self._run(session))
            self._sessions[torrent_hash] = session
            return session

    def get(self, torrent_hash: str) -> StreamSession | None:
        session = self._sessions.get(torrent_hash)
        if session:
            session.last_access = time.monotonic()
        return session

    def is_active(self, torrent_hash: str) -> bool:
        return torrent_hash in self._sessions

    def output_file(self, torrent_hash: str, session_id: str, filename: str) -> Path:
        session = self.get(torrent_hash)
        if session and session.id == session_id and _OUTPUT_FILE.fullmatch(filename):
            path = session.directory / filename
            if path.is_file():
                return path
        raise NotFoundError("Stream file not found")

    async def stop(self, torrent_hash: str) -> None:
        async with self._lock:
            await self._stop(torrent_hash)

    async def stop_all(self) -> None:
        for torrent_hash in list(self._sessions):
            await self.stop(torrent_hash)

    async def output_bytes(self) -> int:
        def measure() -> int:
            total = 0
            for path in self._settings.hls_dir.rglob("*"):
                with contextlib.suppress(FileNotFoundError):
                    total += path.stat().st_size if path.is_file() else 0
            return total

        return await asyncio.to_thread(measure)

    async def stop_idle(self, idle_seconds: float) -> None:
        cutoff = time.monotonic() - idle_seconds
        for torrent_hash, session in list(self._sessions.items()):
            if session.last_access < cutoff:
                logger.info("Stopping idle stream %s", torrent_hash)
                await self.stop(torrent_hash)

    async def _stop(self, torrent_hash: str) -> None:
        session = self._sessions.pop(torrent_hash, None)
        if not session:
            return
        if session.task:
            session.task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await session.task
        await asyncio.to_thread(shutil.rmtree, session.output_dir, ignore_errors=True)

    # Pipeline

    async def _run(self, session: StreamSession) -> None:
        try:
            await self._pipeline(session)
        except AutoTorrentError as exc:
            session.phase, session.error = Phase.FAILED, str(exc)
            logger.warning("Stream %s failed: %s", session.torrent_hash, exc)
        except Exception:
            session.phase, session.error = Phase.FAILED, "Unexpected streaming error"
            logger.exception("Stream %s crashed", session.torrent_hash)

    async def _pipeline(self, session: StreamSession) -> None:
        torrent, files, video = await self._wait_for_metadata(session)
        piece_size = await self._client.piece_size(session.torrent_hash)
        if piece_size <= 0:
            raise TranscodeError("qBittorrent did not report a piece size")
        tracker = DownloadTracker(
            self._client,
            session.torrent_hash,
            FileLayout.of(files, video, piece_size),
            self._settings.stall_timeout_seconds,
            self._poll_interval,
        )

        session.required_bytes = min(self._settings.initial_buffer_bytes, video.size)
        session.phase = Phase.BUFFERING
        while (buffered := await tracker.buffered()) < session.required_bytes:
            session.buffered_bytes = buffered
            tracker.check_stalled()
            await asyncio.sleep(self._poll_interval)
        session.buffered_bytes = buffered

        session.phase = Phase.PREPARING
        path = await asyncio.to_thread(self._locate, torrent, video)
        token, url = self._sources.register(Source(path, video.size, tracker))
        try:
            await self._transcode(session, url)
        except TranscodeError as exc:
            if tracker.stalled:  # The real cause of whatever ffmpeg reported.
                raise DownloadStalledError("The download stalled during playback") from exc
            raise
        finally:
            self._sources.unregister(token)
        if tracker.stalled:
            raise DownloadStalledError("The download stalled during playback")
        session.finished = True

    async def _wait_for_metadata(
        self, session: StreamSession
    ) -> tuple[Torrent, list[TorrentFile], TorrentFile]:
        torrent_hash = session.torrent_hash
        deadline = time.monotonic() + self._settings.stall_timeout_seconds
        while time.monotonic() < deadline:
            torrent = await self._client.torrent(torrent_hash)
            files = await self._client.files(torrent_hash) if torrent else []
            if torrent and files:
                video = choose_video(files, session.episode_tag)
                if not video:
                    raise TranscodeError("This torrent contains no playable video")
                return torrent, files, video
            await asyncio.sleep(self._poll_interval)
        raise DownloadStalledError("No peers answered for this torrent. Try another release.")

    def _locate(self, torrent: Torrent, video: TorrentFile) -> Path:
        """Translate qBittorrent's path to ours and check it stays in downloads."""
        root = self._settings.downloads_dir.resolve()
        try:
            relative = PurePosixPath(torrent.save_path).relative_to(
                self._settings.qbittorrent_downloads_dir
            )
        except ValueError as exc:
            raise TranscodeError("The torrent is saved outside the downloads folder") from exc
        path = (root / relative / video.name).resolve()
        if not path.is_relative_to(root):
            raise TranscodeError("The torrent is saved outside the downloads folder")
        # qBittorrent can be set to add this suffix to unfinished files.
        for candidate in (path, path.with_name(path.name + ".!qB")):
            if candidate.is_file():
                return candidate
        raise TranscodeError("The downloaded file is not visible to AutoTorrent")

    async def _transcode(self, session: StreamSession, url: str) -> None:
        info = await ffmpeg.probe(self._settings.ffprobe_path, url)
        session.duration, session.subtitles = info.duration, info.subtitles
        session.audio_track = ffmpeg.choose_audio(info.audio, session.audio_choice)
        session.audio = info.audio
        command = ffmpeg.hls_command(
            self._settings.ffmpeg_path,
            self._encoder,
            url,
            session.directory,
            session.offset,
            info.subtitles,
            session.audio_track,
        )
        log_path = session.directory / "ffmpeg.log"
        with log_path.open("wb") as log:
            process = await asyncio.create_subprocess_exec(
                *command, stdin=asyncio.subprocess.DEVNULL, stdout=log, stderr=log
            )
        try:
            exited = asyncio.ensure_future(process.wait())
            while not exited.done():
                if session.phase is Phase.PREPARING and session.playlist.exists():
                    session.phase = Phase.READY
                await asyncio.wait({exited}, timeout=0.25)
        finally:
            await ffmpeg.terminate(process)
        if process.returncode != 0 or not session.playlist.exists():
            detail = log_path.read_text(errors="replace").replace(url, "source").strip()[-500:]
            raise TranscodeError(f"ffmpeg failed: {detail or process.returncode}")
        session.phase = Phase.READY
