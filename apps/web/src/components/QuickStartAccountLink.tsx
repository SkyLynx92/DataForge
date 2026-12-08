"use client";

import Link from "next/link";

import { useAuth } from "@/components/AuthProvider";

export function QuickStartAccountLink() {
  const { user } = useAuth();

  return (
    <Link
      href="/auth"
      className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
    >
      {user ? "Account" : "Sign in / Account"}
    </Link>
  );
}
