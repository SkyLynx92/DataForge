"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { useAuth } from "@/components/AuthProvider";

interface NavItem {
  label: string;
  href: string;
  enabled: boolean;
  milestone?: string;
}

const NAV_ITEMS: NavItem[] = [
  { label: "Overview", href: "/", enabled: true },
  { label: "Projects", href: "/projects", enabled: true },
  { label: "Datasets", href: "/datasets", enabled: true },
  { label: "Experiments", href: "#experiments", enabled: false, milestone: "M5" },
  { label: "Reports", href: "/reports", enabled: true },
  { label: "Settings", href: "/settings", enabled: true },
];

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { user, loading, signOut } = useAuth();

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <div className="mx-auto flex min-h-screen max-w-7xl flex-col lg:flex-row">
        <aside className="flex flex-col justify-between border-b border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 lg:w-64 lg:shrink-0 lg:border-b-0 lg:border-r">
          <div>
            <div className="flex items-center justify-between gap-2 border-b border-slate-200 px-4 py-4 dark:border-slate-800">
              <Link
                href="/"
                className="flex min-w-0 items-center gap-3 rounded-lg focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 dark:focus-visible:outline-blue-400"
              >
                <img
                  src="/brand/zelphi-logo.png"
                  alt="Zelphi logo"
                  width={40}
                  height={40}
                  className="h-10 w-10 shrink-0 rounded-lg bg-slate-950 object-contain ring-1 ring-slate-200 dark:ring-blue-500/40"
                />
                <div className="min-w-0">
                  <span className="block truncate text-base font-semibold tracking-tight text-slate-900 dark:text-slate-50">
                    Zelphi
                  </span>
                  <p className="truncate text-[11px] leading-tight text-slate-500 dark:text-slate-400">
                    Beyond Data. Into Intelligence.
                  </p>
                </div>
              </Link>
              <span className="shrink-0 rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                v0.1.0
              </span>
            </div>

            <nav aria-label="Main navigation" className="p-3">
              <ul className="grid grid-cols-2 gap-1 sm:grid-cols-3 lg:grid-cols-1">
                {NAV_ITEMS.map((item) => {
                  const isActive =
                    item.enabled &&
                    (item.href === "/" ? pathname === "/" : pathname?.startsWith(item.href));
                  return (
                    <li key={item.label}>
                      {item.enabled ? (
                        <Link
                          href={item.href}
                          aria-current={isActive ? "page" : undefined}
                          className={`flex items-center justify-between rounded-lg px-3 py-2 text-sm font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 dark:focus-visible:outline-blue-400 ${
                            isActive
                              ? "bg-slate-900 text-white dark:bg-blue-600 dark:text-white"
                              : "text-slate-700 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
                          }`}
                        >
                          <span>{item.label}</span>
                        </Link>
                      ) : (
                        <span
                          aria-disabled="true"
                          className="flex cursor-not-allowed items-center justify-between rounded-lg px-3 py-2 text-sm font-medium text-slate-500 dark:text-slate-500"
                        >
                          <span>{item.label}</span>
                          {item.milestone ? (
                            <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-medium text-slate-600 dark:bg-slate-800 dark:text-slate-400">
                              {item.milestone}
                            </span>
                          ) : null}
                        </span>
                      )}
                    </li>
                  );
                })}
              </ul>
            </nav>
          </div>

          <div className="border-t border-slate-200 px-4 py-3 text-sm dark:border-slate-800">
            {loading ? (
              <p className="text-xs text-slate-500 dark:text-slate-400">Checking session…</p>
            ) : user ? (
              <div className="space-y-2">
                <div>
                  <p className="text-xs text-slate-500 dark:text-slate-400">Signed in as</p>
                  <p className="truncate font-medium text-slate-800 dark:text-slate-200">
                    {user.email ?? user.id}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void signOut()}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700 dark:focus-visible:outline-indigo-400"
                >
                  Sign out
                </button>
              </div>
            ) : (
              <Link
                href="/auth"
                className="block rounded-lg bg-blue-600 px-3 py-2 text-center text-xs font-medium text-white hover:bg-blue-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 dark:bg-blue-600 dark:hover:bg-blue-500 dark:focus-visible:outline-blue-400"
              >
                Sign in / Sign up
              </Link>
            )}
          </div>
        </aside>

        <main className="min-w-0 flex-1 px-6 py-8 lg:px-10">{children}</main>
      </div>
    </div>
  );
}
