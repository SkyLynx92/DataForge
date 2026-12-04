import type { ReactNode } from "react";

interface NavItem {
  label: string;
  href: string;
  active: boolean;
  milestone?: string;
}

const NAV_ITEMS: NavItem[] = [
  { label: "Overview", href: "/", active: true },
  { label: "Projects", href: "#projects", active: false, milestone: "M1" },
  { label: "Datasets", href: "#datasets", active: false, milestone: "M2" },
  { label: "Experiments", href: "#experiments", active: false, milestone: "M5" },
  { label: "Reports", href: "#reports", active: false, milestone: "M6" },
  { label: "Settings", href: "#settings", active: false, milestone: "M1" },
];

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <div className="mx-auto flex min-h-screen max-w-7xl flex-col lg:flex-row">
        <aside className="border-b border-slate-200 bg-white lg:w-64 lg:shrink-0 lg:border-b-0 lg:border-r">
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
              {NAV_ITEMS.map((item) => (
                <li key={item.label}>
                  {item.active ? (
                    <a
                      href={item.href}
                      aria-current="page"
                      className="flex items-center justify-between rounded-lg bg-slate-900 px-3 py-2 text-sm font-medium text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600"
                    >
                      <span>{item.label}</span>
                    </a>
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
              ))}
            </ul>
          </nav>
        </aside>

        <main className="flex-1 px-6 py-8 lg:px-10">{children}</main>
      </div>
    </div>
  );
}
