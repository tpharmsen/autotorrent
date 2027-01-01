import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { NavLink, Outlet, useLocation } from "react-router";
import { api } from "../api/client";
import { Icon } from "./Icon";

export function Layout() {
  const queryClient = useQueryClient();
  const { pathname } = useLocation();
  const logout = useMutation({
    mutationFn: api.logout,
    onSuccess: (session) => {
      // Update the session in place: App stops noticing changes if that query is removed.
      queryClient.setQueryData(["session"], session);
      queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== "session" });
    },
  });
  useEffect(() => {
    // Newer browsers return a promise here, which must not become the cleanup function.
    void window.scrollTo(0, 0);
  }, [pathname]);

  return (
    <>
      <header className="nav glass">
        <span className="brand">AutoTorrent</span>
        <nav aria-label="Main">
          <NavLink to="/" end>
            <Icon name="home" />
            Home
          </NavLink>
          <NavLink to="/search">
            <Icon name="search" />
            Search
          </NavLink>
          <NavLink to="/library">
            <Icon name="library" />
            Library
          </NavLink>
          <button type="button" onClick={() => logout.mutate()} disabled={logout.isPending}>
            <Icon name="logout" />
            Sign out
          </button>
        </nav>
      </header>
      <main className="page">
        <Outlet />
      </main>
    </>
  );
}
