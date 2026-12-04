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
  { label: "Datasets", href: "#datasets", enabled: false, milestone: "M2" },
  { label: "Experiments", href: "#experiments", enabled: false, milestone: "M5" },
  { label: "Reports", href: "#reports", enabled: false, milestone: "M6" },
  { label: "Settings", href: "#settings", enabled: false, milestone: "M2+" },
];

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { user, loading, signOut } = useAuth();

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <div className="mx-auto flex min-h-screen max-w-7xl flex-col lg:flex-row">
        <aside className="flex flex-col justify-between border-b border-slate-200 bg-white lg:w-64 lg:shrink-0 lg:border-b-0 lg:border-r">
          <div>
            <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
              <div>
                <span className="text-lg font-semibold tracking-tight text-slate-900">
                  DataForge
                </span>
                <p className="text-xs text-slate-500">Data Analysis &amp; AutoML</p>
              </div>
              <span className="rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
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
                          className={`flex items-center justify-between rounded-lg px-3 py-2 text-sm font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600 ${
                            isActive
                              ? "bg-slate-900 text-white"
                              : "text-slate-700 hover:bg-slate-100"
                          }`}
                        >
                          <span>{item.label}</span>
                        </Link>
                      ) : (
                        <span
                          aria-disabled="true"
                          className="flex cursor-not-allowed items-center justify-between rounded-lg px-3 py-2 text-sm font-medium text-slate-500"
                        >
                          <span>{item.label}</span>
                          {item.milestone ? (
                            <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-medium text-slate-600">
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

          <div className="border-t border-slate-200 px-4 py-3 text-sm">
            {loading ? (
              <p className="text-xs text-slate-500">Checking session…</p>
            ) : user ? (
              <div className="space-y-2">
                <div>
                  <p className="text-xs text-slate-500">Signed in as</p>
                  <p className="truncate font-medium text-slate-800">{user.email ?? user.id}</p>
                </div>
                <button
                  type="button"
                  onClick={() => void signOut()}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600"
                >
                  Sign out
                </button>
              </div>
            ) : (
              <Link
                href="/auth"
                className="block rounded-lg bg-indigo-600 px-3 py-2 text-center text-xs font-medium text-white hover:bg-indigo-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600"
              >
                Sign in / Sign up
              </Link>
            )}
          </div>
        </aside>

        <main className="flex-1 px-6 py-8 lg:px-10">{children}</main>
      </div>
    </div>
  );
}
