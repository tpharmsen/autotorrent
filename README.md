# AutoTorrent

Self-hosted search, download and streaming of movies and TV shows. Videos can be watched while they download, on any device in your tailnet.

- **Backend** (`backend/`): Python, FastAPI, SQLite, ffmpeg
- **Frontend** (`frontend/`): React, TypeScript, Vite
- **Runs with** Docker Compose: the app and qBittorrent, plus an optional VPN container that qBittorrent cannot bypass

Only download material you have the right to download.

## Install

You need Linux with Docker Compose and Tailscale, and a [TMDB](https://www.themoviedb.org/settings/api) API read access token. A NordVPN subscription is only needed for the optional VPN below.

```bash
mkdir -p data/app downloads && sudo chown 1000:1000 data/app downloads
docker build -t autotorrent .
docker run --rm -it autotorrent python -m autotorrent hash-password
cp .env.example .env    # paste the two printed lines and fill in the rest
docker compose up -d
sudo tailscale serve --bg 5000
```

`tailscale serve status` shows the HTTPS address. The login cookie needs HTTPS; Chrome and Firefox also accept it on `http://localhost`.

To update: `git pull && docker compose up -d --build`.

**Optional VPN:** without it, qBittorrent has your host's own internet connection. To put it behind a NordVPN tunnel:

1. In `.env`, set `COMPOSE_FILE=compose.yaml:compose.vpn.yaml` and the NordVPN username and password.
2. `docker compose up -d` (add `--build` on first use of the new files).

**Torrent source: Prowlarr (Torznab).** The app can search through a Torznab API, which Prowlarr provides for its indexers — more stable than the built-in `scraper` and the only way to use private trackers:

1. In `.env`, set `COMPOSE_FILE=compose.yaml:compose.prowlarr.yaml`, then start only Prowlarr: `docker compose up -d prowlarr`.
2. Open `http://localhost:9696`, create a login when asked, and add an indexer. The app searches the indexer with ID 1, which is the first one you add.
3. Copy the API key from Settings > General into `AUTOTORRENT_TORZNAB_API_KEY` in `.env`, and set `AUTOTORRENT_SOURCES=torznab`.
4. `docker compose up -d`. Repeat this after every change to `.env`; `docker compose restart` does not apply it.

The source can also be `torznab` pointed at a Jackett running elsewhere: set `AUTOTORRENT_TORZNAB_URL` and `AUTOTORRENT_TORZNAB_API_KEY` in `.env` and keep plain `compose.yaml`. With the VPN overlay active, chain the files: `COMPOSE_FILE=compose.yaml:compose.vpn.yaml:compose.prowlarr.yaml`; Prowlarr itself then uses your direct connection for the indexers.

**NVIDIA GPU:** install the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) and uncomment `COMPOSE_FILE` in `.env`. Without a GPU, the app encodes on the CPU at up to 1080p.

**Coming from version 1:** the password hash still works. Existing downloads are not imported.

## Check a new installation

```bash
docker compose ps                                            # qbittorrent and app are healthy
docker compose logs app | grep -i nvidia                     # empty when the GPU is in use
```

With the VPN enabled, also confirm the tunnel is actually what qBittorrent sees:

```bash
docker compose exec qbittorrent curl -s https://ipinfo.io/ip  # not your own IP address
docker compose stop vpn
docker compose exec qbittorrent curl -sm 5 https://ipinfo.io/ip || echo "blocked, as intended"
docker compose up -d
```

## How streaming works

1. qBittorrent downloads the pieces in order, plus the first and last piece.
2. ffmpeg reads the file through a small server inside the app that only listens on localhost. Reads of pieces that have not arrived yet wait, so ffmpeg never sees missing data.
3. ffmpeg writes HLS video and WebVTT subtitles, which the browser plays while they grow.

Seeking beyond the encoded part starts a new encode at that point. Streams nobody watches stop after 10 minutes. Safari blocks automatic playback with sound, so there you press play yourself when a video opens or restarts.

## Disk limit

When downloads and the stream cache exceed `AUTOTORRENT_MAX_LIBRARY_GB`, the oldest *watched* items (90% or more) are deleted. Unwatched items and items being streamed are never deleted automatically.

## Development

Needs [uv](https://docs.astral.sh/uv/), Node 24 or newer, and ffmpeg.

```bash
cd backend && uv sync
uv run pytest && uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run python -m autotorrent serve      # needs AUTOTORRENT_* variables, see config.py

cd frontend && npm ci
npm run dev                             # forwards /api to port 5000
npm test && npm run lint && npm run build
npm run api-types                       # after changing the API
```

To add a torrent source, implement `TorrentSource` from `sources/base.py` and register it in `services.py` and `config.py`. To change the database, edit `db.py` and add a file in `migrations/versions`; migrations run at startup.
