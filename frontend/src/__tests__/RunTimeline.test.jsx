import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ErrorPanel, JsonViewer } from "../components/JsonViewer";
import { NodeTimeline } from "../components/NodeTimeline";

describe("NodeTimeline and JsonViewer", () => {
  it("renders vertical timeline items with retry badges, scaled duration bars, and selection", async () => {
    const onSelect = vi.fn();
    const user = userEvent.setup();

    const groupedRuns = [
      {
        nodeId: "n1",
        run: { node_id: "n1", node_name: "Order Webhook", node_type: "webhook" },
        latest: { status: "success", duration_ms: 20 },
        attempts: [{ id: "a1", attempt: 1, status: "success", duration_ms: 20 }],
        totalDurationMs: 20,
      },
      {
        nodeId: "n2",
        run: { node_id: "n2", node_name: "Risk Score MCP", node_type: "mcp_tool" },
        latest: { status: "failed", duration_ms: 400 },
        attempts: [
          { id: "a2", attempt: 1, status: "failed", duration_ms: 200 },
          { id: "a3", attempt: 2, status: "failed", duration_ms: 200 },
        ],
        totalDurationMs: 400,
      },
      {
        nodeId: "n3",
        run: { node_id: "n3", node_name: "Live Worker Step", node_type: "http_request" },
        latest: { status: "running", duration_ms: null },
        attempts: [{ id: "a4", attempt: 1, status: "running", duration_ms: null }],
        totalDurationMs: null,
      },
    ];

    render(
      <NodeTimeline groupedRuns={groupedRuns} selectedNodeId="n1" onSelect={onSelect} />,
    );

    expect(screen.getByRole("option", { name: /order webhook/i })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("1 retry")).toBeInTheDocument();
    expect(screen.getByText("400 ms")).toBeInTheDocument();

    await user.click(screen.getByRole("option", { name: /risk score mcp/i }));
    expect(onSelect).toHaveBeenCalledWith("n2");
  });

  it("renders syntax-colored JSON with collapse/expand, truncation notice, and structured error panel", async () => {
    const user = userEvent.setup();

    render(
      <div>
        <JsonViewer
          title="OUTPUT"
          subtitle="main"
          data={{ _truncated: true, main: { items: [{ data: { order_id: "ORD-99", amount: 500 } }] } }}
        />
        <ErrorPanel
          error={{
            code: "HTTP_ERROR",
            message: "Upstream gateway timed out",
            retryable: true,
          }}
        />
      </div>,
    );

    expect(screen.getByText("Truncated")).toBeInTheDocument();
    expect(screen.getByText(/ORD-99/)).toBeInTheDocument();
    expect(screen.getByText("HTTP_ERROR")).toBeInTheDocument();
    expect(screen.getByText("Retryable")).toBeInTheDocument();

    // Collapse OUTPUT section
    await user.click(screen.getByRole("button", { name: /^output/i }));
    expect(screen.queryByText(/ORD-99/)).not.toBeInTheDocument();
  });
});
