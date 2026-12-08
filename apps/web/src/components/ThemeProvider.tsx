"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import {
  DARK_MEDIA_QUERY,
  THEME_STORAGE_KEY,
  applyThemeToDocument,
  getSystemTheme,
  isThemePreference,
  readStoredTheme,
  resolveTheme,
  writeStoredTheme,
  type ResolvedTheme,
  type ThemePreference,
} from "@/lib/theme";

export interface ThemeContextValue {
  theme: ThemePreference;
  resolvedTheme: ResolvedTheme;
  systemTheme: ResolvedTheme;
  mounted: boolean;
  setTheme: (nextTheme: ThemePreference) => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<ThemePreference>("system");
  const [systemTheme, setSystemTheme] = useState<ResolvedTheme>("light");
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    const stored = readStoredTheme();
    const detectedSystem = getSystemTheme();
    const initialResolved = resolveTheme(stored, detectedSystem);

    setThemeState(stored);
    setSystemTheme(detectedSystem);
    applyThemeToDocument(initialResolved);
    setMounted(true);

    if (typeof window === "undefined") {
      return;
    }

    const mediaQuery =
      typeof window.matchMedia === "function" ? window.matchMedia(DARK_MEDIA_QUERY) : null;

    const handleMediaChange = (event: MediaQueryListEvent) => {
      setSystemTheme(event.matches ? "dark" : "light");
    };

    if (mediaQuery) {
      if (typeof mediaQuery.addEventListener === "function") {
        mediaQuery.addEventListener("change", handleMediaChange);
      } else if (typeof mediaQuery.addListener === "function") {
        mediaQuery.addListener(handleMediaChange);
      }
    }

    const handleStorageChange = (event: StorageEvent) => {
      if (event.key !== THEME_STORAGE_KEY) {
        return;
      }
      const nextTheme = isThemePreference(event.newValue) ? event.newValue : "system";
      setThemeState(nextTheme);
    };

    window.addEventListener("storage", handleStorageChange);

    return () => {
      window.removeEventListener("storage", handleStorageChange);
      if (mediaQuery) {
        if (typeof mediaQuery.removeEventListener === "function") {
          mediaQuery.removeEventListener("change", handleMediaChange);
        } else if (typeof mediaQuery.removeListener === "function") {
          mediaQuery.removeListener(handleMediaChange);
        }
      }
    };
  }, []);

  const resolvedTheme = useMemo(
    () => resolveTheme(theme, systemTheme),
    [theme, systemTheme],
  );

  useEffect(() => {
    if (!mounted) {
      return;
    }
    applyThemeToDocument(resolvedTheme);
  }, [mounted, resolvedTheme]);

  const setTheme = useCallback(
    (nextTheme: ThemePreference) => {
      setThemeState(nextTheme);
      writeStoredTheme(nextTheme);
      const nextSystem = getSystemTheme();
      setSystemTheme(nextSystem);
      applyThemeToDocument(resolveTheme(nextTheme, nextSystem));
    },
    [],
  );

  const value = useMemo<ThemeContextValue>(
    () => ({
      theme,
      resolvedTheme,
      systemTheme,
      mounted,
      setTheme,
    }),
    [theme, resolvedTheme, systemTheme, mounted, setTheme],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const context = useContext(ThemeContext);
  if (context) {
    return context;
  }

  const domIsDark =
    typeof document !== "undefined" && document.documentElement.classList.contains("dark");
  const fallbackResolved: ResolvedTheme = domIsDark ? "dark" : "light";

  return {
    theme: "system",
    resolvedTheme: fallbackResolved,
    systemTheme: fallbackResolved,
    mounted: true,
    setTheme: () => {},
  };
}

export { ThemeContext };
