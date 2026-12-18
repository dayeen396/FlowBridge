import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

export const THEME_STORAGE_KEY = "flowbridge-theme";
export const VALID_THEMES = ["light", "dark", "system"];
export const THEME_COLORS = {
  dark: "#0B0D12",
  light: "#F5F6FA",
};

function readStoredMode() {
  try {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (VALID_THEMES.includes(stored)) return stored;
  } catch {
    // Ignore storage access errors in restricted environments.
  }
  return "system";
}

function getSystemTheme() {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return "dark";
  }
  return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

export function resolveTheme(mode, systemTheme = getSystemTheme()) {
  if (mode === "light" || mode === "dark") return mode;
  return systemTheme === "light" ? "light" : "dark";
}

function applyThemeToDocument(resolved) {
  if (typeof document === "undefined") return;
  document.documentElement.dataset.theme = resolved;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) {
    meta.setAttribute("content", THEME_COLORS[resolved] ?? THEME_COLORS.dark);
  }
}

const ThemeContext = createContext({
  mode: "system",
  theme: "dark",
  resolvedTheme: "dark",
  setMode: () => {},
  toggleTheme: () => {},
});

export function ThemeProvider({ children, defaultMode }) {
  const [mode, setModeState] = useState(() => {
    if (defaultMode && VALID_THEMES.includes(defaultMode)) return defaultMode;
    return readStoredMode();
  });
  const [systemTheme, setSystemTheme] = useState(() => getSystemTheme());

  const resolvedTheme = resolveTheme(mode, systemTheme);

  useEffect(() => {
    applyThemeToDocument(resolvedTheme);
  }, [resolvedTheme]);

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return undefined;
    }
    const mediaQuery = window.matchMedia("(prefers-color-scheme: light)");
    const handleChange = (event) => {
      setSystemTheme(event.matches ? "light" : "dark");
    };
    if (typeof mediaQuery.addEventListener === "function") {
      mediaQuery.addEventListener("change", handleChange);
      return () => mediaQuery.removeEventListener("change", handleChange);
    }
    if (typeof mediaQuery.addListener === "function") {
      mediaQuery.addListener(handleChange);
      return () => mediaQuery.removeListener(handleChange);
    }
    return undefined;
  }, []);

  const setMode = useCallback((nextMode) => {
    if (!VALID_THEMES.includes(nextMode)) return;
    if (typeof document !== "undefined") {
      document.documentElement.dataset.themeTransition = "true";
      window.setTimeout(() => {
        delete document.documentElement.dataset.themeTransition;
      }, 200);
    }
    setModeState(nextMode);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, nextMode);
    } catch {
      // Ignore storage access errors.
    }
  }, []);

  const toggleTheme = useCallback(() => {
    setMode(resolvedTheme === "dark" ? "light" : "dark");
  }, [resolvedTheme, setMode]);

  const value = useMemo(
    () => ({
      mode,
      theme: resolvedTheme,
      resolvedTheme,
      setMode,
      toggleTheme,
    }),
    [mode, resolvedTheme, setMode, toggleTheme],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  return useContext(ThemeContext);
}
