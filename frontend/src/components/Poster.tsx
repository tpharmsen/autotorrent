import type { ReactNode } from "react";
import { Link } from "react-router";
import type { LibraryItem, MediaSummary } from "../api/client";
import { episodeLabel, formatRuntime, imageUrl } from "../format";

interface PosterProps {
  to: string;
  title: string;
  subtitle?: string | null;
  image: string | undefined;
  /** Shown over the artwork of something partly watched. */
  resume?: { progress: number; label: string | null };
}

export function Poster({ to, title, subtitle, image, resume }: PosterProps) {
  return (
    <Link className="poster" to={to}>
      <div className="poster-image art">
        {image ? <img src={image} alt="" loading="lazy" /> : <span>{title}</span>}
        {resume && (
          <div className="resume">
            {resume.label && <span>{resume.label}</span>}
            <div
              className="progress"
              role="progressbar"
              aria-label="Watched"
              aria-valuenow={Math.round(resume.progress * 100)}
            >
              <div style={{ width: `${resume.progress * 100}%` }} />
            </div>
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
      image={imageUrl(media.poster_path, "w342")}
    />
  );
}

export function watchedFraction(item: LibraryItem): number {
  return item.duration_seconds ? Math.min(item.position_seconds / item.duration_seconds, 1) : 0;
}

function timeLeft(item: LibraryItem): string | null {
  if (!item.duration_seconds) return null;
  const minutes = Math.ceil(Math.max(0, item.duration_seconds - item.position_seconds) / 60);
  return `${formatRuntime(minutes)} left`;
}

/** A wide card for the "Continue watching" row. */
export function LibraryPoster({ item }: { item: LibraryItem }) {
  return (
    <Poster
      to={`/watch/${item.torrent_hash}`}
      title={item.title}
      subtitle={episodeLabel(item.season, item.episode)}
      image={imageUrl(item.backdrop_path ?? item.poster_path, "w780")}
      resume={{ progress: watchedFraction(item), label: timeLeft(item) }}
    />
  );
}

export function Row({ title, wide, children }: { title: string; wide?: boolean; children: ReactNode }) {
  return (
    <section className="row">
      <h2>{title}</h2>
      <div className={wide ? "row-items wide" : "row-items"}>{children}</div>
    </section>
  );
}
