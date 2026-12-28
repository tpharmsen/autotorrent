import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import { Icon } from "../components/Icon";

export function LoginPage() {
  const queryClient = useQueryClient();
  const [password, setPassword] = useState("");
  const login = useMutation({
    mutationFn: api.login,
    onSuccess: (session) => queryClient.setQueryData(["session"], session),
  });
  return (
    <main className="login">
      <form
        className="glass"
        onSubmit={(event) => {
          event.preventDefault();
          login.mutate(password);
        }}
      >
        <div className="logo">
          <Icon name="play" />
        </div>
        <h1>AutoTorrent</h1>
        <label>
          Password
          <input
            type="password"
            autoComplete="current-password"
            required
            autoFocus
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </label>
        {login.isError && <p role="alert">{login.error.message}</p>}
        <button type="submit" className="primary" disabled={login.isPending}>
          {login.isPending ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </main>
  );
}
