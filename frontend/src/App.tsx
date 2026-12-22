import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense } from "react";
import { Route, Routes } from "react-router";
import { api } from "./api/client";
import { Layout } from "./components/Layout";
import { ErrorMessage, Loading } from "./components/Status";
import { HomePage } from "./pages/HomePage";
import { LibraryPage } from "./pages/LibraryPage";
import { LoginPage } from "./pages/LoginPage";
import { MediaPage } from "./pages/MediaPage";
import { SearchPage } from "./pages/SearchPage";

// The player brings in hls.js, which the other pages do not need.
const WatchPage = lazy(() => import("./pages/WatchPage"));

export function App() {
  const session = useQuery({ queryKey: ["session"], queryFn: api.session, staleTime: Infinity });
  if (session.isPending) return <Loading />;
  if (session.isError) return <ErrorMessage error={session.error} onRetry={() => void session.refetch()} />;
  if (!session.data.authenticated) return <LoginPage />;

  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/watch/:hash" element={<WatchPage />} />
        <Route element={<Layout />}>
          <Route index element={<HomePage />} />
          <Route path="/search" element={<SearchPage />} />
          <Route path="/library" element={<LibraryPage />} />
          <Route path="/movie/:id" element={<MediaPage key="movie" type="movie" />} />
          <Route path="/tv/:id" element={<MediaPage key="tv" type="tv" />} />
          <Route path="*" element={<p className="empty">This page does not exist.</p>} />
        </Route>
      </Routes>
    </Suspense>
  );
}
