import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { LibraryItem, Stream } from "./api/client";
import { App } from "./App";

const HASH = "a".repeat(40);
const media = {
  id: 1, media_type: "movie", title: "Open Film", year: "2010", poster_path: null, backdrop_path: null,
  overview: "About a film", rating: 7.5, end_year: null, runtime_minutes: 90, genres: ["Drama"], cast: [],
  trailer_key: null, seasons: [],
};
const item: LibraryItem = {
  torrent_hash: HASH, media_type: "movie", tmdb_id: 1, season: null, episode: null, title: "Open Film",
  release_name: "Open Film 1080p", poster_path: null, backdrop_path: null, added_at: "2026-01-01T00:00:00Z",
  last_watched_at: "2026-01-02T00:00:00Z", watched: false, position_seconds: 60, duration_seconds: 120,
  download: { state: "downloading", size_bytes: 1000, completed_bytes: 500, speed_bytes_per_second: 0, seeds: 1 },
};
const failed: Stream = {
  session_id: "s", phase: "failed", error: "The download stalled.", buffered_bytes: 0, required_bytes: 0,
  offset_seconds: 60, encoded_seconds: 0, finished: false, duration_seconds: null, playlist_url: "", subtitles: [], audio_tracks: [], audio_track: null,
};
const release = {
  name: "Open Film 1080p", quality: "1080p", size_bytes: 1024 ** 3, seeders: 5, leechers: 1,
  magnet: "magnet:?x", info_hash: HASH, source: "scraper",
};

let routes: Record<string, unknown>;
const calls: { key: string; body: unknown }[] = [];

beforeEach(() => {
  calls.length = 0;
  vi.stubGlobal("scrollTo", vi.fn(() => Promise.resolve())); // As in current Chrome.
  routes = {
    "GET /api/auth/session": { authenticated: true },
    "GET /api/trending": { movies: [media], tv: [] },
    "GET /api/media/movie/1": media,
    "GET /api/media/movie/1/releases": [release],
    "GET /api/library": { items: [item], downloads_bytes: 2000, stream_cache_bytes: 0, limit_bytes: 1000 },
    "POST /api/library": item,
    [`GET /api/library/${HASH}`]: item,
    [`POST /api/library/${HASH}/stream`]: failed,
    [`GET /api/library/${HASH}/stream`]: failed,
  };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${url}`;
    calls.push({ key, body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined });
    const body = routes[key];
    return body === undefined ? Response.json({ detail: `No route ${key}` }, { status: 404 }) : Response.json(body);
  }));
});
afterEach(cleanup);

function open(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

test("signs in and shows the home page", async () => {
  routes["GET /api/auth/session"] = { authenticated: false };
  routes["POST /api/auth/login"] = { authenticated: true };
  open("/");
  await userEvent.type(await screen.findByLabelText("Password"), "secret{Enter}");
  await screen.findByRole("heading", { name: "Continue watching" });
  expect(calls.find((call) => call.key.endsWith("login"))?.body).toEqual({ password: "secret" });
});

test("signing out returns to the login page", async () => {
  routes["POST /api/auth/logout"] = { authenticated: false };
  open("/library");
  await userEvent.click(await screen.findByRole("button", { name: "Sign out" }));
  await screen.findByLabelText("Password");
  expect(screen.queryByRole("navigation")).toBeNull();
});

test("home still works when the library is unavailable", async () => {
  delete routes["GET /api/library"];
  open("/");
  await screen.findByRole("heading", { name: "Movies" });
  expect(screen.queryByText("Continue watching")).toBeNull();
});

test("picking a release opens the player at the saved position, and failures can be retried", async () => {
  open("/movie/1");
  await userEvent.click(await screen.findByRole("button", { name: "Watch" }));
  await screen.findByText("The download stalled.");
  const plays = () => calls.filter((call) => call.key === `POST /api/library/${HASH}/stream`);
  expect(plays()).toHaveLength(1);
  expect(plays()[0]?.body).toEqual({ position_seconds: 60, audio_track: null, audio_language: null });
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  await vi.waitFor(() => expect(plays()).toHaveLength(2));
});

test("releases can be filtered by quality, and the choice is remembered", async () => {
  routes["GET /api/media/movie/1/releases"] = [
    release,
    { ...release, name: "Open Film 2160p", quality: "2160p", info_hash: "b".repeat(40) },
  ];
  open("/movie/1");
  await userEvent.click(await screen.findByRole("button", { name: "2160p" }));
  expect(screen.queryByText("Open Film 1080p")).toBeNull();
  cleanup();
  open("/movie/1");
  await screen.findByText("Open Film 2160p");
  expect(screen.queryByText("Open Film 1080p")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "All" }));
  await screen.findByText("Open Film 1080p");
});

test("library shows usage and asks before deleting", async () => {
  const confirm = vi.fn(() => false);
  vi.stubGlobal("confirm", confirm);
  open("/library");
  await screen.findByText(/Over the limit/);
  await userEvent.click(screen.getByRole("button", { name: "Delete Open Film" }));
  expect(confirm).toHaveBeenCalledOnce();
  expect(calls.some((call) => call.key.startsWith("DELETE"))).toBe(false);
});
