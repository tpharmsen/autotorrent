import { useQuery } from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";
import { Link } from "react-router";
import { api, ApiError, type AudioTrack, type LibraryItem, type Stream } from "../api/client";
import { Icon } from "../components/Icon";
import { episodeLabel, formatBytes } from "../format";
import { preferredAudioLanguage, rememberAudioLanguage } from "./audio";
import { VideoStage } from "./VideoStage";

const PHASE_LABELS: Record<Stream["phase"], string> = {
  metadata: "Finding peers",
  buffering: "Downloading",
  preparing: "Preparing the video",
  ready: "Starting playback",
  failed: "Playback failed",
};

function Waiting({ stream }: { stream: Stream | undefined }) {
  const phase = stream?.phase ?? "metadata";
  return (
    <div className="player-message" role="status">
      <div className="glass">
        <span className="spinner" aria-hidden="true" />
        <p>{PHASE_LABELS[phase]}</p>
        {stream && phase === "buffering" && (
          <>
            <progress max={stream.required_bytes} value={stream.buffered_bytes} />
            <small>
              {formatBytes(stream.buffered_bytes)} of {formatBytes(stream.required_bytes)}
            </small>
          </>
        )}
      </div>
    </div>
  );
}

export function Player({ item }: { item: LibraryItem }) {
  const hash = item.torrent_hash;
  const [request, setRequest] = useState(() => ({
    position: item.watched ? 0 : item.position_seconds,
    attempt: 0,
    audioTrack: null as number | null,
    audioLanguage: preferredAudioLanguage(),
  }));
  // Kept here so that it survives restarting the stream.
  const [subtitle, setSubtitle] = useState(-1);
  const position = useRef(request.position);
  const restartAt = useCallback((target: number) => {
    position.current = target;
    setRequest((previous) => ({ ...previous, position: target, attempt: previous.attempt + 1 }));
  }, []);
  const changeAudio = useCallback((track: AudioTrack) => {
    rememberAudioLanguage(track.language);
    setRequest((previous) => ({
      position: position.current,
      attempt: previous.attempt + 1,
      audioTrack: track.index,
      audioLanguage: preferredAudioLanguage(),
    }));
  }, []);
  const onPosition = useCallback((value: number) => {
    position.current = value;
  }, []);

  const start = useQuery({
    queryKey: ["stream-start", hash, request],
    queryFn: () => api.play(hash, request.position, request.audioTrack, request.audioLanguage),
    staleTime: Infinity,
    gcTime: 0,
    retry: false,
  });
  const sessionId = start.data?.session_id;
  const status = useQuery({
    queryKey: ["stream", hash, sessionId],
    queryFn: () => api.stream(hash),
    enabled: sessionId !== undefined,
    gcTime: 0,
    staleTime: 0,
    refetchInterval: ({ state }) => {
      if (state.data?.phase === "failed" || state.error instanceof ApiError) return false;
      return state.data?.phase === "ready" ? 4000 : 1000;
    },
  });

  // Another device can replace the session, and an idle one is stopped.
  const replaced = status.data !== undefined && status.data.session_id !== sessionId;
  const stream = replaced ? start.data : (status.data ?? start.data);
  const ended = replaced || (status.error instanceof ApiError && status.error.status === 404);
  const problem =
    start.error?.message ??
    (stream?.phase === "failed" ? stream.error : null) ??
    (ended ? "This stream was stopped, or it is playing on another device." : null);

  const skip = request.position - (stream?.offset_seconds ?? 0);
  const playable = stream?.phase === "ready" && (stream.finished || stream.encoded_seconds > skip);
  const episode = episodeLabel(item.season, item.episode);

  return (
    <main className="player">
      <title>{`${item.title} – AutoTorrent`}</title>
      <div className="player-top glass">
        <Link to={`/${item.media_type}/${item.tmdb_id}`} aria-label="Back">
          <Icon name="back" />
        </Link>
        <h1>
          {item.title}
          {episode && <small>{episode}</small>}
        </h1>
      </div>
      {problem ? (
        <div className="player-message" role="alert">
          <div className="glass">
            <p>{problem}</p>
            <button type="button" className="primary" autoFocus onClick={() => restartAt(position.current)}>
              Try again
            </button>
            <Link className="button" to={`/${item.media_type}/${item.tmdb_id}`}>
              Choose another release
            </Link>
          </div>
        </div>
      ) : playable ? (
        <VideoStage
          key={stream.session_id + request.attempt}
          hash={hash}
          stream={stream}
          startPosition={request.position}
          onPosition={onPosition}
          onSeekOutside={restartAt}
          subtitle={subtitle}
          onSubtitleChange={setSubtitle}
          onAudioChange={changeAudio}
        />
      ) : (
        <Waiting stream={stream} />
      )}
    </main>
  );
}
