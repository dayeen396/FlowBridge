import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { NodeLibrary } from "../editor/NodeLibrary";

const GROUPS = [
  {
    category: "trigger",
    entries: [
      { type: "manual_trigger", label: "Manual Trigger", description: "Start manually", category: "trigger" },
      { type: "webhook", label: "Webhook", description: "Receive HTTP webhook", category: "trigger" },
    ],
  },
  {
    category: "action",
    entries: [
      { type: "http_request", label: "HTTP Request", description: "Call any API", category: "action" },
      { type: "send_email", label: "Send Email", description: "Send SMTP mail", category: "action" },
    ],
  },
];

describe("NodeLibrary", () => {
  it("filters nodes live, focuses search on '/' shortcut, and collapses category groups", async () => {
    const onAddNode = vi.fn();
    const user = userEvent.setup();

    render(<NodeLibrary groups={GROUPS} onAddNode={onAddNode} />);

    // Collapse Triggers group
    const triggersToggle = screen.getByRole("button", { name: /^triggers/i });
    await user.click(triggersToggle);
    expect(screen.queryByRole("button", { name: /manual trigger/i })).not.toBeInTheDocument();

    // Press '/' shortcut to focus search
    await user.keyboard("/");
    const searchInput = screen.getByLabelText("Search nodes");
    expect(searchInput).toHaveFocus();

    // Typing search reveals matching nodes across collapsed groups too
    await user.type(searchInput, "webhook");
    const webhookBtn = screen.getByRole("button", { name: /webhook/i });
    expect(webhookBtn).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /send email/i })).not.toBeInTheDocument();

    await user.click(webhookBtn);
    expect(onAddNode).toHaveBeenCalledWith(expect.objectContaining({ type: "webhook" }));
  });
});
