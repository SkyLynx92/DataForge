"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";

import { useAuth } from "@/components/AuthProvider";
import {
  formatAuthConfirmError,
  parseAuthConfirmParams,
  type AuthConfirmParams,
} from "@/lib/authRedirect";
import { getSupabaseBrowserClient } from "@/lib/supabase";

type ConfirmStatus = "initializing" | "ready" | "verifying" | "confirmed" | "error" | "idle";

export function AuthConfirmPanel() {
  const { user, loading: authLoading, configured, resendConfirmation } = useAuth();

  const [parsedParams, setParsedParams] = useState<AuthConfirmParams | null>(null);
  const [status, setStatus] = useState<ConfirmStatus>("initializing");
  const [hasActiveSession, setHasActiveSession] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [resendEmail, setResendEmail] = useState("");
  const [resending, setResending] = useState(false);
  const [resendMessage, setResendMessage] = useState<string | null>(null);
  const [resendError, setResendError] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    const parsed = parseAuthConfirmParams(window.location.search, window.location.hash);
    setParsedParams(parsed);
    if (parsed.mode === "error") {
      setErrorMessage(parsed.friendlyMessage);
      setStatus("error");
    } else if (parsed.mode === "token_hash" || parsed.mode === "pkce_code") {
      setStatus("ready");
    } else {
      setStatus("idle");
    }
  }, []);

  // If Supabase's browser client already established a session (e.g. via detectSessionInUrl
  // on a PKCE callback), transition cleanly to confirmed without double-exchanging the code.
  useEffect(() => {
    if (
      user &&
      parsedParams?.mode === "pkce_code" &&
      (status === "ready" || status === "initializing")
    ) {
      setHasActiveSession(true);
      setStatus("confirmed");
      if (typeof window !== "undefined") {
        window.history.replaceState({}, "", "/auth/confirm");
      }
    }
  }, [user, parsedParams, status]);

  async function handleConfirmClick() {
    if (!configured || !parsedParams) {
      setErrorMessage("Supabase authentication is not configured.");
      setStatus("error");
      return;
    }

    setErrorMessage(null);
    setStatus("verifying");

    try {
      const client = getSupabaseBrowserClient();

      if (parsedParams.mode === "token_hash") {
        const { data, error } = await client.auth.verifyOtp({
          token_hash: parsedParams.tokenHash,
          type: parsedParams.otpType,
        });
        if (error) {
          setErrorMessage(formatAuthConfirmError(error.code ?? null, error.message));
          setStatus("error");
          return;
        }
        setHasActiveSession(Boolean(data.session ?? user));
        setStatus("confirmed");
        if (typeof window !== "undefined") {
          window.history.replaceState({}, "", "/auth/confirm");
        }
        return;
      }

      if (parsedParams.mode === "pkce_code") {
        const { data, error } = await client.auth.exchangeCodeForSession(parsedParams.code);
        if (error) {
          setErrorMessage(formatAuthConfirmError(error.code ?? null, error.message));
          setStatus("error");
          return;
        }
        setHasActiveSession(Boolean(data.session ?? user));
        setStatus("confirmed");
        if (typeof window !== "undefined") {
          window.history.replaceState({}, "", "/auth/confirm");
        }
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Unable to verify confirmation link.";
      setErrorMessage(formatAuthConfirmError(null, msg));
      setStatus("error");
    }
  }

  async function handleResend(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setResendMessage(null);
    setResendError(null);

    const trimmed = resendEmail.trim();
    if (!trimmed) {
      setResendError("Please enter the email address you used to sign up.");
      return;
    }
    if (!resendConfirmation) {
      setResendError("Confirmation resend is unavailable right now.");
      return;
    }

    setResending(true);
    try {
      const result = await resendConfirmation(trimmed);
      if (result.error) {
        setResendError(result.error);
        return;
      }
      setResendMessage(
        `A new confirmation link has been sent to ${trimmed}. Open the newest email to finish verifying your account.`,
      );
    } finally {
      setResending(false);
    }
  }

  const waitingForPkceAutoExchange =
    authLoading && parsedParams?.mode === "pkce_code" && status === "ready";

  if (status === "initializing" || (authLoading && status === "idle") || waitingForPkceAutoExchange) {
    return (
      <section className="mx-auto max-w-md rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] p-6 text-sm text-[#5E5A50] shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717] dark:text-[#898989]">
        {waitingForPkceAutoExchange ? "Confirming your email…" : "Checking email confirmation link…"}
      </section>
    );
  }

  const sessionReady = hasActiveSession || Boolean(user);

  return (
    <section className="mx-auto max-w-md rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] p-6 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]">
      <div className="border-b border-[#E4DFD3] pb-4 dark:border-[#2A2A2A]">
        <div className="mb-3 flex items-center gap-2.5">
          <img
            src="/brand/zelphi-logo.png"
            alt="Zelphi logo"
            width={36}
            height={36}
            className="h-9 w-9 shrink-0 rounded-lg bg-black object-contain"
          />
          <div>
            <p className="text-sm font-semibold text-[#1F1E1B] dark:text-[#EDEDED]">Zelphi</p>
            <p className="text-xs text-[#5E5A50] dark:text-[#898989]">
              Beyond Data. Into Intelligence.
            </p>
          </div>
        </div>
        <h1 className="text-xl font-semibold text-[#1F1E1B] dark:text-[#EDEDED]">
          Email Confirmation
        </h1>
        <p className="mt-1 text-sm text-[#5E5A50] dark:text-[#898989]">
          Verify your email address to activate your Zelphi account.
        </p>
      </div>

      {!configured ? (
        <div
          role="alert"
          className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950 dark:border-amber-800/80 dark:bg-amber-950/60 dark:text-amber-200"
        >
          Supabase environment variables are not configured.
        </div>
      ) : null}

      {status === "ready" || status === "verifying" ? (
        <div className="mt-5 space-y-4">
          <p className="text-sm text-[#5E5A50] dark:text-[#A1A1A1]">
            Click below to confirm your email address and sign in to Zelphi.
          </p>
          <button
            type="button"
            disabled={status === "verifying" || !configured}
            onClick={() => void handleConfirmClick()}
            className="w-full rounded-lg border border-[#3ECF8E]/40 bg-[#006239] px-4 py-2.5 text-sm font-medium text-white hover:bg-[#004F2E] disabled:cursor-not-allowed disabled:opacity-50 dark:border-[#3ECF8E]/40 dark:bg-[#006239] dark:text-white dark:hover:bg-[#007746]"
          >
            {status === "verifying" ? "Confirming email address…" : "Confirm email address"}
          </button>
        </div>
      ) : null}

      {status === "confirmed" || (status === "idle" && sessionReady) ? (
        <div className="mt-5 space-y-4">
          <div
            role="status"
            className="rounded-lg border border-emerald-200 bg-[#E6F4EC] p-4 text-sm text-emerald-950 dark:border-[#3ECF8E]/30 dark:bg-[#006239]/15 dark:text-[#3ECF8E]"
          >
            <p className="font-medium">Your email address is confirmed.</p>
            <p className="mt-1 text-xs text-emerald-800 dark:text-[#3ECF8E]">
              {sessionReady
                ? "Your Zelphi session is active and ready."
                : "You can now sign in with your email and password."}
            </p>
          </div>
          <div className="flex flex-wrap gap-3">
            <Link
              href={sessionReady ? "/projects" : "/auth"}
              className="flex-1 rounded-lg border border-[#3ECF8E]/40 bg-[#006239] px-4 py-2 text-center text-sm font-medium text-white hover:bg-[#004F2E] dark:border-[#3ECF8E]/40 dark:bg-[#006239] dark:text-white dark:hover:bg-[#007746]"
            >
              {sessionReady ? "Continue to Projects" : "Sign in to Zelphi"}
            </Link>
          </div>
        </div>
      ) : null}

      {status === "error" || (status === "idle" && !sessionReady) ? (
        <div className="mt-5 space-y-4">
          {errorMessage ? (
            <div
              role="alert"
              className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900 dark:border-rose-800/80 dark:bg-rose-950/60 dark:text-rose-200"
            >
              <p className="font-medium">Confirmation link could not be verified</p>
              <p className="mt-1 text-xs">{errorMessage}</p>
            </div>
          ) : (
            <p className="text-sm text-[#5E5A50] dark:text-[#898989]">
              No active confirmation token was found in this URL. If your link expired or was
              already opened, you can request a new confirmation email below.
            </p>
          )}

          <form
            onSubmit={(e) => void handleResend(e)}
            noValidate
            className="space-y-3 rounded-lg border border-[#E4DFD3] bg-[#F0ECE3] p-4 dark:border-[#2A2A2A] dark:bg-[#232323]"
          >
            <label
              htmlFor="confirm-resend-email"
              className="block text-xs font-medium text-[#5E5A50] dark:text-[#A1A1A1]"
            >
              Resend confirmation email
            </label>
            <input
              id="confirm-resend-email"
              name="email"
              type="email"
              autoComplete="email"
              value={resendEmail}
              onChange={(e) => setResendEmail(e.target.value)}
              placeholder="you@example.com"
              className="w-full rounded-lg border border-[#D6D0C2] bg-[#FCFBF8] px-3 py-2 text-sm text-[#1F1E1B] placeholder:text-[#5E5A50]/70 focus:border-[#006239] focus:outline-none focus:ring-1 focus:ring-[#006239] dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED] dark:placeholder:text-[#898989] dark:focus:border-[#3ECF8E] dark:focus:ring-[#3ECF8E]"
            />
            {resendError ? (
              <p role="alert" className="text-xs text-rose-700 dark:text-rose-300">
                {resendError}
              </p>
            ) : null}
            {resendMessage ? (
              <p role="status" className="text-xs text-emerald-800 dark:text-[#3ECF8E]">
                {resendMessage}
              </p>
            ) : null}
            <button
              type="submit"
              disabled={resending || !configured}
              className="w-full rounded-lg border border-[#3ECF8E]/40 bg-[#006239] px-4 py-2 text-sm font-medium text-white hover:bg-[#004F2E] disabled:cursor-not-allowed disabled:opacity-50 dark:border-[#3ECF8E]/40 dark:bg-[#006239] dark:text-white dark:hover:bg-[#007746]"
            >
              {resending ? "Sending confirmation email…" : "Resend confirmation email"}
            </button>
          </form>

          <div className="pt-1 text-center">
            <Link
              href="/auth"
              className="text-xs font-medium text-[#006239] hover:underline dark:text-[#3ECF8E]"
            >
              Return to Sign in
            </Link>
          </div>
        </div>
      ) : null}
    </section>
  );
}
