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
    <section className="block">
      <h2>Episodes</h2>
      <div className="seasons" role="group" aria-label="Season">
        {media.seasons.map((entry) => (
          <button
            key={entry.number}
            type="button"
            className={entry.number === season ? "primary" : undefined}
            aria-pressed={entry.number === season}
            onClick={() => {
              if (entry.number === season) return;
              setSeason(entry.number);
              setSelected(null);
            }}
          >
            {entry.name}
          </button>
        ))}
      </div>
      {episodes.isPending && <Loading />}
      {episodes.isError && <ErrorMessage error={episodes.error} onRetry={() => void episodes.refetch()} />}
      {episodes.data && (
        <ol className="episodes glass">
          {episodes.data.map((episode) => {
            const open = selected === episode.number;
            return (
              <li key={episode.number}>
                <button type="button" aria-expanded={open} onClick={() => setSelected(open ? null : episode.number)}>
                  <span className="number">{episode.number}</span>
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
      )}
    </section>
  );
}

const initials = (name: string) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .map((word) => [...word][0])
    .filter((_, index, all) => index === 0 || index === all.length - 1)
    .join("");

function Detail({ media }: { media: MediaDetail }) {
  const backdrop = imageUrl(media.backdrop_path, "w1280");
  const poster = imageUrl(media.poster_path, "w500");
  const years = media.media_type === "tv" && media.end_year !== media.year ? `${media.year}–${media.end_year}` : media.year;
  const facts = [
    years,
    media.runtime_minutes && formatRuntime(media.runtime_minutes),
    media.rating && `★ ${media.rating.toFixed(1)}`,
    ...media.genres,
  ].filter(Boolean);
  return (
    <>
      <title>{`${media.title} – AutoTorrent`}</title>
      {backdrop && <div className="backdrop" style={{ backgroundImage: `url(${backdrop})` }} />}
      <section className="detail">
        {poster && <img className="cover" src={poster} alt="" />}
        <div className="glass">
          <h1>{media.title}</h1>
          <ul className="chips">
            {facts.map((fact, index) => (
              <li key={index}>{fact}</li>
            ))}
          </ul>
          <p>{media.overview}</p>
        </div>
      </section>
      {media.trailer_key && (
        <section className="block">
          <h2>Trailer</h2>
          <iframe
            className="trailer glass"
            title={`Trailer for ${media.title}`}
            src={`https://www.youtube-nocookie.com/embed/${encodeURIComponent(media.trailer_key)}`}
            loading="lazy"
            allow="fullscreen; encrypted-media; picture-in-picture"
          />
        </section>
      )}
      {media.cast.length > 0 && (
        <section className="block">
          <h2>Cast</h2>
          <ul className="cast">
            {media.cast.map((member, index) => (
              <li key={index} className="glass">
                <span className="initials" aria-hidden="true">
                  {initials(member.name)}
                </span>
                <div>
                  <strong>{member.name}</strong>
                  <small>{member.character}</small>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
      {media.media_type === "tv" ? (
        <Episodes media={media} />
      ) : (
        <section className="block">
          <h2>Releases</h2>
          <Releases type="movie" id={media.id} />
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
