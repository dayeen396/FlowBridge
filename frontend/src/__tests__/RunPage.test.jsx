import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import RunPage from "../RunPage";

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("RunPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("displays execution status, top-level error, node statuses, outputs, and node errors", async () => {
    const execution = {
      id: "exec-123",
      workflow_id: "wf-99",
      status: "failed",
      trigger_type: "manual",
      queued_at: "2026-12-10T10:00:00Z",
      started_at: "2026-12-10T10:00:01Z",
      finished_at: "2026-12-10T10:00:03Z",
      error: {
        code: "MCP_ERROR",
        message: "MCP tool 'triage_order' returned an error: inventory service down",
      },
      node_runs: [
        {
          id: "nr-1",
          node_id: "start",
          node_type: "manual_trigger",
          node_name: "Start",
          attempt: 1,
          status: "success",
          output: { main: { items: [{ data: { order_id: "ORD-1" } }] } },
          error: null,
          duration_ms: 12,
        },
        {
          id: "nr-2",
          node_id: "mcp",
          node_type: "mcp_tool",
          node_name: "Triage MCP",
          attempt: 1,
          status: "failed",
          output: null,
          error: {
            code: "MCP_ERROR",
            message: "MCP tool 'triage_order' returned an error: inventory service down",
          },
          duration_ms: 140,
        },
        {
          id: "nr-3",
          node_id: "notify",
          node_type: "send_email",
          node_name: "Notify Team",
          attempt: 1,
          status: "skipped",
          output: null,
          error: null,
          duration_ms: null,
        },
      ],
    };

    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(jsonResponse(execution))));
    const user = userEvent.setup();

    render(<RunPage executionId="exec-123" onBack={vi.fn()} onOpenWorkflow={vi.fn()} />);

    expect(await screen.findByText("3 nodes")).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /start/i })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /triage mcp/i })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /notify team/i })).toBeInTheDocument();

    // Failed node is selected by default so both top-level and node error are visible
    expect(screen.getAllByText("MCP_ERROR").length).toBe(2);
    expect(
      screen.getAllByText("MCP tool 'triage_order' returned an error: inventory service down").length,
    ).toBe(2);

    // Click Start node in timeline to inspect its JSON output
    await user.click(screen.getByRole("option", { name: /start/i }));
    expect(screen.getByText(/ORD-1/)).toBeInTheDocument();

    // Click Notify Team node in timeline to inspect its skipped message
    await user.click(screen.getByRole("option", { name: /notify team/i }));
    expect(screen.getByText("No active input reached this node.")).toBeInTheDocument();
  });

  it("shows a page alert when fetching the execution fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(jsonResponse({ error: { message: "execution not found" } }, 404))),
    );

    render(<RunPage executionId="exec-missing" onBack={vi.fn()} onOpenWorkflow={vi.fn()} />);

    expect(await screen.findByText("execution not found")).toBeInTheDocument();
  });

  it("shows Cancel run for running executions and transitions to cancelled on click", async () => {
    const runningExec = {
      id: "exec-live",
      workflow_id: "wf-1",
      status: "running",
      trigger_type: "manual",
      queued_at: "2026-12-10T10:00:00Z",
      started_at: "2026-12-10T10:00:01Z",
      finished_at: null,
      error: null,
      node_runs: [],
    };
    const fetchMock = vi.fn((url, init) => {
      if (url === "/api/executions/exec-live") {
        return Promise.resolve(jsonResponse(runningExec));
      }
      if (url === "/api/executions/exec-live/cancel" && init?.method === "POST") {
        return Promise.resolve(
          jsonResponse({ ...runningExec, status: "cancelled", finished_at: "2026-12-10T10:00:05Z" }),
        );
      }
      return Promise.reject(new Error(`Unexpected request: ${url}`));
    });

    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    render(<RunPage executionId="exec-live" onBack={vi.fn()} onOpenWorkflow={vi.fn()} />);

    const cancelButton = await screen.findByRole("button", { name: /cancel run/i });
    await user.click(cancelButton);

    await waitFor(() => {
      expect(screen.getByText("cancelled")).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /cancel run/i })).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/executions/exec-live/cancel",
      expect.objectContaining({ method: "POST", credentials: "same-origin" }),
    );
  });
});
