import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";

function jsonResponse(body, status = 200) {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("App login and workflow list", () => {
  beforeEach(() => {
    window.location.hash = "";
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders the login screen with GitHub OAuth link when unauthenticated", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(jsonResponse({ error: { code: "UNAUTHORIZED", message: "authentication required" } }, 401))),
    );

    render(<App />);

    const link = await screen.findByRole("link", { name: /continue with github/i });
    expect(link).toHaveAttribute("href", "/api/auth/github/login");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("renders an alert on the login screen when the API is unavailable", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(jsonResponse({ error: { message: "Database unreachable" } }, 503))),
    );

    render(<App />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Database unreachable");
  });

  it("renders the workflow list and deletes a workflow after confirmation", async () => {
    const workflows = [
      {
        id: "wf-0001",
        name: "Order Triage",
        description: "Routes large orders",
        version: 2,
        is_active: true,
        updated_at: "2026-12-01T10:00:00Z",
      },
      {
        id: "wf-0002",
        name: "Daily Digest",
        description: "Sends summary email",
        version: 1,
        is_active: false,
        updated_at: "2026-12-02T10:00:00Z",
      },
    ];

    const fetchMock = vi.fn((url, init) => {
      if (url === "/api/me") {
        return Promise.resolve(jsonResponse({ id: "u-1", login: "alice", name: "Alice" }));
      }
      if (url === "/api/workflows?limit=100") {
        return Promise.resolve(jsonResponse({ items: workflows, next_cursor: null }));
      }
      if (url === "/api/workflows/wf-0001" && init?.method === "DELETE") {
        return Promise.resolve(jsonResponse(null, 204));
      }
      return Promise.reject(new Error(`Unexpected request: ${url}`));
    });

    vi.stubGlobal("fetch", fetchMock);

    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByText("Order Triage")).toBeInTheDocument();
    expect(screen.getByText("Daily Digest")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Delete Order Triage" }));

    expect(await screen.findByText('Delete "Order Triage" and its execution history?')).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Delete workflow" }));

    await waitFor(() => {
      expect(screen.queryByText("Order Triage")).not.toBeInTheDocument();
    });
    expect(screen.getByText("Daily Digest")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/workflows/wf-0001",
      expect.objectContaining({ method: "DELETE", credentials: "same-origin" }),
    );
  });
});
