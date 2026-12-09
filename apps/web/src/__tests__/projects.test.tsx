import type { User } from "@supabase/supabase-js";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AuthContext, type AuthContextValue } from "@/components/AuthProvider";
import { ProjectDetailWorkspace } from "@/components/ProjectDetailWorkspace";
import { ProjectsWorkspace } from "@/components/ProjectsWorkspace";

const mockPush = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mockPush }),
}));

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
    mockPush.mockReset();
  });

  it("prompts unauthenticated visitors to sign in", () => {
    renderWorkspace({ user: null, accessToken: null });
    expect(screen.getByText(/Sign in to create and manage your Zelphi/i)).toBeInTheDocument();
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

  it("opens ConfirmDialog on Delete, supports Cancel, and removes project on confirm", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            items: [
              {
                id: "proj-del-1",
                owner_id: MOCK_USER.id,
                name: "Retail Sales Forecasting",
                description: "Store revenue",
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
      .mockResolvedValueOnce(new Response(null, { status: 204 }));

    renderWorkspace();
    await waitFor(() => {
      expect(screen.getByText("Retail Sales Forecasting")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Delete this project?")).toBeInTheDocument();
    expect(within(dialog).getByText(/Retail Sales Forecasting/)).toBeInTheDocument();
    expect(
      within(dialog).getByText(/All datasets, experiments, and reports/i),
    ).toBeInTheDocument();

    // Cancel closes dialog without issuing DELETE
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledTimes(1);

    // Confirm triggers DELETE and removes project from list
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete project" }));

    await waitFor(() => {
      expect(screen.queryByText("Retail Sales Forecasting")).not.toBeInTheDocument();
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledTimes(2);
    expect(fetchSpy.mock.calls[1]?.[0]).toMatch(/\/api\/v1\/projects\/proj-del-1$/);
    expect(fetchSpy.mock.calls[1]?.[1]).toMatchObject({ method: "DELETE" });
  });

  it("displays deletion error inside ConfirmDialog and keeps project in list", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            items: [
              {
                id: "proj-del-err",
                owner_id: MOCK_USER.id,
                name: "Protected Study",
                description: null,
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
            code: "HTTP_502",
            message: "Database service unavailable.",
            request_id: "req-del-err",
          }),
          { status: 502, headers: { "Content-Type": "application/json" } },
        ),
      );

    renderWorkspace();
    await waitFor(() => {
      expect(screen.getByText("Protected Study")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete project" }));

    const dialog = screen.getByRole("dialog");
    await waitFor(() => {
      expect(within(dialog).getByRole("alert")).toHaveTextContent(
        "Database service unavailable.",
      );
    });
    expect(screen.getByText("Protected Study")).toBeInTheDocument();
  });

  it("deletes project from ProjectDetailWorkspace and redirects to /projects", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            id: "proj-detail-1",
            owner_id: MOCK_USER.id,
            name: "Detail Workspace Project",
            description: "Desc",
            created_at: "2026-12-04T05:00:00Z",
            updated_at: "2026-12-04T05:00:00Z",
            archived_at: null,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ items: [], limit: 50, offset: 0, count: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(new Response(null, { status: 204 }));

    render(
      <AuthContext.Provider
        value={{
          user: MOCK_USER,
          accessToken: "jwt-alice",
          loading: false,
          configured: true,
          signIn: vi.fn(),
          signUp: vi.fn(),
          signOut: vi.fn(),
        }}
      >
        <ProjectDetailWorkspace projectId="proj-detail-1" />
      </AuthContext.Provider>,
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Detail Workspace Project" })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Delete project" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete project" }));

    await waitFor(() => {
      expect(mockPush).toHaveBeenCalledWith("/projects");
    });
  });
});
