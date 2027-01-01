from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Path
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from autotorrent.api.deps import ServicesDep, TorrentHash
from autotorrent.clients.qbittorrent import Torrent
from autotorrent.clients.tmdb import MediaType
from autotorrent.db import LibraryItem
from autotorrent.errors import NotFoundError
from autotorrent.library import MediaRef
from autotorrent.streaming.ffmpeg import AudioChoice, encoded_seconds
from autotorrent.streaming.manager import Phase, StreamSession

router = APIRouter(prefix="/library", tags=["library"])

_MEDIA_TYPES = {
    ".m3u8": "application/vnd.apple.mpegurl",
    ".ts": "video/mp2t",
    ".vtt": "text/vtt",
}


class AddRequest(BaseModel):
    media_type: MediaType
    tmdb_id: int = Field(gt=0)
    season: int | None = Field(default=None, ge=1)
    episode: int | None = Field(default=None, ge=1)
    magnet: str = Field(max_length=8192)
    release_name: str = Field(min_length=1, max_length=500)


class DownloadStatus(BaseModel):
    state: str
    size_bytes: int
    completed_bytes: int
    speed_bytes_per_second: int
    seeds: int


class LibraryItemOut(BaseModel):
    torrent_hash: str
    media_type: MediaType
    tmdb_id: int
    season: int | None
    episode: int | None
    title: str
    release_name: str
    poster_path: str | None
    backdrop_path: str | None
    added_at: datetime
    last_watched_at: datetime | None
    watched: bool
    position_seconds: float
    duration_seconds: float | None
    download: DownloadStatus | None

    @classmethod
    def of(cls, item: LibraryItem, torrent: Torrent | None = None) -> LibraryItemOut:
        return cls(
            torrent_hash=item.torrent_hash,
            media_type="tv" if item.media_type == "tv" else "movie",
            tmdb_id=item.tmdb_id,
            season=item.season,
            episode=item.episode,
            title=item.title,
            release_name=item.release_name,
            poster_path=item.poster_path,
            backdrop_path=item.backdrop_path,
            added_at=item.added_at,
            last_watched_at=item.last_watched_at,
            watched=item.watched_at is not None,
            position_seconds=item.position_seconds,
            duration_seconds=item.duration_seconds,
            download=DownloadStatus(
                state=torrent.state,
                size_bytes=torrent.size,
                completed_bytes=torrent.completed,
                speed_bytes_per_second=torrent.dlspeed,
                seeds=torrent.num_seeds,
            )
            if torrent
            else None,
        )


class LibraryOut(BaseModel):
    items: list[LibraryItemOut]
    downloads_bytes: int
    stream_cache_bytes: int
    limit_bytes: int | None


class DeletedOut(BaseModel):
    deleted: int


class ProgressRequest(BaseModel):
    position_seconds: float = Field(ge=0, allow_inf_nan=False)
    duration_seconds: float | None = Field(default=None, gt=0, allow_inf_nan=False)


class PlayRequest(BaseModel):
    # Omit to resume from the saved position.
    position_seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    # A track of this file. It takes precedence over the preferred language.
    audio_track: int | None = Field(default=None, ge=0)
    audio_language: str | None = Field(default=None, max_length=35)


class AudioTrackOut(BaseModel):
    index: int
    language: str
    title: str


class SubtitleOut(BaseModel):
    language: str
    title: str
    url: str


class StreamOut(BaseModel):
    session_id: str
    phase: Phase
    error: str | None
    buffered_bytes: int
    required_bytes: int
    # The stream's time zero corresponds to this point in the video.
    offset_seconds: float
    encoded_seconds: float
    finished: bool
    duration_seconds: float | None
    playlist_url: str
    subtitles: list[SubtitleOut]
    audio_tracks: list[AudioTrackOut]
    audio_track: int | None

    @classmethod
    def of(cls, session: StreamSession) -> StreamOut:
        base = f"/api/library/{session.torrent_hash}/stream/{session.id}"
        return cls(
            session_id=session.id,
            phase=session.phase,
            error=session.error,
            buffered_bytes=session.buffered_bytes,
            required_bytes=session.required_bytes,
            offset_seconds=session.offset,
            encoded_seconds=encoded_seconds(session.playlist),
            finished=session.finished,
            duration_seconds=session.duration,
            playlist_url=f"{base}/{session.playlist.name}",
            subtitles=[
                SubtitleOut(
                    language=track.language, title=track.title, url=f"{base}/sub_{track.index}.vtt"
                )
                for track in session.subtitles
            ],
            audio_tracks=[
                AudioTrackOut(index=track.index, language=track.language, title=track.title)
                for track in session.audio
            ],
            audio_track=session.audio_track,
        )


@router.get("")
async def overview(services: ServicesDep) -> LibraryOut:
    result = await services.library.overview()
    return LibraryOut(
        items=[LibraryItemOut.of(entry.item, entry.torrent) for entry in result.entries],
        downloads_bytes=result.downloads_bytes,
        stream_cache_bytes=result.stream_cache_bytes,
        limit_bytes=result.limit_bytes,
    )


@router.post("", status_code=201)
async def add(body: AddRequest, services: ServicesDep) -> LibraryItemOut:
    ref = MediaRef(body.media_type, body.tmdb_id, body.season, body.episode)
    return LibraryItemOut.of(await services.library.add(ref, body.magnet, body.release_name))


@router.delete("")
async def delete_all(services: ServicesDep) -> DeletedOut:
    return DeletedOut(deleted=await services.library.delete_all())


@router.delete("/stream-cache", status_code=204)
async def clear_stream_cache(services: ServicesDep) -> None:
    await services.streams.stop_all()


@router.get("/{torrent_hash}")
async def get_item(torrent_hash: TorrentHash, services: ServicesDep) -> LibraryItemOut:
    return LibraryItemOut.of(
        await services.library.get(torrent_hash), await services.qbittorrent.torrent(torrent_hash)
    )


@router.delete("/{torrent_hash}", status_code=204)
async def delete_item(torrent_hash: TorrentHash, services: ServicesDep) -> None:
    await services.library.delete(torrent_hash)


@router.put("/{torrent_hash}/progress", status_code=204)
async def save_progress(
    torrent_hash: TorrentHash, body: ProgressRequest, services: ServicesDep
) -> None:
    await services.library.save_progress(torrent_hash, body.position_seconds, body.duration_seconds)


@router.post("/{torrent_hash}/stream")
async def play(torrent_hash: TorrentHash, body: PlayRequest, services: ServicesDep) -> StreamOut:
    audio = AudioChoice(body.audio_track, body.audio_language)
    session = await services.library.play(torrent_hash, body.position_seconds, audio)
    return StreamOut.of(session)


@router.get("/{torrent_hash}/stream")
async def stream_status(torrent_hash: TorrentHash, services: ServicesDep) -> StreamOut:
    session = services.streams.get(torrent_hash)
    if session is None:
        raise NotFoundError("No active stream")
    return StreamOut.of(session)


@router.get("/{torrent_hash}/stream/{session_id}/{filename}", response_class=FileResponse)
async def stream_file(
    torrent_hash: TorrentHash,
    session_id: str,
    filename: Annotated[str, Path(max_length=64)],
    services: ServicesDep,
) -> FileResponse:
    path = services.streams.output_file(torrent_hash, session_id, filename)
    # Segments never change once written; playlists and subtitles keep growing.
    cache = "private, max-age=3600, immutable" if path.suffix == ".ts" else "no-store"
    return FileResponse(
        path, media_type=_MEDIA_TYPES[path.suffix], headers={"Cache-Control": cache}
    )
