import Hls from "hls.js";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type AudioTrack, type Stream } from "../api/client";
import { Icon } from "../components/Icon";
import { formatTime } from "../format";
import { audioLabel } from "./audio";
import { followSubtitles } from "./subtitles";

const SAVE_INTERVAL_MS = 10_000;
const SKIP_SECONDS = 10;
const IDLE_MS = 3000;

interface Props {
  hash: string;
  stream: Stream;
  startPosition: number;
  onPosition: (position: number) => void;
  /** Called for a seek to a part this stream does not contain (yet). */
  onSeekOutside: (position: number) => void;
  /** Index into the stream's subtitles, or -1 for none. */
  subtitle: number;
  onSubtitleChange: (subtitle: number) => void;
  /** The stream has to be restarted to play another audio track. */
  onAudioChange: (track: AudioTrack) => void;
}

/** Safari on iPhone can only make the video itself fullscreen. */
type AppleVideo = HTMLVideoElement & { webkitEnterFullscreen?: () => void };

export function VideoStage({
  hash,
  stream,
  startPosition,
  onPosition,
  onSeekOutside,
  subtitle,
  onSubtitleChange,
  onAudioChange,
}: Props) {
  const stage = useRef<HTMLDivElement>(null);
  const video = useRef<AppleVideo>(null);
  const finished = useRef(stream.finished);
  const [position, setPosition] = useState(startPosition);
  const [dragging, setDragging] = useState<number | null>(null);
  const [paused, setPaused] = useState(true);
  const [muted, setMuted] = useState(false);
  const [waiting, setWaiting] = useState(true);
  const [mediaError, setMediaError] = useState(false);
  const [idle, setIdle] = useState(false);
  const idleTimer = useRef<number | undefined>(undefined);
  const { playlist_url: playlist, offset_seconds: offset, duration_seconds: duration } = stream;
  const encodedUntil = offset + stream.encoded_seconds;
  const total = duration ?? encodedUntil;

  useEffect(() => {
    finished.current = stream.finished;
  }, [stream.finished]);

  // The controls and the mouse pointer are hidden after a while without input.
  const wake = useCallback(() => {
    setIdle(false);
    window.clearTimeout(idleTimer.current);
    idleTimer.current = window.setTimeout(() => setIdle(true), IDLE_MS);
  }, []);
  useEffect(() => {
    idleTimer.current = window.setTimeout(() => setIdle(true), IDLE_MS);
    return () => window.clearTimeout(idleTimer.current);
  }, []);

  // Load the stream.
  useEffect(() => {
    const element = video.current;
    if (!element) return;
    const start = Math.max(0, startPosition - offset);
    const play = () => void element.play().catch(() => setWaiting(false)); // Autoplay may be blocked.
    if (Hls.isSupported()) {
      // Without a start position, hls.js would jump to the newest segment.
      const hls = new Hls({ startPosition: start, backBufferLength: 60 });
      let recovered = false;
      hls.on(Hls.Events.MANIFEST_PARSED, play);
      hls.on(Hls.Events.ERROR, (_event, data) => {
        if (!data.fatal) return;
        if (data.type === Hls.ErrorTypes.MEDIA_ERROR && !recovered) {
          recovered = true;
          hls.recoverMediaError();
        } else {
          setMediaError(true);
        }
      });
      hls.loadSource(playlist);
      hls.attachMedia(element);
      return () => hls.destroy();
    }
    const seekToStart = () => {
      element.currentTime = start;
      play();
    };
    element.addEventListener("loadedmetadata", seekToStart, { once: true });
    element.src = playlist;
    return () => {
      element.removeEventListener("loadedmetadata", seekToStart);
      element.removeAttribute("src");
      element.load();
    };
  }, [playlist, offset, startPosition]);

  // Save progress regularly, when pausing and when leaving.
  useEffect(() => {
    const element = video.current;
    if (!element) return;
    let saved: number | null = null;
    const save = () => {
      const current = offset + element.currentTime;
      // Nothing has played yet, so there is nothing worth overwriting.
      if (!element.played.length || saved === current) return;
      saved = current;
      api.saveProgress(hash, current, duration).catch(() => {
        saved = null; // Try again next time.
      });
    };
    const timer = window.setInterval(save, SAVE_INTERVAL_MS);
    element.addEventListener("pause", save);
    window.addEventListener("pagehide", save);
    return () => {
      save();
      window.clearInterval(timer);
      element.removeEventListener("pause", save);
      window.removeEventListener("pagehide", save);
    };
  }, [hash, offset, duration]);

  const track = stream.subtitles[subtitle];
  const trackUrl = track?.url;
  const trackLanguage = track?.language ?? "";
  useEffect(() => {
    if (!video.current || !trackUrl) return;
    return followSubtitles(video.current, trackUrl, trackLanguage, () => finished.current);
  }, [trackUrl, trackLanguage]);

  const togglePlay = useCallback(() => {
    const element = video.current;
    if (!element) return;
    if (element.paused) void element.play().catch(() => undefined);
    else element.pause();
  }, []);

  const seek = useCallback(
    (target: number) => {
      const element = video.current;
      if (!element) return;
      const wanted = Math.min(Math.max(target, 0), Math.max(total - 1, 0));
      if (wanted >= offset && wanted <= encodedUntil) {
        element.currentTime = wanted - offset;
        setPosition(wanted);
        onPosition(wanted);
      } else {
        onSeekOutside(wanted);
      }
    },
    [offset, encodedUntil, total, onPosition, onSeekOutside],
  );

  const toggleFullscreen = useCallback(() => {
    if (document.fullscreenElement) void document.exitFullscreen();
    else if (stage.current?.requestFullscreen) void stage.current.requestFullscreen().catch(() => undefined);
    else video.current?.webkitEnterFullscreen?.();
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      wake();
      if (event.altKey || event.ctrlKey || event.metaKey) return;
      const target = event.target;
      const onControl = target instanceof HTMLElement && target.closest("button, a, select, input") !== null;
      const current = offset + (video.current?.currentTime ?? 0);
      if (event.key === "f") toggleFullscreen();
      else if (event.key === "k" || (event.key === " " && !onControl)) togglePlay();
      else if (event.key === "ArrowLeft" && !onControl) seek(current - SKIP_SECONDS);
      else if (event.key === "ArrowRight" && !onControl) seek(current + SKIP_SECONDS);
      else return;
      event.preventDefault();
    };
    // Runs before the page-wide arrow-key navigation, which skips handled keys.
    window.addEventListener("keydown", onKey, { capture: true });
    return () => window.removeEventListener("keydown", onKey, { capture: true });
  }, [offset, seek, togglePlay, toggleFullscreen, wake]);

  const commitDrag = () => {
    if (dragging !== null) seek(dragging);
    setDragging(null);
  };
  const shown = dragging ?? position;
  const percent = (value: number) => `${total ? (value / total) * 100 : 0}%`;

  if (mediaError) {
    return (
      <div className="player-message" role="alert">
        <div className="glass">
          <p>The browser could not play this stream.</p>
          <button type="button" className="primary" onClick={() => onSeekOutside(position)}>
            Try again
          </button>
        </div>
      </div>
    );
  }
  return (
    <div
      className="stage"
      ref={stage}
      data-idle={idle && !paused && dragging === null}
      onPointerMove={wake}
      onPointerDown={wake}
      onPointerLeave={(event) => {
        // A finger "leaves" after every tap, so only the mouse counts.
        if (event.pointerType === "mouse") setIdle(true);
      }}
    >
      <video
        ref={video}
        playsInline
        muted={muted}
        onClick={togglePlay}
        onPlay={() => setPaused(false)}
        onPause={() => setPaused(true)}
        onWaiting={() => setWaiting(true)}
        onPlaying={() => setWaiting(false)}
        onTimeUpdate={(event) => {
          const current = offset + event.currentTarget.currentTime;
          setPosition(current);
          onPosition(current);
        }}
      />
      {waiting && <span className="spinner stage-spinner" role="status" aria-label="Buffering" />}
      <div className="controls glass">
        <input
          type="range"
          aria-label="Position"
          aria-valuetext={`${formatTime(shown)} of ${formatTime(total)}`}
          min={0}
          max={total}
          step={1}
          value={shown}
          style={{
            background: `linear-gradient(to right, var(--accent) ${percent(shown)}, var(--encoded) ${percent(shown)} ${percent(Math.max(encodedUntil, shown))}, var(--track) 0)`,
          }}
          onChange={(event) => setDragging(Number(event.target.value))}
          onPointerUp={commitDrag}
          onKeyUp={commitDrag}
          onBlur={commitDrag}
        />
        <div className="controls-row">
          <button type="button" className="primary" onClick={togglePlay} aria-label={paused ? "Play" : "Pause"}>
            <Icon name={paused ? "play" : "pause"} />
          </button>
          <button type="button" onClick={() => setMuted(!muted)} aria-label={muted ? "Unmute" : "Mute"}>
            <Icon name={muted ? "muted" : "volume"} />
          </button>
          <span>
            {formatTime(shown)} / {formatTime(total)}
          </span>
          {stream.audio_tracks.length > 1 && (
            <select
              aria-label="Audio"
              value={stream.audio_track ?? undefined}
              onChange={(event) => {
                const wanted = Number(event.target.value);
                const chosen = stream.audio_tracks.find((entry) => entry.index === wanted);
                if (chosen) onAudioChange(chosen);
              }}
            >
              {stream.audio_tracks.map((entry) => (
                <option key={entry.index} value={entry.index}>
                  {audioLabel(entry)}
                </option>
              ))}
            </select>
          )}
          {stream.subtitles.length > 0 && (
            <select aria-label="Subtitles" value={subtitle} onChange={(event) => onSubtitleChange(Number(event.target.value))}>
              <option value={-1}>Subtitles off</option>
              {stream.subtitles.map((entry, index) => (
                <option key={entry.url} value={index}>
                  {entry.title}
                </option>
              ))}
            </select>
          )}
          <button type="button" onClick={toggleFullscreen} aria-label="Fullscreen">
            <Icon name="fullscreen" />
          </button>
        </div>
      </div>
    </div>
  );
}
