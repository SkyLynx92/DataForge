import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AuthForm } from "@/components/AuthForm";
import { AuthContext, type AuthContextValue } from "@/components/AuthProvider";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
}));

function renderWithAuth(overrides: Partial<AuthContextValue> = {}) {
  const value: AuthContextValue = {
    user: null,
    accessToken: null,
    loading: false,
    configured: true,
    signIn: vi.fn().mockResolvedValue({ error: null }),
    signUp: vi.fn().mockResolvedValue({ error: null }),
    signOut: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  };
  return render(
    <AuthContext.Provider value={value}>
      <AuthForm />
    </AuthContext.Provider>,
  );
}

describe("AuthForm", () => {
  it("toggles between Sign in and Sign up modes", () => {
    renderWithAuth();

    expect(screen.getByRole("heading", { name: /Sign in to DataForge/i })).toBeInTheDocument();
    expect(screen.queryByLabelText(/Display name/i)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Sign up" }));
    expect(
      screen.getByRole("heading", { name: /Create your DataForge account/i }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText(/Display name/i)).toBeInTheDocument();
  });

  it("validates email and minimum password length", () => {
    const signIn = vi.fn();
    renderWithAuth({ signIn });

    fireEvent.change(screen.getByLabelText(/^Email$/i), { target: { value: "alice@example.com" } });
    fireEvent.change(screen.getByLabelText(/^Password$/i), { target: { value: "123" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(screen.getByRole("alert")).toHaveTextContent(/at least 6 characters/i);
    expect(signIn).not.toHaveBeenCalled();
  });

  it("displays configuration warning when Supabase env vars are missing", () => {
    renderWithAuth({ configured: false });

    expect(screen.getByRole("alert")).toHaveTextContent(
      /Supabase environment variables not configured/i,
    );
    expect(screen.getByRole("button", { name: "Sign in" })).toBeDisabled();
  });
});
