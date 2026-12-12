"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { useAuth } from "@/components/AuthProvider";
import {
  formatAuthConfirmError,
  parseAuthConfirmParams,
  type AuthConfirmParams,
} from "@/lib/authRedirect";

export function AuthCallbackPanel() {
  const router = useRouter();
  const { user, loading: authLoading } = useAuth();
  const [parsedParams, setParsedParams] = useState<AuthConfirmParams | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    setParsedParams(parseAuthConfirmParams(window.location.search, window.location.hash));
  }, []);

  useEffect(() => {
    if (!parsedParams || parsedParams.mode === "error" || authLoading || !user) {
      return;
    }
    if (typeof window !== "undefined") {
      window.history.replaceState({}, "", "/auth/callback");
    }
    router.replace("/projects");
  }, [parsedParams, authLoading, user, router]);

  if (parsedParams?.mode === "error") {
    const errorMessage = formatAuthConfirmError(
      parsedParams.errorCode,
      parsedParams.errorDescription,
    );
    return (
      <section className="mx-auto max-w-md rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] p-6 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]">
        <div className="border-b border-[#E4DFD3] pb-4 dark:border-[#2A2A2A]">
          <h1 className="text-xl font-semibold text-[#1F1E1B] dark:text-[#EDEDED]">
            Sign-in Failed
          </h1>
          <p className="mt-1 text-sm text-[#5E5A50] dark:text-[#898989]">
            We could not complete your social sign-in request.
          </p>
        </div>

        <div
          role="alert"
          className="mt-4 rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900 dark:border-rose-800/80 dark:bg-rose-950/60 dark:text-rose-200"
        >
          {errorMessage}
        </div>

        <div className="mt-5">
          <Link
            href="/auth"
            className="inline-block w-full rounded-lg border border-[#3ECF8E]/40 bg-[#006239] px-4 py-2 text-center text-sm font-medium text-white hover:bg-[#004F2E] dark:border-[#3ECF8E]/40 dark:bg-[#006239] dark:text-white dark:hover:bg-[#007746]"
          >
            Return to Sign in
          </Link>
        </div>
      </section>
    );
  }

  if (parsedParams === null || authLoading || user) {
    return (
      <section className="mx-auto max-w-md rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] p-6 text-sm text-[#5E5A50] shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717] dark:text-[#898989]">
        Signing you in...
      </section>
    );
  }

  return (
    <section className="mx-auto max-w-md rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] p-6 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]">
      <div className="border-b border-[#E4DFD3] pb-4 dark:border-[#2A2A2A]">
        <h1 className="text-xl font-semibold text-[#1F1E1B] dark:text-[#EDEDED]">
          Sign-in Incomplete
        </h1>
        <p className="mt-1 text-sm text-[#5E5A50] dark:text-[#898989]">
          No active session could be established from this callback.
        </p>
      </div>

      <div
        role="alert"
        className="mt-4 rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900 dark:border-rose-800/80 dark:bg-rose-950/60 dark:text-rose-200"
      >
        Your sign-in session could not be completed or has expired. Please try signing in again.
      </div>

      <div className="mt-5">
        <Link
          href="/auth"
          className="inline-block w-full rounded-lg border border-[#3ECF8E]/40 bg-[#006239] px-4 py-2 text-center text-sm font-medium text-white hover:bg-[#004F2E] dark:border-[#3ECF8E]/40 dark:bg-[#006239] dark:text-white dark:hover:bg-[#007746]"
        >
          Return to Sign in
        </Link>
      </div>
    </section>
  );
}
