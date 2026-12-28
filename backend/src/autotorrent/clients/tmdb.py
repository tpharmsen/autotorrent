"""Async TMDB client that returns only the fields the UI needs."""

from typing import Any, Literal

import httpx
from pydantic import BaseModel

from autotorrent.errors import NotFoundError, UpstreamError

MediaType = Literal["movie", "tv"]


class MediaSummary(BaseModel):
    id: int
    media_type: MediaType
    title: str
    year: str | None
    poster_path: str | None
    backdrop_path: str | None
    overview: str
    rating: float | None


class CastMember(BaseModel):
    name: str
    character: str
    profile_path: str | None


class Season(BaseModel):
    number: int
    name: str
    episode_count: int


class MediaDetail(MediaSummary):
    end_year: str | None
    runtime_minutes: int | None
    genres: list[str]
    cast: list[CastMember]
    trailer_key: str | None
    seasons: list[Season]


class Episode(BaseModel):
    season: int
    number: int
    name: str
    overview: str
    air_date: str | None
    rating: float | None
    still_path: str | None


def _summary(raw: dict[str, Any], media_type: MediaType) -> dict[str, Any]:
    released = raw.get("release_date" if media_type == "movie" else "first_air_date")
    return {
        "id": raw["id"],
        "media_type": media_type,
        "title": raw.get("title" if media_type == "movie" else "name") or "Untitled",
        "year": released[:4] if released else None,
        "poster_path": raw.get("poster_path"),
        "backdrop_path": raw.get("backdrop_path"),
        "overview": raw.get("overview") or "",
        # TMDB reports 0.0 when nobody has voted.
        "rating": raw.get("vote_average") or None,
    }


def _trailer(raw: dict[str, Any]) -> str | None:
    for video in raw.get("videos", {}).get("results", []):
        if video.get("type") == "Trailer" and video.get("site") == "YouTube":
            return str(video["key"])
    return None


class TmdbClient:
    def __init__(self, http: httpx.AsyncClient, url: str, token: str, language: str) -> None:
        self._http = http
        self._url = url
        self._headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        self._language = language

    async def _get(self, path: str, **params: str) -> dict[str, Any]:
        try:
            response = await self._http.get(
                f"{self._url}/{path}",
                headers=self._headers,
                params={"language": self._language, **params},
            )
        except httpx.HTTPError as exc:
            raise UpstreamError(f"TMDB is unreachable: {type(exc).__name__}") from exc
        if response.status_code == 404:
            raise NotFoundError("Not found on TMDB")
        if not response.is_success:
            raise UpstreamError(f"TMDB returned {response.status_code}")
        data: dict[str, Any] = response.json()
        return data

    async def _list(self, path: str, media_type: MediaType, **params: str) -> list[MediaSummary]:
        data = await self._get(path, **params)
        return [MediaSummary(**_summary(raw, media_type)) for raw in data.get("results", [])]

    async def trending(self, media_type: MediaType) -> list[MediaSummary]:
        return await self._list(f"trending/{media_type}/week", media_type)

    async def search(self, media_type: MediaType, query: str) -> list[MediaSummary]:
        return await self._list(f"search/{media_type}", media_type, query=query)

    async def detail(self, media_type: MediaType, media_id: int) -> MediaDetail:
        raw = await self._get(f"{media_type}/{media_id}", append_to_response="credits,videos")
        last_aired = raw.get("last_air_date")
        episode_runtimes = raw.get("episode_run_time") or [None]
        return MediaDetail(
            **_summary(raw, media_type),
            end_year=last_aired[:4] if last_aired else None,
            runtime_minutes=raw.get("runtime") or episode_runtimes[0],
            genres=[genre["name"] for genre in raw.get("genres", [])],
            cast=[
                CastMember(
                    name=member["name"],
                    character=member.get("character") or "",
                    profile_path=member.get("profile_path"),
                )
                for member in raw.get("credits", {}).get("cast", [])[:12]
            ],
            trailer_key=_trailer(raw),
            # Season 0 holds specials, which the app has always left out.
            seasons=[
                Season(
                    number=season["season_number"],
                    name=season.get("name") or f"Season {season['season_number']}",
                    episode_count=season.get("episode_count") or 0,
                )
                for season in raw.get("seasons", [])
                if season.get("season_number")
            ],
        )

    async def episodes(self, tv_id: int, season: int) -> list[Episode]:
        raw = await self._get(f"tv/{tv_id}/season/{season}")
        return [
            Episode(
                season=season,
                number=episode["episode_number"],
                name=episode.get("name") or f"Episode {episode['episode_number']}",
                overview=episode.get("overview") or "",
                air_date=episode.get("air_date"),
                rating=episode.get("vote_average") or None,
                still_path=episode.get("still_path"),
            )
            for episode in raw.get("episodes", [])
        ]
