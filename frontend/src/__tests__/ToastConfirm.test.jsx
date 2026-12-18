import { useState } from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ConfirmDialog, ToastProvider, useToast } from "../ui";

function ToastDemo() {
  const toast = useToast();
  return (
    <div>
      <button onClick={() => toast.success("Saved successfully")}>Trigger Success</button>
      <button onClick={() => toast.error("Network error")}>Trigger Error</button>
      <button onClick={() => toast.info("Syncing", { duration: 120 })}>Trigger Fast Info</button>
    </div>
  );
}

function ConfirmDemo({ onConfirm }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <button onClick={() => setOpen(true)}>Open Confirm</button>
      <ConfirmDialog
        open={open}
        title="Remove item"
        description="This action cannot be undone."
        confirmLabel="Remove"
        onConfirm={() => {
          onConfirm();
          setOpen(false);
        }}
        onCancel={() => setOpen(false)}
      />
    </div>
  );
}

describe("ToastProvider and ConfirmDialog", () => {
  it("stacks toasts with accessible roles, dismisses manually, and auto-dismisses", async () => {
    const user = userEvent.setup();
    render(
      <ToastProvider>
        <ToastDemo />
      </ToastProvider>,
    );

    await user.click(screen.getByRole("button", { name: "Trigger Success" }));
    await user.click(screen.getByRole("button", { name: "Trigger Error" }));

    expect(screen.getByRole("status")).toHaveTextContent("Saved successfully");
    expect(screen.getByRole("alert")).toHaveTextContent("Network error");

    const dismissButtons = screen.getAllByRole("button", { name: "Dismiss notification" });
    await user.click(dismissButtons[0]);
    expect(screen.queryByText("Saved successfully")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Trigger Fast Info" }));
    expect(screen.getByText("Syncing")).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.queryByText("Syncing")).not.toBeInTheDocument();
    });
  });

  it("opens ConfirmDialog, supports Escape cancel and confirm callback", async () => {
    const onConfirm = vi.fn();
    const user = userEvent.setup();
    render(<ConfirmDemo onConfirm={onConfirm} />);

    await user.click(screen.getByRole("button", { name: "Open Confirm" }));
    expect(screen.getByRole("alertdialog")).toHaveTextContent("This action cannot be undone.");

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(onConfirm).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Open Confirm" }));
    await user.click(screen.getByRole("button", { name: "Remove" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });
});
