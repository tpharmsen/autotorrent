import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { api, type Library, type LibraryItem } from "../api/client";
import { watchedFraction } from "../components/Poster";
import { ErrorMessage, Loading } from "../components/Status";
import { episodeLabel, formatBytes, formatTime, imageUrl } from "../format";

function downloadLabel(item: LibraryItem): string {
  const download = item.download;
  if (!download) return "Missing from qBittorrent";
  if (!download.size_bytes) return "Finding peers";
  if (download.completed_bytes >= download.size_bytes) return formatBytes(download.size_bytes);
  const percent = Math.floor((download.completed_bytes / download.size_bytes) * 100);
  return `${percent}% of ${formatBytes(download.size_bytes)} · ${formatBytes(download.speed_bytes_per_second)}/s`;
}

function watchLabel(item: LibraryItem): string {
  if (item.watched) return "Watched";
  if (!item.position_seconds || !item.duration_seconds) return "Not started";
  return `${formatTime(item.duration_seconds - item.position_seconds)} left`;
}

function Usage({ library }: { library: Library }) {
  const used = library.downloads_bytes + library.stream_cache_bytes;
  const limit = library.limit_bytes;
  const over = limit !== null && used > limit;
  return (
    <div className="usage glass">
      <p>
        <strong>
          {formatBytes(used)}
          {limit === null ? " used" : ` of ${formatBytes(limit)} used`}
        </strong>
        <small> ({formatBytes(library.stream_cache_bytes)} stream cache)</small>
      </p>
      {limit !== null && (
        <div
          className={used > limit * 0.9 ? "progress high" : "progress"}
          role="meter"
          aria-label="Disk usage"
          aria-valuemin={0}
          aria-valuemax={limit}
          aria-valuenow={Math.min(used, limit)}
        >
          <div style={{ width: `${limit ? Math.min(used / limit, 1) * 100 : 100}%` }} />
        </div>
      )}
      {over && <p role="alert">Over the limit. Only watched items are removed automatically.</p>}
    </div>
  );
}

export function LibraryPage() {
  const queryClient = useQueryClient();
  const library = useQuery({ queryKey: ["library"], queryFn: api.library, refetchInterval: 5000 });
  const onSettled = () => queryClient.invalidateQueries({ queryKey: ["library"] });
  const remove = useMutation({ mutationFn: api.remove, onSettled });
  const removeAll = useMutation({ mutationFn: api.removeAll, onSettled });
  const clearCache = useMutation({ mutationFn: api.clearStreamCache, onSettled });
  const failure = remove.error ?? removeAll.error ?? clearCache.error;

  if (library.isPending) return <Loading />;
  if (library.isError) return <ErrorMessage error={library.error} onRetry={() => void library.refetch()} />;
  const { items } = library.data;
  return (
      <>
        <title>Library – AutoTorrent</title>
        <div className="section-head">
          <h1>Library</h1>
          <div className="actions">
            <button
              type="button"
              disabled={clearCache.isPending}
              onClick={() => {
                if (window.confirm("Stop all streams and clear the stream cache? Downloads are kept.")) {
                  clearCache.mutate();
                }
              }}
            >
              Clear stream cache
            </button>
            <button
              type="button"
              className="danger"
              disabled={removeAll.isPending || !items.length}
              onClick={() => {
                if (window.confirm(`Delete all ${items.length} items and their files?`)) removeAll.mutate();
              }}
            >
              Delete everything
            </button>
          </div>
        </div>
        <Usage library={library.data} />
        {failure && <ErrorMessage error={failure} />}
        {!items.length && <p className="empty">Nothing here yet. Search for something to watch.</p>}
        <ul className="library">
          {items.map((item) => {
            const image = imageUrl(item.backdrop_path ?? item.poster_path, "w780");
            return (
              <li key={item.torrent_hash} className="glass">
                <div className="art">{image && <img src={image} alt="" loading="lazy" />}</div>
                <div className="body">
                  <strong>{item.title}</strong>
                  <small>{[episodeLabel(item.season, item.episode), item.release_name].filter(Boolean).join(" · ")}</small>
                  <small>{`${downloadLabel(item)} · ${watchLabel(item)}`}</small>
                  <div className="progress" aria-hidden="true">
                    <div style={{ width: `${watchedFraction(item) * 100}%` }} />
                  </div>
                  <div className="actions">
                    {item.download && (
                      <Link className="button primary" to={`/watch/${item.torrent_hash}`}>
                        {item.position_seconds && !item.watched ? "Resume" : "Watch"}
                      </Link>
                    )}
                    <button
                      type="button"
                      className="danger"
                      aria-label={`Delete ${item.title}`}
                      disabled={remove.isPending}
                      onClick={() => {
                        if (window.confirm(`Delete ${item.title} and its files?`)) remove.mutate(item.torrent_hash);
                      }}
                    >
                      Delete
                    </button>
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      </>
  );
}
