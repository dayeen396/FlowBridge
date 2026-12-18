import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { THEME_COLORS, THEME_STORAGE_KEY, ThemeProvider, useTheme } from "../theme/ThemeProvider";

function createMatchMediaMock(initialLight = false) {
  let matches = initialLight;
  const listeners = new Set();
  const mql = {
    get matches() {
      return matches;
    },
    media: "(prefers-color-scheme: light)",
    addEventListener: vi.fn((event, listener) => {
      if (event === "change") listeners.add(listener);
    }),
    removeEventListener: vi.fn((event, listener) => {
      if (event === "change") listeners.delete(listener);
    }),
    dispatchChange(nextLight) {
      matches = nextLight;
      for (const listener of listeners) {
        listener({ matches: nextLight, media: mql.media });
      }
    },
  };
  return mql;
}

function ThemeConsumer() {
  const { mode, resolvedTheme, setMode, toggleTheme } = useTheme();
  return (
    <div>
      <span data-testid="mode">{mode}</span>
      <span data-testid="resolved">{resolvedTheme}</span>
      <button onClick={() => setMode("light")}>Light</button>
      <button onClick={() => setMode("dark")}>Dark</button>
      <button onClick={() => setMode("system")}>System</button>
      <button onClick={toggleTheme}>Toggle</button>
    </div>
  );
}

describe("ThemeProvider", () => {
  let metaTag;

  beforeEach(() => {
    window.localStorage.clear();
    delete document.documentElement.dataset.theme;
    metaTag = document.createElement("meta");
    metaTag.setAttribute("name", "theme-color");
    metaTag.setAttribute("content", "#000000");
    document.head.appendChild(metaTag);
  });

  afterEach(() => {
    metaTag?.remove();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("defaults to system mode and follows OS color scheme", () => {
    const mql = createMatchMediaMock(true);
    vi.stubGlobal("matchMedia", vi.fn(() => mql));

    render(
      <ThemeProvider>
        <ThemeConsumer />
      </ThemeProvider>,
    );

    expect(screen.getByTestId("mode")).toHaveTextContent("system");
    expect(screen.getByTestId("resolved")).toHaveTextContent("light");
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(metaTag.getAttribute("content")).toBe(THEME_COLORS.light);

    act(() => {
      mql.dispatchChange(false);
    });

    expect(screen.getByTestId("resolved")).toHaveTextContent("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(metaTag.getAttribute("content")).toBe(THEME_COLORS.dark);
  });

  it("persists explicit theme selection in localStorage and restores on remount", async () => {
    const mql = createMatchMediaMock(false);
    vi.stubGlobal("matchMedia", vi.fn(() => mql));
    const user = userEvent.setup();

    const { unmount } = render(
      <ThemeProvider>
        <ThemeConsumer />
      </ThemeProvider>,
    );

    expect(screen.getByTestId("resolved")).toHaveTextContent("dark");

    await user.click(screen.getByRole("button", { name: "Light" }));
    expect(screen.getByTestId("mode")).toHaveTextContent("light");
    expect(screen.getByTestId("resolved")).toHaveTextContent("light");
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(metaTag.getAttribute("content")).toBe(THEME_COLORS.light);

    unmount();

    render(
      <ThemeProvider>
        <ThemeConsumer />
      </ThemeProvider>,
    );

    expect(screen.getByTestId("mode")).toHaveTextContent("light");
    expect(screen.getByTestId("resolved")).toHaveTextContent("light");
  });

  it("toggles between light and dark and ignores OS changes when explicit", async () => {
    const mql = createMatchMediaMock(false);
    vi.stubGlobal("matchMedia", vi.fn(() => mql));
    const user = userEvent.setup();

    render(
      <ThemeProvider>
        <ThemeConsumer />
      </ThemeProvider>,
    );

    await user.click(screen.getByRole("button", { name: "Toggle" }));
    expect(screen.getByTestId("mode")).toHaveTextContent("light");
    expect(screen.getByTestId("resolved")).toHaveTextContent("light");

    act(() => {
      mql.dispatchChange(false);
    });

    expect(screen.getByTestId("resolved")).toHaveTextContent("light");
  });
});
