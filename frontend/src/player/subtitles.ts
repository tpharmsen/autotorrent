export interface Cue {
  start: number;
  end: number;
  text: string;
}

const TIMING = /^(?:(\d+):)?(\d{2}):(\d{2}\.\d{3}) --> (?:(\d+):)?(\d{2}):(\d{2}\.\d{3})/;

const seconds = (hours: string | undefined, minutes = "0", rest = "0") =>
  Number(hours ?? 0) * 3600 + Number(minutes) * 60 + Number(rest);

/** Parses the simple WebVTT that ffmpeg writes. The last cue may be incomplete. */
export function parseVtt(text: string): Cue[] {
  const cues: Cue[] = [];
  for (const block of text.replaceAll("\r\n", "\n").split(/\n\n+/)) {
    const lines = block.split("\n");
    const at = lines.findIndex((line) => line.includes("-->"));
    const match = TIMING.exec(lines[at] ?? "");
    if (!match) continue;
    const body = lines.slice(at + 1).join("\n").trim();
    if (body) {
      cues.push({ start: seconds(match[1], match[2], match[3]), end: seconds(match[4], match[5], match[6]), text: body });
    }
  }
  return cues;
}

/** Shows a subtitle file that is still being written, adding cues as they appear. */
export function followSubtitles(video: HTMLVideoElement, url: string, language: string, isFinished: () => boolean) {
  const track = video.addTextTrack("subtitles", language, language);
  track.mode = "showing";
  const seen = new Set<string>();
  let timer: number | undefined;
  const abort = new AbortController();

  const refresh = async () => {
    const finished = isFinished();
    let loaded = false;
    try {
      const response = await fetch(url, { signal: abort.signal });
      loaded = response.ok;
      const cues = response.ok ? parseVtt(await response.text()) : [];
      // Hold back the last cue until the file is complete; it may be half-written.
      for (const cue of finished ? cues : cues.slice(0, -1)) {
        const key = `${cue.start}|${cue.end}|${cue.text}`;
        if (seen.has(key)) continue;
        seen.add(key);
        track.addCue(new VTTCue(cue.start, cue.end, cue.text));
      }
    } catch {
      // Aborted, or a network problem that the next attempt may not have.
    }
    if (!abort.signal.aborted && !(finished && loaded)) timer = window.setTimeout(() => void refresh(), 5000);
  };
  void refresh();

  return () => {
    abort.abort();
    window.clearTimeout(timer);
    // Text tracks cannot be removed from a video, only emptied and disabled.
    track.mode = "hidden";
    for (const cue of Array.from(track.cues ?? [])) track.removeCue(cue);
    track.mode = "disabled";
  };
}
