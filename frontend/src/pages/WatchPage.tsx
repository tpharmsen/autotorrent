import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router";
import { api } from "../api/client";
import { ErrorMessage, Loading } from "../components/Status";
import { Player } from "../player/Player";

export default function WatchPage() {
  const { hash = "" } = useParams();
  // Always fresh, because the saved position decides where playback starts.
  const item = useQuery({
    queryKey: ["item", hash],
    queryFn: () => api.item(hash),
    gcTime: 0,
    staleTime: Infinity,
  });
  if (item.isPending) return <Loading />;
  if (item.isError) return <ErrorMessage error={item.error} onRetry={() => void item.refetch()} />;
  return <Player key={hash} item={item.data} />;
}
