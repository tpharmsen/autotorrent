import type { ReactNode } from "react";
import { Link } from "react-router";
import type { LibraryItem, MediaSummary } from "../api/client";
import { episodeLabel, imageUrl } from "../format";

interface PosterProps {
  to: string;
  title: string;
  subtitle?: string | null;
  posterPath: string | null;
  progress?: number;
}

export function Poster({ to, title, subtitle, posterPath, progress }: PosterProps) {
  const image = imageUrl(posterPath, "w342");
  return (
    <Link className="poster" to={to}>
      <div className="poster-image">
        {image ? <img src={image} alt="" loading="lazy" /> : <span>{title}</span>}
        {progress !== undefined && (
          <div className="progress" role="progressbar" aria-label="Watched" aria-valuenow={Math.round(progress * 100)}>
            <div style={{ width: `${progress * 100}%` }} />
          </div>
        )}
      </div>
      <strong>{title}</strong>
      {subtitle && <small>{subtitle}</small>}
    </Link>
  );
}

export function MediaPoster({ media }: { media: MediaSummary }) {
  return (
    <Poster
      to={`/${media.media_type}/${media.id}`}
      title={media.title}
      subtitle={media.year}
      posterPath={media.poster_path}
    />
  );
}

export function watchedFraction(item: LibraryItem): number {
  return item.duration_seconds ? Math.min(item.position_seconds / item.duration_seconds, 1) : 0;
}

export function LibraryPoster({ item }: { item: LibraryItem }) {
  return (
    <Poster
      to={`/watch/${item.torrent_hash}`}
      title={item.title}
      subtitle={episodeLabel(item.season, item.episode)}
      posterPath={item.poster_path}
      progress={watchedFraction(item)}
    />
  );
}

export function Row({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="row">
      <h2>{title}</h2>
      <div className="row-items">{children}</div>
    </section>
  );
}
