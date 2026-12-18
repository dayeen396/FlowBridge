import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CommandPalette } from "../editor/CommandPalette";
import { ThemeProvider } from "../theme/ThemeProvider";

const GROUPS = [
  {
    category: "trigger",
    entries: [{ type: "webhook", label: "Webhook", description: "Receive HTTP webhook", category: "trigger" }],
  },
  {
    category: "action",
    entries: [{ type: "http_request", label: "HTTP Request", description: "Call any API", category: "action" }],
  },
];

describe("CommandPalette", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("filters actions and nodes, navigates with arrows, executes on Enter, and tracks recent", async () => {
    const onSave = vi.fn();
    const onAddNode = vi.fn();
    const onClose = vi.fn();
    const user = userEvent.setup();

    const { rerender } = render(
      <ThemeProvider>
        <CommandPalette
          open
          onClose={onClose}
          groups={GROUPS}
          canExport
          onSave={onSave}
          onAddNode={onAddNode}
        />
      </ThemeProvider>,
    );

    const input = screen.getByRole("combobox", { name: /search commands/i });
    await user.type(input, "webhook");

    expect(screen.getByRole("option", { name: /add webhook/i })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /save workflow/i })).not.toBeInTheDocument();

    await user.keyboard("{Enter}");
    expect(onAddNode).toHaveBeenCalledWith(expect.objectContaining({ type: "webhook" }));
    expect(onClose).toHaveBeenCalledTimes(1);

    // Re-open palette: "Add Webhook" should appear under Recent
    rerender(
      <ThemeProvider>
        <CommandPalette
          open
          onClose={onClose}
          groups={GROUPS}
          canExport
          onSave={onSave}
          onAddNode={onAddNode}
        />
      </ThemeProvider>,
    );

    expect(screen.getByText("Recent")).toBeInTheDocument();

    await user.keyboard("{ArrowDown}{Enter}");
    expect(onSave).toHaveBeenCalledTimes(1);
  });

  it("closes on Escape", async () => {
    const onClose = vi.fn();
    const user = userEvent.setup();

    render(
      <ThemeProvider>
        <CommandPalette open onClose={onClose} groups={GROUPS} />
      </ThemeProvider>,
    );

    const input = screen.getByRole("combobox", { name: /search commands/i });
    input.focus();
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
