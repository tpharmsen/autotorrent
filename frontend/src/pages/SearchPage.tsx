import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";
import { api } from "../api/client";
import { Icon } from "../components/Icon";
import { MediaPoster } from "../components/Poster";
import { ErrorMessage, Loading } from "../components/Status";

function Results({ query }: { query: string }) {
  const results = useQuery({ queryKey: ["search", query], queryFn: () => api.search(query) });
  if (results.isPending) return <Loading label="Searching" />;
  if (results.isError) return <ErrorMessage error={results.error} onRetry={() => void results.refetch()} />;
  const groups = [
    { title: "Movies", items: results.data.movies },
    { title: "TV shows", items: results.data.tv },
  ].filter((group) => group.items.length);
  if (!groups.length) return <p className="empty">Nothing found for “{query}”.</p>;
  return groups.map((group) => (
    <section key={group.title}>
      <h2>{group.title}</h2>
      <div className="grid">
        {group.items.map((media) => (
          <MediaPoster key={media.id} media={media} />
        ))}
      </div>
    </section>
  ));
}

export function SearchPage() {
  const [params, setParams] = useSearchParams();
  const query = params.get("q") ?? "";
  return (
    <>
      <form
        className="search glass"
        role="search"
        onSubmit={(event) => {
          event.preventDefault();
          const value = new FormData(event.currentTarget).get("q");
          if (typeof value === "string" && value.trim()) setParams({ q: value.trim() });
        }}
      >
        <input
          key={query}
          type="search"
          name="q"
          aria-label="Search movies and TV shows"
          placeholder="Search movies and TV shows"
          defaultValue={query}
          autoFocus={!query}
          maxLength={200}
        />
        <button type="submit" className="primary">
          <Icon name="search" />
          Search
        </button>
      </form>
      {query && <Results query={query} />}
    </>
  );
}
