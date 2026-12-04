import type { User } from "@supabase/supabase-js";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AuthContext, type AuthContextValue } from "@/components/AuthProvider";
import { ProjectsWorkspace } from "@/components/ProjectsWorkspace";

const MOCK_USER = {
  id: "11111111-1111-1111-1111-111111111111",
  email: "alice@example.com",
} as User;

function renderWorkspace(overrides: Partial<AuthContextValue> = {}) {
  const value: AuthContextValue = {
    user: MOCK_USER,
    accessToken: "jwt-alice",
    loading: false,
    configured: true,
    signIn: vi.fn(),
    signUp: vi.fn(),
    signOut: vi.fn(),
    ...overrides,
  };
  return render(
    <AuthContext.Provider value={value}>
      <ProjectsWorkspace />
    </AuthContext.Provider>,
  );
}

describe("ProjectsWorkspace", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("prompts unauthenticated visitors to sign in", () => {
    renderWorkspace({ user: null, accessToken: null });
    expect(screen.getByText(/Sign in to create and manage your DataForge/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Go to sign in/i })).toHaveAttribute("href", "/auth");
  });

  it("loads, creates, edits, and archives projects", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            items: [
              {
                id: "proj-1",
                owner_id: MOCK_USER.id,
                name: "Existing Study",
                description: "Initial notes",
                created_at: "2026-12-04T05:00:00Z",
                updated_at: "2026-12-04T05:00:00Z",
                archived_at: null,
              },
            ],
            limit: 50,
            offset: 0,
            count: 1,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            id: "proj-2",
            owner_id: MOCK_USER.id,
            name: "Churn Model",
            description: "Q4 dataset",
            created_at: "2026-12-04T05:01:00Z",
            updated_at: "2026-12-04T05:01:00Z",
            archived_at: null,
          }),
          { status: 201, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            id: "proj-2",
            owner_id: MOCK_USER.id,
            name: "Churn Model v2",
            description: "Q4 dataset",
            created_at: "2026-12-04T05:01:00Z",
            updated_at: "2026-12-04T05:02:00Z",
            archived_at: null,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            id: "proj-2",
            owner_id: MOCK_USER.id,
            name: "Churn Model v2",
            description: "Q4 dataset",
            created_at: "2026-12-04T05:01:00Z",
            updated_at: "2026-12-04T05:03:00Z",
            archived_at: "2026-12-04T05:03:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    renderWorkspace();

    await waitFor(() => {
      expect(screen.getByText("Existing Study")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Project name/i), {
      target: { value: "Churn Model" },
    });
    fireEvent.change(screen.getByLabelText(/Description \(optional\)/i), {
      target: { value: "Q4 dataset" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create project" }));

    await waitFor(() => {
      expect(screen.getByText("Churn Model")).toBeInTheDocument();
    });

    const editButtons = screen.getAllByRole("button", { name: "Edit" });
    fireEvent.click(editButtons[0]);
    fireEvent.change(screen.getByLabelText(/^Name$/i), {
      target: { value: "Churn Model v2" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(screen.getByText("Churn Model v2")).toBeInTheDocument();
    });

    const archiveButtons = screen.getAllByRole("button", { name: "Archive" });
    fireEvent.click(archiveButtons[0]);

    await waitFor(() => {
      expect(screen.queryByText("Churn Model v2")).not.toBeInTheDocument();
    });
    expect(fetchSpy).toHaveBeenCalledTimes(4);
  });

  it("renders backend error message when listing fails", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          code: "HTTP_401",
          message: "Invalid or expired authentication token.",
          request_id: "req-1",
        }),
        { status: 401, headers: { "Content-Type": "application/json" } },
      ),
    );

    renderWorkspace();

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        "Invalid or expired authentication token.",
      );
    });
  });
});
