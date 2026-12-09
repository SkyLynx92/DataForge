import type { User } from "@supabase/supabase-js";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import AuthConfirmPage from "@/app/auth/confirm/page";
import { AuthConfirmPanel } from "@/components/AuthConfirmPanel";
import { AuthContext, AuthProvider, type AuthContextValue } from "@/components/AuthProvider";
import { formatAuthConfirmError, parseAuthConfirmParams } from "@/lib/authRedirect";
import * as supabaseLib from "@/lib/supabase";

vi.mock("next/navigation", () => ({
  usePathname: () => "/auth/confirm",
  useRouter: () => ({ push: vi.fn() }),
}));

function renderConfirmWithContext(overrides: Partial<AuthContextValue> = {}) {
  const value: AuthContextValue = {
    user: null,
    accessToken: null,
    loading: false,
    configured: true,
    signIn: vi.fn().mockResolvedValue({ error: null }),
    signUp: vi.fn().mockResolvedValue({ error: null }),
    resendConfirmation: vi.fn().mockResolvedValue({ error: null }),
    signOut: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  };
  return render(
    <AuthContext.Provider value={value}>
      <AuthConfirmPanel />
    </AuthContext.Provider>,
  );
}

describe("Canonical auth URL & redirect parsing", () => {
  const originalSiteUrl = process.env.NEXT_PUBLIC_SITE_URL;
  const originalSupabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const originalSupabaseKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;

  beforeEach(() => {
    process.env.NEXT_PUBLIC_SUPABASE_URL = "https://example.supabase.co";
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY = "anon-test-key";
    supabaseLib.resetSupabaseBrowserClientForTest();
  });

  afterEach(() => {
    process.env.NEXT_PUBLIC_SITE_URL = originalSiteUrl;
    process.env.NEXT_PUBLIC_SUPABASE_URL = originalSupabaseUrl;
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY = originalSupabaseKey;
    window.history.replaceState({}, "", "/");
    vi.restoreAllMocks();
  });

  it("derives canonical redirect URL from NEXT_PUBLIC_SITE_URL or browser origin", () => {
    process.env.NEXT_PUBLIC_SITE_URL = "https://zelphi.example.com///";
    expect(supabaseLib.getAuthSiteUrl()).toBe("https://zelphi.example.com");
    expect(supabaseLib.getEmailConfirmRedirectUrl()).toBe(
      "https://zelphi.example.com/auth/confirm",
    );

    delete process.env.NEXT_PUBLIC_SITE_URL;
    expect(supabaseLib.getAuthSiteUrl()).toBe(window.location.origin.replace(/\/+$/, ""));
    expect(supabaseLib.getEmailConfirmRedirectUrl()).toBe(
      `${window.location.origin.replace(/\/+$/, "")}/auth/confirm`,
    );
  });

  it("parses token_hash, pkce_code, and query/hash errors without mixing flows", () => {
    expect(parseAuthConfirmParams("?token_hash=tok_123&type=signup", "")).toEqual({
      mode: "token_hash",
      tokenHash: "tok_123",
      otpType: "signup",
    });

    expect(parseAuthConfirmParams("?code=pkce_abc", "")).toEqual({
      mode: "pkce_code",
      code: "pkce_abc",
    });

    // If token_hash and code somehow appear together, token_hash takes deterministic precedence.
    expect(parseAuthConfirmParams("?token_hash=tok_123&type=signup&code=pkce_abc", "")).toEqual({
      mode: "token_hash",
      tokenHash: "tok_123",
      otpType: "signup",
    });

    const parsedHashErr = parseAuthConfirmParams(
      "",
      "#error=access_denied&error_code=otp_expired&error_description=Email+link+is+invalid+or+has+expired",
    );
    expect(parsedHashErr.mode).toBe("error");
    if (parsedHashErr.mode === "error") {
      expect(parsedHashErr.errorCode).toBe("otp_expired");
      expect(parsedHashErr.friendlyMessage).toMatch(/expired or was already used/i);
    }

    expect(parseAuthConfirmParams("", "")).toEqual({ mode: "none" });
    expect(formatAuthConfirmError("otp_expired", null)).toMatch(/security scanner/i);
  });

  it("passes canonical emailRedirectTo in AuthProvider signUp and resendConfirmation", async () => {
    process.env.NEXT_PUBLIC_SITE_URL = "https://zelphi.example.com";
    const signUpSpy = vi.fn().mockResolvedValue({
      data: { user: { id: "u-1", email: "alice@example.com" }, session: null },
      error: null,
    });
    const resendSpy = vi.fn().mockResolvedValue({ data: {}, error: null });

    const mockClient = {
      auth: {
        getSession: vi.fn().mockResolvedValue({ data: { session: null } }),
        onAuthStateChange: vi.fn().mockReturnValue({
          data: { subscription: { unsubscribe: vi.fn() } },
        }),
        signUp: signUpSpy,
        resend: resendSpy,
        signInWithPassword: vi.fn(),
        signOut: vi.fn(),
      },
    };
    vi.spyOn(supabaseLib, "getSupabaseBrowserClient").mockReturnValue(
      mockClient as unknown as ReturnType<typeof supabaseLib.getSupabaseBrowserClient>,
    );

    function Harness() {
      const { signUp, resendConfirmation } = React.useContext(AuthContext)!;
      return (
        <div>
          <button
            type="button"
            onClick={() => void signUp("alice@example.com", "secret123", "Alice")}
          >
            Trigger SignUp
          </button>
          <button
            type="button"
            onClick={() => void resendConfirmation?.("alice@example.com")}
          >
            Trigger Resend
          </button>
        </div>
      );
    }

    const React = await import("react");
    render(
      <AuthProvider>
        <Harness />
      </AuthProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Trigger SignUp" }));
    await waitFor(() => {
      expect(signUpSpy).toHaveBeenCalledWith({
        email: "alice@example.com",
        password: "secret123",
        options: {
          emailRedirectTo: "https://zelphi.example.com/auth/confirm",
          data: { display_name: "Alice" },
        },
      });
    });

    fireEvent.click(screen.getByRole("button", { name: "Trigger Resend" }));
    await waitFor(() => {
      expect(resendSpy).toHaveBeenCalledWith({
        type: "signup",
        email: "alice@example.com",
        options: {
          emailRedirectTo: "https://zelphi.example.com/auth/confirm",
        },
      });
    });
  });
});

describe("/auth/confirm scanner-safe verification & error handling", () => {
  const originalSupabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const originalSupabaseKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;

  beforeEach(() => {
    process.env.NEXT_PUBLIC_SUPABASE_URL = "https://example.supabase.co";
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY = "anon-test-key";
  });

  afterEach(() => {
    process.env.NEXT_PUBLIC_SUPABASE_URL = originalSupabaseUrl;
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY = originalSupabaseKey;
    window.history.replaceState({}, "", "/");
    vi.restoreAllMocks();
  });

  it("does NOT consume token_hash on mount and verifies via verifyOtp on explicit user click", async () => {
    window.history.replaceState({}, "", "/auth/confirm?token_hash=hash_abc&type=signup");
    const verifyOtpSpy = vi.fn().mockResolvedValue({
      data: {
        user: { id: "u-1", email: "alice@example.com" },
        session: { access_token: "jwt-123", user: { id: "u-1", email: "alice@example.com" } },
      },
      error: null,
    });
    const exchangeSpy = vi.fn();

    vi.spyOn(supabaseLib, "getSupabaseBrowserClient").mockReturnValue({
      auth: {
        verifyOtp: verifyOtpSpy,
        exchangeCodeForSession: exchangeSpy,
      },
    } as unknown as ReturnType<typeof supabaseLib.getSupabaseBrowserClient>);

    renderConfirmWithContext();

    // Scanner-safe: mounting the page must NOT call verifyOtp or exchangeCodeForSession
    const confirmButton = await screen.findByRole("button", { name: "Confirm email address" });
    expect(verifyOtpSpy).not.toHaveBeenCalled();
    expect(exchangeSpy).not.toHaveBeenCalled();

    fireEvent.click(confirmButton);
    await waitFor(() => {
      expect(verifyOtpSpy).toHaveBeenCalledWith({
        token_hash: "hash_abc",
        type: "signup",
      });
    });
    expect(exchangeSpy).not.toHaveBeenCalled();
    expect(screen.getByRole("status")).toHaveTextContent(/Your email address is confirmed/i);
    expect(screen.getByRole("link", { name: "Continue to Projects" })).toHaveAttribute(
      "href",
      "/projects",
    );
    expect(window.location.search).toBe("");
  });

  it("exchanges PKCE code via exchangeCodeForSession on click and never calls verifyOtp", async () => {
    window.history.replaceState({}, "", "/auth/confirm?code=pkce_code_999");
    const verifyOtpSpy = vi.fn();
    const exchangeSpy = vi.fn().mockResolvedValue({
      data: {
        user: { id: "u-1", email: "alice@example.com" },
        session: { access_token: "jwt-pkce" },
      },
      error: null,
    });

    vi.spyOn(supabaseLib, "getSupabaseBrowserClient").mockReturnValue({
      auth: {
        verifyOtp: verifyOtpSpy,
        exchangeCodeForSession: exchangeSpy,
      },
    } as unknown as ReturnType<typeof supabaseLib.getSupabaseBrowserClient>);

    renderConfirmWithContext();

    const confirmButton = await screen.findByRole("button", { name: "Confirm email address" });
    expect(exchangeSpy).not.toHaveBeenCalled();

    fireEvent.click(confirmButton);
    await waitFor(() => {
      expect(exchangeSpy).toHaveBeenCalledWith("pkce_code_999");
    });
    expect(verifyOtpSpy).not.toHaveBeenCalled();
    expect(screen.getByRole("status")).toHaveTextContent(/Your email address is confirmed/i);
  });

  it("handles already-established PKCE session without double-exchanging code", async () => {
    window.history.replaceState({}, "", "/auth/confirm?code=pkce_auto");
    const exchangeSpy = vi.fn();
    vi.spyOn(supabaseLib, "getSupabaseBrowserClient").mockReturnValue({
      auth: { exchangeCodeForSession: exchangeSpy },
    } as unknown as ReturnType<typeof supabaseLib.getSupabaseBrowserClient>);

    renderConfirmWithContext({
      user: { id: "u-1", email: "alice@example.com" } as User,
      accessToken: "jwt-active",
    });

    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent(/Your email address is confirmed/i);
    });
    expect(exchangeSpy).not.toHaveBeenCalled();
    expect(screen.getByRole("link", { name: "Continue to Projects" })).toHaveAttribute(
      "href",
      "/projects",
    );
  });

  it("shows friendly Zelphi error and allows resending on expired/reused token_hash", async () => {
    window.history.replaceState({}, "", "/auth/confirm?token_hash=used_tok&type=signup");
    const verifyOtpSpy = vi.fn().mockResolvedValue({
      data: { user: null, session: null },
      error: { code: "otp_expired", message: "Email link is invalid or has expired" },
    });
    const resendConfirmation = vi.fn().mockResolvedValue({ error: null });

    vi.spyOn(supabaseLib, "getSupabaseBrowserClient").mockReturnValue({
      auth: { verifyOtp: verifyOtpSpy },
    } as unknown as ReturnType<typeof supabaseLib.getSupabaseBrowserClient>);

    renderConfirmWithContext({ resendConfirmation });

    fireEvent.click(await screen.findByRole("button", { name: "Confirm email address" }));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/expired or was already used/i);
    });

    fireEvent.change(screen.getByLabelText(/Resend confirmation email/i), {
      target: { value: "alice@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Resend confirmation email" }));
    await waitFor(() => {
      expect(resendConfirmation).toHaveBeenCalledWith("alice@example.com");
    });
    expect(screen.getByRole("status")).toHaveTextContent(
      /new confirmation link has been sent to alice@example.com/i,
    );
  });

  it("renders AuthConfirmPage for URL hash otp_expired errors with resend form", async () => {
    window.history.replaceState(
      {},
      "",
      "/auth/confirm#error=access_denied&error_code=otp_expired&error_description=Email+link+is+invalid+or+has+expired",
    );
    const resendConfirmation = vi.fn().mockResolvedValue({ error: null });

    render(
      <AuthContext.Provider
        value={{
          user: null,
          accessToken: null,
          loading: false,
          configured: true,
          signIn: vi.fn().mockResolvedValue({ error: null }),
          signUp: vi.fn().mockResolvedValue({ error: null }),
          resendConfirmation,
          signOut: vi.fn().mockResolvedValue(undefined),
        }}
      >
        <AuthConfirmPage />
      </AuthContext.Provider>,
    );

    expect(await screen.findByRole("heading", { name: "Email Confirmation" })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(/expired or was already used/i);
    expect(screen.getByRole("link", { name: "Return to Sign in" })).toHaveAttribute("href", "/auth");
  });

  it("waits for authLoading in PKCE mode before showing manual confirm button and confirms when session resolves", async () => {
    window.history.replaceState({}, "", "/auth/confirm?code=pkce_inflight");
    const exchangeSpy = vi.fn();
    vi.spyOn(supabaseLib, "getSupabaseBrowserClient").mockReturnValue({
      auth: { exchangeCodeForSession: exchangeSpy },
    } as unknown as ReturnType<typeof supabaseLib.getSupabaseBrowserClient>);

    const baseValue: AuthContextValue = {
      user: null,
      accessToken: null,
      loading: true,
      configured: true,
      signIn: vi.fn().mockResolvedValue({ error: null }),
      signUp: vi.fn().mockResolvedValue({ error: null }),
      resendConfirmation: vi.fn().mockResolvedValue({ error: null }),
      signOut: vi.fn().mockResolvedValue(undefined),
    };

    const { rerender } = render(
      <AuthContext.Provider value={baseValue}>
        <AuthConfirmPanel />
      </AuthContext.Provider>,
    );

    expect(await screen.findByText(/Confirming your email/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm email address" })).not.toBeInTheDocument();
    expect(exchangeSpy).not.toHaveBeenCalled();

    rerender(
      <AuthContext.Provider
        value={{
          ...baseValue,
          loading: false,
          user: { id: "u-1", email: "alice@example.com" } as User,
          accessToken: "jwt-pkce-auto",
        }}
      >
        <AuthConfirmPanel />
      </AuthContext.Provider>,
    );

    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent(/Your email address is confirmed/i);
    });
    expect(exchangeSpy).not.toHaveBeenCalled();
    expect(window.location.search).toBe("");
  });

  it("shows friendly cross-device sign-in guidance for PKCE code_verifier errors", async () => {
    const rawError = "invalid request: both auth code and code verifier should be non-empty";
    expect(formatAuthConfirmError(null, rawError)).toMatch(
      /different browser or device.*sign in with your email and password/i,
    );

    window.history.replaceState({}, "", "/auth/confirm?code=pkce_other_device");
    const exchangeSpy = vi.fn().mockResolvedValue({
      data: { user: null, session: null },
      error: { message: rawError },
    });
    vi.spyOn(supabaseLib, "getSupabaseBrowserClient").mockReturnValue({
      auth: { exchangeCodeForSession: exchangeSpy },
    } as unknown as ReturnType<typeof supabaseLib.getSupabaseBrowserClient>);

    renderConfirmWithContext();

    fireEvent.click(await screen.findByRole("button", { name: "Confirm email address" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/different browser or device/i);
    expect(alert).toHaveTextContent(/sign in with your email and password/i);
    expect(alert).not.toHaveTextContent(/both auth code and code verifier should be non-empty/i);
    expect(screen.getByRole("link", { name: "Return to Sign in" })).toHaveAttribute("href", "/auth");
  });
});
