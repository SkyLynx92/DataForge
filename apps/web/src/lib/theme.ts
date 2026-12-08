export type ThemePreference = "light" | "dark" | "system";
export type ResolvedTheme = "light" | "dark";

export const THEME_STORAGE_KEY = "zelphi-theme";
export const LEGACY_THEME_STORAGE_KEY = "dataforge-theme";
export const DARK_MEDIA_QUERY = "(prefers-color-scheme: dark)";

export interface ThemeOption {
  value: ThemePreference;
  label: string;
  description: string;
}

export const THEME_OPTIONS: readonly ThemeOption[] = [
  {
    value: "light",
    label: "Light",
    description: "Always use the light workspace palette.",
  },
  {
    value: "dark",
    label: "Dark",
    description: "Always use the dark workspace palette.",
  },
  {
    value: "system",
    label: "System",
    description: "Match your operating system appearance automatically.",
  },
] as const;

export function isThemePreference(value: unknown): value is ThemePreference {
  return value === "light" || value === "dark" || value === "system";
}

export function readStoredTheme(): ThemePreference {
  if (typeof window === "undefined") {
    return "system";
  }
  try {
    const raw = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (isThemePreference(raw)) {
      return raw;
    }
    const legacy = window.localStorage.getItem(LEGACY_THEME_STORAGE_KEY);
    if (isThemePreference(legacy)) {
      try {
        window.localStorage.setItem(THEME_STORAGE_KEY, legacy);
        if (typeof window.localStorage.removeItem === "function") {
          window.localStorage.removeItem(LEGACY_THEME_STORAGE_KEY);
        }
      } catch {
        // Ignore storage write/delete errors while still applying legacy preference.
      }
      return legacy;
    }
    return "system";
  } catch {
    return "system";
  }
}

export function writeStoredTheme(theme: ThemePreference): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, theme);
  } catch {
    // Ignore storage quota or restricted-context errors cleanly.
  }
}

export function getSystemTheme(): ResolvedTheme {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return "light";
  }
  return window.matchMedia(DARK_MEDIA_QUERY).matches ? "dark" : "light";
}

export function resolveTheme(
  preference: ThemePreference,
  systemTheme: ResolvedTheme,
): ResolvedTheme {
  return preference === "system" ? systemTheme : preference;
}

export function applyThemeToDocument(resolvedTheme: ResolvedTheme): void {
  if (typeof document === "undefined") {
    return;
  }
  const root = document.documentElement;
  if (resolvedTheme === "dark") {
    root.classList.add("dark");
    root.style.colorScheme = "dark";
  } else {
    root.classList.remove("dark");
    root.style.colorScheme = "light";
  }
  root.dataset.theme = resolvedTheme;
}

/**
 * Blocking inline script injected into <head> so the resolved theme class and
 * color-scheme are applied synchronously before first paint (preventing FOUC).
 */
export const THEME_INIT_SCRIPT = `(function(){try{var k=${JSON.stringify(
  THEME_STORAGE_KEY,
)};var lk=${JSON.stringify(
  LEGACY_THEME_STORAGE_KEY,
)};var s=window.localStorage.getItem(k);if(s!=="light"&&s!=="dark"&&s!=="system"){var ls=window.localStorage.getItem(lk);if(ls==="light"||ls==="dark"||ls==="system"){s=ls;try{window.localStorage.setItem(k,ls);if(typeof window.localStorage.removeItem==="function"){window.localStorage.removeItem(lk);}}catch(e){}}}var t=(s==="light"||s==="dark"||s==="system")?s:"system";var isDark=t==="dark"||(t==="system"&&typeof window.matchMedia==="function"&&window.matchMedia(${JSON.stringify(
  DARK_MEDIA_QUERY,
)}).matches);var r=document.documentElement;if(isDark){r.classList.add("dark");r.style.colorScheme="dark";r.dataset.theme="dark";}else{r.classList.remove("dark");r.style.colorScheme="light";r.dataset.theme="light";}}catch(e){}})();`;

export interface ChartThemePalette {
  grid: string;
  axis: string;
  tick: string;
  primarySeries: string;
  secondarySeries: string;
  tooltipBackground: string;
  tooltipBorder: string;
  tooltipText: string;
  tooltipLabel: string;
  cursorFill: string;
  cursorStroke: string;
}

const LIGHT_CHART_THEME: ChartThemePalette = {
  grid: "#e2e8f0",
  axis: "#cbd5e1",
  tick: "#475569",
  primarySeries: "#4f46e5",
  secondarySeries: "#0f172a",
  tooltipBackground: "#ffffff",
  tooltipBorder: "#cbd5e1",
  tooltipText: "#0f172a",
  tooltipLabel: "#334155",
  cursorFill: "rgba(148, 163, 184, 0.14)",
  cursorStroke: "#94a3b8",
};

const DARK_CHART_THEME: ChartThemePalette = {
  grid: "#334155",
  axis: "#475569",
  tick: "#cbd5e1",
  primarySeries: "#818cf8",
  secondarySeries: "#cbd5e1",
  tooltipBackground: "#0f172a",
  tooltipBorder: "#334155",
  tooltipText: "#f8fafc",
  tooltipLabel: "#cbd5e1",
  cursorFill: "rgba(148, 163, 184, 0.12)",
  cursorStroke: "#64748b",
};

export function getChartTheme(resolvedTheme: ResolvedTheme): ChartThemePalette {
  return resolvedTheme === "dark" ? DARK_CHART_THEME : LIGHT_CHART_THEME;
}
