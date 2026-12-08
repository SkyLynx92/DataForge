"use client";

import Link from "next/link";

import { useAuth } from "@/components/AuthProvider";
import { useTheme } from "@/components/ThemeProvider";
import { ThemeSegmentedControl } from "@/components/ThemeSegmentedControl";
import { getApiBaseUrl } from "@/lib/api";

export function SettingsWorkspace() {
  const { user, loading, configured, signOut } = useAuth();
  const { theme, resolvedTheme } = useTheme();
  const apiBaseUrl = getApiBaseUrl();

  return (
    <div className="space-y-6">
      <header className="border-b border-slate-200 pb-5 dark:border-slate-800">
        <p className="text-xs font-semibold uppercase tracking-wider text-indigo-700 dark:text-indigo-400">
          Workspace Preferences
        </p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">
          Settings
        </h1>
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
          Customize display appearance and inspect your active DataForge session configuration.
        </p>
      </header>

      <section
        aria-labelledby="appearance-heading"
        className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900"
      >
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-4 dark:border-slate-800">
          <div>
            <h2
              id="appearance-heading"
              className="text-base font-semibold text-slate-900 dark:text-slate-50"
            >
              Appearance
            </h2>
            <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
              Choose Light, Dark, or System to follow your device theme across all workspaces,
              charts, tables, and authentication pages.
            </p>
          </div>
          <span className="rounded-full bg-indigo-50 px-3 py-1 text-xs font-medium text-indigo-800 dark:bg-indigo-950/70 dark:text-indigo-200">
            {theme === "system"
              ? `System (${resolvedTheme === "dark" ? "Dark" : "Light"})`
              : resolvedTheme === "dark"
                ? "Dark mode"
                : "Light mode"}
          </span>
        </div>

        <div className="mt-5 space-y-2">
          <p
            id="theme-selector-label"
            className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400"
          >
            Theme
          </p>
          <ThemeSegmentedControl labelledBy="theme-selector-label" />
        </div>
      </section>

      <section
        aria-labelledby="account-settings-heading"
        className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900"
      >
        <h2
          id="account-settings-heading"
          className="text-base font-semibold text-slate-900 dark:text-slate-50"
        >
          Account &amp; Connection
        </h2>

        <dl className="mt-4 grid gap-4 sm:grid-cols-2">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 dark:border-slate-800 dark:bg-slate-800/60">
            <dt className="text-xs font-medium text-slate-500 dark:text-slate-400">
              Authentication
            </dt>
            <dd className="mt-1 text-sm font-medium text-slate-900 dark:text-slate-100">
              {loading
                ? "Checking session…"
                : user
                  ? (user.email ?? user.id)
                  : configured
                    ? "Not signed in"
                    : "Supabase not configured"}
            </dd>
            <div className="mt-3">
              {user ? (
                <button
                  type="button"
                  onClick={() => void signOut()}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700 dark:focus-visible:outline-indigo-400"
                >
                  Sign out
                </button>
              ) : (
                <Link
                  href="/auth"
                  className="inline-block rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600 dark:bg-indigo-500 dark:hover:bg-indigo-400 dark:focus-visible:outline-indigo-400"
                >
                  Sign in / Sign up
                </Link>
              )}
            </div>
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 dark:border-slate-800 dark:bg-slate-800/60">
            <dt className="text-xs font-medium text-slate-500 dark:text-slate-400">
              Configured API Base URL
            </dt>
            <dd className="mt-1 break-all font-mono text-xs text-slate-800 dark:text-slate-200">
              {apiBaseUrl}
            </dd>
            <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
              Theme preference is saved locally in your browser and persists across sessions.
            </p>
          </div>
        </dl>
      </section>
    </div>
  );
}
