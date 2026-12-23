import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import Login from "../app/Login";

function renderLogin() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <Login />
    </QueryClientProvider>,
  );
}

describe("Login", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    sessionStorage.clear();
  });

  it("disables submit until the token is long enough", async () => {
    renderLogin();
    const button = screen.getByRole("button", { name: /sign in/i });
    expect(button).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/bootstrap token/i), "short");
    expect(button).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/bootstrap token/i), "-long-enough-token");
    expect(button).toBeEnabled();
  });

  it("stores the CSRF token after a successful session", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ authenticated: true, csrf_token: "csrf-value", expires_at: 1 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    renderLogin();
    await userEvent.type(screen.getByLabelText(/bootstrap token/i), "0123456789abcdef");
    await userEvent.click(screen.getByRole("button", { name: /sign in/i }));
    await waitFor(() => expect(sessionStorage.getItem("ironclad.csrf")).toBe("csrf-value"));
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/auth/session",
      expect.objectContaining({ method: "POST", credentials: "same-origin" }),
    );
  });

  it("shows the API error message on failure", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({ error: { code: "UNAUTHORIZED", message: "Invalid bootstrap token", hint: "" } }),
        { status: 401, headers: { "Content-Type": "application/json" } },
      ),
    );
    renderLogin();
    await userEvent.type(screen.getByLabelText(/bootstrap token/i), "wrong-token-value");
    await userEvent.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid bootstrap token");
  });
});
