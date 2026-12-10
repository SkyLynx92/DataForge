"use client";

import Link from "next/link";

import { useAuth } from "@/components/AuthProvider";
import { useTheme } from "@/components/ThemeProvider";
import { ThemeSegmentedControl } from "@/components/ThemeSegmentedControl";

export function SettingsWorkspace() {
  const { user, loading, configured, signOut } = useAuth();
  const { theme, resolvedTheme } = useTheme();

  return (
    <div className="space-y-6">
      <header className="border-b border-slate-200 pb-5 dark:border-[#2A2A2A]">
        <p className="text-xs font-semibold uppercase tracking-wider text-[#006239] dark:text-[#3ECF8E]">
          Workspace Preferences
        </p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900 dark:text-[#EDEDED]">
          Settings
        </h1>
        <p className="mt-1 text-sm text-slate-600 dark:text-[#898989]">
          Customize display appearance and inspect your active Zelphi session configuration.
        </p>
      </header>

      <section
        aria-labelledby="appearance-heading"
        className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]"
      >
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-4 dark:border-[#2A2A2A]">
          <div>
            <h2
              id="appearance-heading"
              className="text-base font-semibold text-slate-900 dark:text-[#EDEDED]"
            >
              Appearance
            </h2>
            <p className="mt-1 text-sm text-slate-600 dark:text-[#898989]">
              Choose Light, Dark, or System to follow your device theme across all workspaces,
              charts, tables, and authentication pages.
            </p>
          </div>
          <span className="rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-800 dark:bg-[#006239]/15 dark:text-[#3ECF8E]">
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
            className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-[#898989]"
          >
            Theme
          </p>
          <ThemeSegmentedControl labelledBy="theme-selector-label" />
        </div>
      </section>

      <section
        aria-labelledby="account-settings-heading"
        className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]"
      >
        <h2
          id="account-settings-heading"
          className="text-base font-semibold text-slate-900 dark:text-[#EDEDED]"
        >
          Account &amp; Connection
        </h2>

        <dl className="mt-4">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 dark:border-[#2A2A2A] dark:bg-[#1F1F1F]">
            <dt className="text-xs font-medium text-slate-500 dark:text-[#898989]">
              Authentication
            </dt>
            <dd className="mt-1 text-sm font-medium text-slate-900 dark:text-[#EDEDED]">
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
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#006239] dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED] dark:hover:bg-[#2C2C2C] dark:focus-visible:outline-[#3ECF8E]"
                >
                  Sign out
                </button>
              ) : (
                <Link
                  href="/auth"
                  className="inline-block rounded-lg border border-[#3ECF8E]/40 bg-[#006239] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#007746] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#006239] dark:border-[#3ECF8E]/40 dark:bg-[#006239] dark:text-white dark:hover:bg-[#007746] dark:focus-visible:outline-[#3ECF8E]"
                >
                  Sign in / Sign up
                </Link>
              )}
            </div>
          </div>
        </dl>
      </section>
    </div>
  );
}
