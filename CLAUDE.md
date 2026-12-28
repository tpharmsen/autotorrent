# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

AutoTorrent is a self-hosted app to search, download and stream movies and TV, playing videos while they are still downloading. FastAPI/SQLite/ffmpeg backend, React/Vite frontend, deployed with Docker Compose next to qBittorrent.

This describes version 2, a full rewrite, now on `main` (version 1 is kept on the `v1` branch). The root-level `app/`, `venv/`, `node_modules/` and `temp/`, plus `notes.txt`, `test.ipynb` and `docs/notes.txt`, are left over from version 1 or local scratch files, not part of the current app.

## Commands

Backend, from `backend/` (needs uv, Python 3.14, ffmpeg):

```bash
uv sync
uv run pytest
uv run pytest -m "not ffmpeg"                 # skip the slower tests that run real ffmpeg
uv run pytest tests/test_sources.py -k magnet # one file / matching tests
uv run ruff check . && uv run ruff format --check . && uv run mypy   # mypy is strict
uv run python -m autotorrent serve            # port 5000
```

Frontend, from `frontend/` (needs Node 24+):

```bash
npm ci
npm test
npx vitest run src/player/subtitles.test.ts   # one file; add -t "name" for one test
npm run lint && npm run typecheck
npm run build
npm run dev                                   # proxies /api to 127.0.0.1:5000
npm run api-types                             # regenerate openapi.json and src/api/schema.d.ts
```

CI (`.github/workflows/ci.yml`) runs all of these checks plus `docker build .`, and fails if `frontend/openapi.json` differs from the output of `python -m autotorrent openapi`. **Run `npm run api-types` after any change to a route or API model**, and never edit those two generated files by hand.

### Running locally outside Docker

- Settings come only from `AUTOTORRENT_*` environment variables (`config.py`). The app does not load `.env` itself; Compose passes it in.
- Startup fails without `AUTOTORRENT_PASSWORD_HASH`, `AUTOTORRENT_SESSION_SECRET`, `AUTOTORRENT_TMDB_TOKEN`, `AUTOTORRENT_QBITTORRENT_PASSWORD` and the settings of each enabled source (see Configuration).
- `data_dir` and `downloads_dir` default to `/data` and `/downloads`, so override them.
- With `npm run dev`, set `AUTOTORRENT_PUBLIC_ORIGIN` to the Vite origin (`http://localhost:5173`). The Vite proxy rewrites `Host`, so otherwise `check_origin` rejects login and every other write with a 403.

## Backend architecture (`backend/src/autotorrent/`)

`app.py:create_app` is the factory. Its lifespan runs the Alembic migrations, then `services.py:open_services` builds every client and service from `Settings` into one frozen `Services` object. Routes receive it as `ServicesDep`; there are no module-level singletons. Routes in `api/` stay thin: they convert between Pydantic models and the services.

- **Errors:** domain code raises subclasses of `AutoTorrentError` (`errors.py`), each with its HTTP status; one handler in `app.py` turns them into `{"detail": ...}`, which the frontend shows to the user. Clients convert `httpx` failures to `UpstreamError`.
- **Auth:** one password and a signed cookie. New routes belong on the `private` router in `app.py`, which applies `require_login` and `check_origin`.
- **State:** SQLite holds only `LibraryItem` (what a torrent is, and watch progress), keyed by torrent hash. Live download state always comes from qBittorrent, and streaming sessions exist only in memory (`data_dir/hls` is wiped at startup).
- **Maintenance loop** (`app.py`): stops streams idle for 10 minutes and enforces the disk limit. `LibraryService.enforce_limit` deletes only watched (≥90%) items that are not streaming; keep that guarantee.
- **Sources:** to add one, implement the `TorrentSource` protocol (`sources/base.py`) and register it in `config.py` and `services.py`. `SourceService` queries all enabled sources, deduplicates by info hash, and fails only if every source fails.
- **Schema changes:** edit `db.py` and add a file in `migrations/versions/`.

### Streaming pipeline (`streaming/`)

This is the core of the app and spans several files:

1. `StreamManager.play` keeps at most one session per torrent. It reuses the session if it covers the requested position (or will soon), and otherwise stops it and starts a new one with `offset` at that position. So a seek past the encoded part is a new ffmpeg run.
2. The session goes through `metadata → buffering → preparing → ready` (or `failed`), which the frontend polls.
3. `DownloadTracker`/`FileLayout` (`pieces.py`) map qBittorrent piece states to readable byte ranges. A piece counts only after two consecutive polls report it, because qBittorrent can report it before it is on disk. Files can start partway through a piece in multi-file torrents; when unsure, round in the safe direction.
4. ffmpeg never opens the file directly. It reads from `SourceServer`, a loopback HTTP server with range support that holds back reads of missing bytes. This keeps ffmpeg from reading holes in the sparse file while still letting it seek to an index at the end.
5. A single ffmpeg pass writes the HLS playlist, segments and one growing WebVTT file per text subtitle. NVENC is chosen by a test encode at startup, with the CPU (max 1080p) as fallback.

