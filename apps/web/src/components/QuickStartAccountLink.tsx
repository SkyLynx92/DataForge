"use client";

import Link from "next/link";

import { useAuth } from "@/components/AuthProvider";

export function QuickStartAccountLink() {
  const { user } = useAuth();

  return (
    <Link
      href="/auth"
      className="rounded-lg border border-[#3ECF8E]/40 bg-[#006239] px-4 py-2 text-xs font-medium text-white hover:bg-[#004F2E] dark:border-[#3ECF8E]/40 dark:bg-[#006239] dark:text-white dark:hover:bg-[#007746]"
    >
      {user ? "Account" : "Sign in / Account"}
    </Link>
  );
}
