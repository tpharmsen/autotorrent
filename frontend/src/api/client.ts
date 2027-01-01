import type { components } from "./schema";

type Schemas = components["schemas"];
export type MediaSummary = Schemas["MediaSummary"];
export type MediaDetail = Schemas["MediaDetail"];
export type MediaLists = Schemas["MediaLists"];
export type Episode = Schemas["Episode"];
export type Release = Schemas["Release"];
export type LibraryItem = Schemas["LibraryItemOut"];
export type Library = Schemas["LibraryOut"];
export type Stream = Schemas["StreamOut"];
export type AudioTrack = Schemas["AudioTrackOut"];
export type MediaType = MediaSummary["media_type"];

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function errorMessage(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json();
    if (body && typeof body === "object" && "detail" in body && typeof body.detail === "string") {
      return body.detail;
    }
  } catch {
    // Not JSON, for example an error page from a proxy.
  }
  return `Request failed (${response.status})`;
}

async function request<T>(method: string, path: string, body?: unknown, keepalive = false): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    keepalive,
    ...(body !== undefined && {
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  });
  if (!response.ok) throw new ApiError(response.status, await errorMessage(response));
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export interface EpisodeRef {
  season: number;
  episode: number;
}

export const api = {
  session: () => request<Schemas["SessionStatus"]>("GET", "/auth/session"),
  login: (password: string) => request<Schemas["SessionStatus"]>("POST", "/auth/login", { password }),
  logout: () => request<Schemas["SessionStatus"]>("POST", "/auth/logout"),

  trending: () => request<MediaLists>("GET", "/trending"),
  search: (query: string) => request<MediaLists>("GET", `/search?${new URLSearchParams({ q: query })}`),
  media: (type: MediaType, id: number) => request<MediaDetail>("GET", `/media/${type}/${id}`),
  episodes: (id: number, season: number) => request<Episode[]>("GET", `/media/tv/${id}/seasons/${season}`),
  releases: (type: MediaType, id: number, ref?: EpisodeRef) => {
    const query = ref ? `?season=${ref.season}&episode=${ref.episode}` : "";
    return request<Release[]>("GET", `/media/${type}/${id}/releases${query}`);
  },

  library: () => request<Library>("GET", "/library"),
  item: (hash: string) => request<LibraryItem>("GET", `/library/${hash}`),
  add: (body: Schemas["AddRequest"]) => request<LibraryItem>("POST", "/library", body),
  remove: (hash: string) => request<undefined>("DELETE", `/library/${hash}`),
  removeAll: () => request<Schemas["DeletedOut"]>("DELETE", "/library"),
  clearStreamCache: () => request<undefined>("DELETE", "/library/stream-cache"),
  /** Survives the page closing, so the last position is not lost. */
  saveProgress: (hash: string, position: number, duration: number | null) =>
    request<undefined>(
      "PUT",
      `/library/${hash}/progress`,
      { position_seconds: position, duration_seconds: duration },
      true,
    ),
  play: (hash: string, position: number, audioTrack: number | null, audioLanguage: string | null) =>
    request<Stream>("POST", `/library/${hash}/stream`, {
      position_seconds: position,
      audio_track: audioTrack,
      audio_language: audioLanguage,
    }),
  stream: (hash: string) => request<Stream>("GET", `/library/${hash}/stream`),
};