qBittorrent and the app may see the downloads folder at different paths; `StreamManager._locate` translates between them and rejects anything outside `downloads_dir`.

## Frontend architecture (`frontend/src/`)

- All requests go through `api/client.ts`, whose types come from the generated `schema.d.ts`. Server state lives in TanStack Query; any 401 resets the `["session"]` query (`main.tsx`), which makes `App` show the login page.
- **Player time:** `video.currentTime` is relative to the stream. The position in the movie is `offset_seconds + currentTime`; saved progress and the seek bar use movie time. Subtitle cues use stream time.
- `player/Player.tsx` starts and polls the session and handles it being replaced or stopped. `player/VideoStage.tsx` handles hls.js (native HLS as fallback), the controls and saving progress; seeks outside the encoded range go back to `Player` through `onSeekOutside`.
- `followSubtitles` re-fetches the growing WebVTT file and holds back the last cue until the stream is finished, since it may be half-written.
- `spatialNavigation.ts` moves focus with the arrow keys for TV remotes, so interactive elements must be real focusable `a`/`button`/`input`/`select` elements.
- The backend serves the built frontend (`AUTOTORRENT_FRONTEND_DIR`) with a strict Content Security Policy. A new external image, frame or script host must be added to `_SECURITY_HEADERS` in `app.py`; this does not show up under `npm run dev`.

## Tests

- Backend tests use the `settings` fixture (`conftest.py`), `respx` for HTTP, and `FakeQBittorrent` (`fakes.py`), whose file fills in piece by piece on disk. `test_streaming.py` runs the pipeline against it with real ffmpeg.
- pytest-asyncio is in auto mode, so async tests need no marker.

## Conventions

- The code targets Python 3.14, so `except A, B:` without parentheses is valid (PEP 758) and annotations may refer to later or enclosing classes without quotes.

## Configuration

`.env.example` is the template for the `.env` that Compose reads; `config.py` has the full list of app settings and defaults. When adding a setting that users should know about, add it to both.

- **Login:** `python -m autotorrent hash-password` prints `AUTOTORRENT_PASSWORD_HASH` and `AUTOTORRENT_SESSION_SECRET`. Values containing `$`, such as the hash, need single quotes in `.env`, or Compose expands them. Setting `AUTOTORRENT_PUBLIC_ORIGIN` to the address opened in the browser is recommended.
- **TMDB:** `AUTOTORRENT_TMDB_TOKEN` is the API read access token.
- **Sources:** `AUTOTORRENT_SOURCES` is `scraper` (default), `torznab`, or both separated by a comma. `scraper` requires `AUTOTORRENT_SCRAPER_URL`, to which the app appends `/<query>`. `torznab` requires `AUTOTORRENT_TORZNAB_URL` (set by `compose.prowlarr.yaml` when that overlay is used) and `AUTOTORRENT_TORZNAB_API_KEY`.
- **Optional:** `AUTOTORRENT_MAX_LIBRARY_GB` (template 200, code default 0 = no limit) and `AUTOTORRENT_ENCODER` (`auto`, `nvenc` or `cpu`; `nvenc` stops startup if it does not work).
- **Read by Compose, not by the app** (no `AUTOTORRENT_` prefix): `QBITTORRENT_PASSWORD` (any long random password; `compose.yaml` gives it to both containers), `NORDVPN_SERVICE_USERNAME`/`NORDVPN_SERVICE_PASSWORD` (NordVPN *service credentials*, not the account login), `VPN_COUNTRIES`, `PORT`, `LAN_ADDRESS` (also publish the app on this home network address; plain HTTP, so it needs `AUTOTORRENT_COOKIE_SECURE=false`), `TZ` and `COMPOSE_FILE`.

## Deployment

`compose.yaml` runs the app and qBittorrent. Overlays are enabled through `COMPOSE_FILE` in `.env`: `compose.vpn.yaml` (puts qBittorrent in the VPN container's network, so the app reaches it at `http://vpn:8080`), `compose.prowlarr.yaml` (Torznab source) and `compose.nvidia.yaml` (GPU encoding). The app port is bound to localhost, and `tailscale serve` provides the HTTPS that the login cookie needs. See `README.md` for installation.
