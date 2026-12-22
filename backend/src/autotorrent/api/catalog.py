import asyncio
from typing import Annotated

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel

from autotorrent.api.deps import ServicesDep
from autotorrent.clients.tmdb import Episode, MediaDetail, MediaSummary, MediaType
from autotorrent.library import MediaRef, episode_tag
from autotorrent.sources.base import Release

router = APIRouter(tags=["catalog"])

MediaId = Annotated[int, Path(gt=0)]


class MediaLists(BaseModel):
    movies: list[MediaSummary]
    tv: list[MediaSummary]


@router.get("/trending")
async def trending(services: ServicesDep) -> MediaLists:
    movies, tv = await asyncio.gather(services.tmdb.trending("movie"), services.tmdb.trending("tv"))
    return MediaLists(movies=movies, tv=tv)


@router.get("/search")
async def search(
    services: ServicesDep, q: Annotated[str, Query(min_length=1, max_length=200)]
) -> MediaLists:
    movies, tv = await asyncio.gather(
        services.tmdb.search("movie", q), services.tmdb.search("tv", q)
    )
    return MediaLists(movies=movies, tv=tv)


@router.get("/media/{media_type}/{media_id}")
async def media_detail(
    services: ServicesDep, media_type: MediaType, media_id: MediaId
) -> MediaDetail:
    return await services.tmdb.detail(media_type, media_id)


@router.get("/media/tv/{media_id}/seasons/{season}")
async def season_episodes(
    services: ServicesDep, media_id: MediaId, season: Annotated[int, Path(ge=1)]
) -> list[Episode]:
    return await services.tmdb.episodes(media_id, season)


@router.get("/media/{media_type}/{media_id}/releases")
async def releases(
    services: ServicesDep,
    media_type: MediaType,
    media_id: MediaId,
    season: Annotated[int | None, Query(ge=1)] = None,
    episode: Annotated[int | None, Query(ge=1)] = None,
) -> list[Release]:
    ref = MediaRef(media_type, media_id, season, episode)
    detail = await services.tmdb.detail(media_type, media_id)
    tag = episode_tag(ref.season, ref.episode)
    return await services.sources.search(f"{detail.title} {tag}" if tag else detail.title)
