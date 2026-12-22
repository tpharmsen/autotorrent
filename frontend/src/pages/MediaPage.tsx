import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useParams } from "react-router";
import { api, type MediaDetail, type MediaType } from "../api/client";
import { Releases } from "../components/Releases";
import { ErrorMessage, Loading } from "../components/Status";
import { formatRuntime, imageUrl } from "../format";

function Episodes({ media }: { media: MediaDetail }) {
  const [season, setSeason] = useState(media.seasons[0]?.number ?? 1);
  const [selected, setSelected] = useState<number | null>(null);
  const episodes = useQuery({
    queryKey: ["episodes", media.id, season],
    queryFn: () => api.episodes(media.id, season),
  });
  if (!media.seasons.length) return <p className="empty">No seasons have been announced.</p>;
  return (
    <section>
      <div className="section-head">
        <h2>Episodes</h2>
        <select
          aria-label="Season"
          value={season}
          onChange={(event) => {
            setSeason(Number(event.target.value));
            setSelected(null);
          }}
        >
          {media.seasons.map((entry) => (
            <option key={entry.number} value={entry.number}>
              {entry.name}
            </option>
          ))}
        </select>
      </div>
      {episodes.isPending && <Loading />}
      {episodes.isError && <ErrorMessage error={episodes.error} onRetry={() => void episodes.refetch()} />}
      <ol className="episodes">
        {episodes.data?.map((episode) => {
          const open = selected === episode.number;
          return (
            <li key={episode.number}>
              <button type="button" aria-expanded={open} onClick={() => setSelected(open ? null : episode.number)}>
                <span>{episode.number}</span>
                <span>
                  <strong>{episode.name}</strong>
                  <small>{episode.air_date}</small>
                </span>
              </button>
              {open && (
                <div className="episode-detail">
                  <p>{episode.overview}</p>
                  <Releases type="tv" id={media.id} episode={{ season, episode: episode.number }} />
                </div>
              )}
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function Detail({ media }: { media: MediaDetail }) {
  const backdrop = imageUrl(media.backdrop_path, "w1280");
  const poster = imageUrl(media.poster_path, "w500");
  const years = media.media_type === "tv" && media.end_year !== media.year ? `${media.year}–${media.end_year}` : media.year;
  const facts = [
    years,
    media.runtime_minutes && formatRuntime(media.runtime_minutes),
    media.rating && `${media.rating.toFixed(1)} / 10`,
    media.genres.join(", "),
  ].filter(Boolean);
  return (
    <>
      <title>{`${media.title} – AutoTorrent`}</title>
      <section className="detail" style={backdrop ? { backgroundImage: `url(${backdrop})` } : undefined}>
        {poster && <img src={poster} alt="" />}
        <div>
          <h1>{media.title}</h1>
          <p className="facts">{facts.join(" · ")}</p>
          <p>{media.overview}</p>
        </div>
      </section>
      {media.media_type === "tv" ? (
        <Episodes media={media} />
      ) : (
        <section>
          <h2>Releases</h2>
          <Releases type="movie" id={media.id} />
        </section>
      )}
      {media.cast.length > 0 && (
        <section>
          <h2>Cast</h2>
          <ul className="cast">
            {media.cast.map((member, index) => (
              <li key={index}>
                <strong>{member.name}</strong>
                <small>{member.character}</small>
              </li>
            ))}
          </ul>
        </section>
      )}
      {media.trailer_key && (
        <section>
          <h2>Trailer</h2>
          <iframe
            className="trailer"
            title={`Trailer for ${media.title}`}
            src={`https://www.youtube-nocookie.com/embed/${encodeURIComponent(media.trailer_key)}`}
            loading="lazy"
            allow="fullscreen; encrypted-media; picture-in-picture"
          />
        </section>
      )}
    </>
  );
}

export function MediaPage({ type }: { type: MediaType }) {
  const id = Number(useParams().id);
  const media = useQuery({ queryKey: ["media", type, id], queryFn: () => api.media(type, id) });
  if (media.isPending) return <Loading />;
  if (media.isError) return <ErrorMessage error={media.error} onRetry={() => void media.refetch()} />;
  return <Detail key={media.data.id} media={media.data} />;
}
