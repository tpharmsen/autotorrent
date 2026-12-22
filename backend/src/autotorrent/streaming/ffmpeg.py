"""ffmpeg and ffprobe: encoder detection, probing and command building."""

import asyncio
import contextlib
import json
import logging
from asyncio.subprocess import DEVNULL, PIPE, Process
from dataclasses import dataclass
from pathlib import Path

from autotorrent.config import EncoderChoice
from autotorrent.errors import TranscodeError

logger = logging.getLogger(__name__)

SEGMENT_SECONDS = 4
PLAYLIST_NAME = "index.m3u8"
TEXT_SUBTITLES = {"subrip", "ass", "ssa", "webvtt", "mov_text", "text"}

_ENCODER_ARGS: dict[EncoderChoice, list[str]] = {
    EncoderChoice.NVENC: [
        *("-c:v", "h264_nvenc", "-preset", "p2", "-rc", "vbr", "-cq", "21", "-forced-idr", "1"),
    ],
    # Software encoding of 4K is slower than real time on most machines.
    EncoderChoice.CPU: [
        *("-c:v", "libx264", "-preset", "veryfast", "-crf", "21"),
        *("-vf", "scale=-2:'min(1080,trunc(ih/2)*2)'"),
    ],
}


@dataclass(frozen=True)
class SubtitleTrack:
    index: int  # Position among the file's subtitle streams.
    language: str
    title: str


@dataclass(frozen=True)
class MediaInfo:
    duration: float | None
    subtitles: tuple[SubtitleTrack, ...]


async def terminate(process: Process) -> None:
    if process.returncode is not None:
        return
    with contextlib.suppress(ProcessLookupError):
        process.terminate()
        try:
            await asyncio.wait_for(process.wait(), timeout=5)
        except TimeoutError:
            process.kill()
            await process.wait()


async def _nvenc_works(ffmpeg: str) -> bool:
    """Encode one frame: listing encoders only shows what was compiled in."""
    process = await asyncio.create_subprocess_exec(
        *(ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=s=256x256:d=0.1"),
        *("-frames:v", "1", "-c:v", "h264_nvenc", "-f", "null", "-"),
        stdin=DEVNULL,
        stdout=DEVNULL,
        stderr=DEVNULL,
    )
    try:
        return await asyncio.wait_for(process.wait(), timeout=20) == 0
    except TimeoutError:
        return False
    finally:
        await terminate(process)


async def select_encoder(choice: EncoderChoice, ffmpeg: str) -> EncoderChoice:
    if choice is EncoderChoice.CPU:
        return choice
    if await _nvenc_works(ffmpeg):
        return EncoderChoice.NVENC
    if choice is EncoderChoice.NVENC:
        raise RuntimeError("AUTOTORRENT_ENCODER is 'nvenc', but NVIDIA encoding does not work")
    logger.info("NVIDIA encoding is unavailable, using the CPU")
    return EncoderChoice.CPU


async def probe(ffprobe: str, url: str) -> MediaInfo:
    process = await asyncio.create_subprocess_exec(
        *(ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", url),
        stdin=DEVNULL,
        stdout=PIPE,
        stderr=PIPE,
    )
    try:
        stdout, stderr = await process.communicate()
    finally:
        await terminate(process)
    if process.returncode != 0:
        detail = stderr.decode(errors="replace").replace(url, "source").strip()[-500:]
        raise TranscodeError(f"The video file could not be read: {detail}")

    data = json.loads(stdout)
    streams = data.get("streams", [])
    if not any(stream.get("codec_type") == "video" for stream in streams):
        raise TranscodeError("The file contains no video")
    subtitles = []
    subtitle_streams = (s for s in streams if s.get("codec_type") == "subtitle")
    for index, stream in enumerate(subtitle_streams):
        if stream.get("codec_name") not in TEXT_SUBTITLES:
            continue  # Image-based subtitles cannot become WebVTT.
        tags = stream.get("tags", {})
        language = tags.get("language", "und")
        title = tags.get("title") or (language if language != "und" else f"Track {index + 1}")
        subtitles.append(SubtitleTrack(index, language, title))
    duration = data.get("format", {}).get("duration")
    return MediaInfo(float(duration) if duration else None, tuple(subtitles))


def hls_command(
    ffmpeg: str,
    encoder: EncoderChoice,
    url: str,
    output_dir: Path,
    start_seconds: float,
    subtitles: tuple[SubtitleTrack, ...],
) -> list[str]:
    """One pass that writes HLS video plus a growing WebVTT file per subtitle."""
    command = [
        *(ffmpeg, "-nostdin", "-v", "error", "-y"),
        *("-fflags", "+genpts+discardcorrupt", "-err_detect", "ignore_err"),
        *("-ss", f"{start_seconds:.3f}", "-i", url),
        *("-map", "0:v:0", "-map", "0:a:0?"),
        *_ENCODER_ARGS[encoder],
        *("-pix_fmt", "yuv420p"),
        *("-force_key_frames", f"expr:gte(t,n_forced*{SEGMENT_SECONDS})"),
        *("-c:a", "aac", "-b:a", "128k", "-ac", "2"),
        *("-f", "hls", "-hls_time", str(SEGMENT_SECONDS), "-hls_playlist_type", "event"),
        *("-hls_flags", "independent_segments+temp_file"),
        *("-hls_segment_filename", str(output_dir / "seg_%05d.ts")),
        str(output_dir / PLAYLIST_NAME),
    ]
    for track in subtitles:
        # "-ss 0" drops lines from before the start. Without it, ffmpeg shifts
        # the whole file whenever playback starts between two keyframes.
        command += [
            *("-ss", "0"),
            *("-map", f"0:s:{track.index}", "-c:s", "webvtt", "-flush_packets", "1"),
            *("-f", "webvtt", str(output_dir / f"sub_{track.index}.vtt")),
        ]
    return command


def encoded_seconds(playlist: Path) -> float:
    try:
        lines = playlist.read_text().splitlines()
    except FileNotFoundError:
        return 0
    return sum(
        float(line.removeprefix("#EXTINF:").split(",")[0])
        for line in lines
        if line.startswith("#EXTINF:")
    )
