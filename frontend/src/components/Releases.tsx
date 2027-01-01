import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router";
import { api, type EpisodeRef, type MediaType, type Release } from "../api/client";
import { formatBytes } from "../format";
import { ErrorMessage, Loading } from "./Status";

const QUALITIES = ["all", "2160p", "1080p"] as const;
type Quality = (typeof QUALITIES)[number];
const STORAGE_KEY = "release-quality";

function savedQuality(): Quality {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    return QUALITIES.find((quality) => quality === saved) ?? "all";
  } catch {
    return "all"; // Storage can be blocked.
  }
}

interface Props {
  type: MediaType;
  id: number;
  episode?: EpisodeRef;
}

export function Releases({ type, id, episode }: Props) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [wanted, setWanted] = useState(savedQuality);
  const releases = useQuery({
    queryKey: ["releases", type, id, episode?.season, episode?.episode],
    queryFn: () => api.releases(type, id, episode),
  });
  const add = useMutation({
    mutationFn: (release: Release) =>
      api.add({ media_type: type, tmdb_id: id, ...episode, magnet: release.magnet, release_name: release.name }),
    onSuccess: (item) => {
      queryClient.removeQueries({ queryKey: ["item", item.torrent_hash] });
      void queryClient.invalidateQueries({ queryKey: ["library"] });
      void navigate(`/watch/${item.torrent_hash}`);
    },
  });

  if (releases.isPending) return <Loading label="Searching for releases" />;
  if (releases.isError) return <ErrorMessage error={releases.error} onRetry={() => void releases.refetch()} />;
  if (!releases.data.length) return <p className="empty">No releases found.</p>;
  const available = (quality: Quality) => quality === "all" || releases.data.some((r) => r.quality === quality);
  // A remembered quality that this title does not have would leave the list empty.
  const filter = available(wanted) ? wanted : "all";
  const choose = (quality: Quality) => {
    setWanted(quality);
    try {
      localStorage.setItem(STORAGE_KEY, quality);
    } catch {
      // The choice then only lasts while this list is shown.
    }
  };
  const shown = releases.data.filter((release) => filter === "all" || release.quality === filter);
  return (
    <>
      <div className="filter" role="group" aria-label="Quality">
        {QUALITIES.map((quality) => (
          <button
            key={quality}
            type="button"
            className={quality === filter ? "primary" : undefined}
            aria-pressed={quality === filter}
            disabled={!available(quality)}
            onClick={() => choose(quality)}
          >
            {quality === "all" ? "All" : quality}
          </button>
        ))}
      </div>
      {add.isError && <ErrorMessage error={add.error} />}
      <ul className={episode ? "releases" : "releases glass"}>
        {shown.map((release) => (
          <li key={release.info_hash}>
            <div>
              <strong>{release.name}</strong>
              <ul className="chips">
                {release.quality && <li className="quality">{release.quality}</li>}
                {release.size_bytes !== null && <li>{formatBytes(release.size_bytes)}</li>}
                <li>{release.seeders} seeders</li>
                <li>{release.leechers} leechers</li>
                <li>{release.source}</li>
              </ul>
            </div>
            <button type="button" className="primary" disabled={add.isPending} onClick={() => add.mutate(release)}>
              {add.isPending && add.variables.info_hash === release.info_hash ? "Starting…" : "Watch"}
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}
