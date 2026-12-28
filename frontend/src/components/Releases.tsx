import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { api, type EpisodeRef, type MediaType, type Release } from "../api/client";
import { formatBytes } from "../format";
import { ErrorMessage, Loading } from "./Status";

interface Props {
  type: MediaType;
  id: number;
  episode?: EpisodeRef;
}

export function Releases({ type, id, episode }: Props) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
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
  return (
    <>
      {add.isError && <ErrorMessage error={add.error} />}
      <ul className={episode ? "releases" : "releases glass"}>
        {releases.data.map((release) => (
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
