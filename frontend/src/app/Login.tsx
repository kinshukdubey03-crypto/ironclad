import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, describeError, setCsrf } from "../api/client";
import { Button, ErrorPanel, Field } from "../components/ui";

export default function Login() {
  const [token, setToken] = useState("");
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: () =>
      api<{ authenticated: boolean; csrf_token: string; expires_at: number }>("/auth/session", {
        method: "POST",
        body: { token },
      }),
    onSuccess: (data) => {
      setCsrf(data.csrf_token);
      setToken("");
      window.dispatchEvent(new CustomEvent("ironclad:authenticated"));
      queryClient.invalidateQueries();
    },
  });

  return (
    <main className="login-shell">
      <div className="card login-card">
        <div className="brand" style={{ border: "none", padding: 0, marginBottom: "1rem" }}>
          <div className="brand-name">IRONCLAD</div>
          <div className="brand-tag">Your data. Protected. Verified. Recoverable.</div>
        </div>
        <h1>Sign in</h1>
        <p className="muted small">
          Use the bootstrap token from your IRONCLAD config directory, or any API token you
          were given. The token is exchanged for a SameSite session cookie.
        </p>
        <form
          className="mt1"
          onSubmit={(event) => {
            event.preventDefault();
            if (token.length >= 8) mutation.mutate();
          }}
        >
          <Field label="Bootstrap token" htmlFor="token" hint="Read with: cat ~/.config/ironclad/api_token">
            <input
              id="token"
              type="password"
              autoComplete="off"
              value={token}
              onChange={(event) => setToken(event.target.value)}
              placeholder="paste token"
              required
              minLength={8}
            />
          </Field>
          {mutation.isError && <ErrorPanel error={mutation.error} />}
          <Button type="submit" variant="primary" disabled={mutation.isPending || token.length < 8}>
            {mutation.isPending ? "Signing in…" : "Sign in"}
          </Button>
          {mutation.isError && (
            <p className="faint small mt1">
              {describeError(mutation.error)}. Tokens are compared in constant time and failed
              attempts are rate limited.
            </p>
          )}
        </form>
      </div>
    </main>
  );
}
