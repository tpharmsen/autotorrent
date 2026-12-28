import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { api, type MediaSummary } from "../api/client";
import { LibraryPoster, MediaPoster, Row } from "../components/Poster";
import { ErrorMessage, Loading } from "../components/Status";
import { imageUrl } from "../format";

function Hero({ media }: { media: MediaSummary }) {
  return (
    <section className="hero">
      <div className="hero-art art" style={{ backgroundImage: `url(${imageUrl(media.backdrop_path, "w1280")})` }} />
      <div className="glass">
        <h1>{media.title}</h1>
        <p>{media.overview}</p>
        <Link className="button primary" to={`/${media.media_type}/${media.id}`}>
          View
        </Link>
      </div>
    </section>
  );
}

export function HomePage() {
  const trending = useQuery({ queryKey: ["trending"], queryFn: api.trending });
  // The library needs qBittorrent. If that is down, browsing should still work.
  const library = useQuery({ queryKey: ["library"], queryFn: api.library });
  const unfinished = (library.data?.items ?? [])
    .filter((item) => !item.watched && item.last_watched_at !== null)
    .sort((a, b) => (b.last_watched_at ?? "").localeCompare(a.last_watched_at ?? ""));

  if (trending.isPending) return <Loading />;
  const featured = trending.data?.movies.find((media) => media.backdrop_path);
  return (
    <>
      {featured && <Hero media={featured} />}
      {unfinished.length > 0 && (
        <Row title="Continue watching" wide>
          {unfinished.map((item) => (
            <LibraryPoster key={item.torrent_hash} item={item} />
          ))}
        </Row>
      )}
      {trending.isError && <ErrorMessage error={trending.error} onRetry={() => void trending.refetch()} />}
      {trending.data && (
        <>
          <Row title="Movies">
            {trending.data.movies.map((media) => (
              <MediaPoster key={media.id} media={media} />
            ))}
          </Row>
          <Row title="TV shows">
            {trending.data.tv.map((media) => (
              <MediaPoster key={media.id} media={media} />
            ))}
          </Row>
        </>
      )}
    </>
  );
}
