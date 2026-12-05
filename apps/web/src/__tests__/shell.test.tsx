import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import HomePage from "@/app/page";
import { ApiStatusCard } from "@/components/ApiStatusCard";
import { AppShell } from "@/components/AppShell";
import { AuthProvider } from "@/components/AuthProvider";

describe("DataForge shell", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders all main navigation sections", () => {
    render(
      <AuthProvider>
        <AppShell>
          <div>Workspace body</div>
        </AppShell>
      </AuthProvider>,
    );

    const nav = screen.getByRole("navigation", { name: "Main navigation" });
    for (const label of ["Overview", "Projects", "Datasets", "Experiments", "Reports", "Settings"]) {
      expect(nav).toHaveTextContent(label);
    }
    expect(screen.getByRole("link", { name: "Projects" })).toHaveAttribute("href", "/projects");
    expect(screen.getByRole("link", { name: "Datasets" })).toHaveAttribute("href", "/datasets");
    expect(screen.getByRole("link", { name: "Reports" })).toHaveAttribute("href", "/reports");
  });

  it("displays connected backend health metadata when /api/v1/health succeeds", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          status: "ok",
          service: "DataForge API",
          version: "0.1.0",
          environment: "test",
          timestamp: "2026-12-03T18:00:00Z",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    render(<ApiStatusCard />);
    expect(screen.getByText(/Checking backend connectivity/i)).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeInTheDocument();
    });
    expect(screen.getByText("DataForge API")).toBeInTheDocument();
    expect(screen.getByText("0.1.0")).toBeInTheDocument();
  });

  it("shows an actionable unreachable message when the health request fails", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Connection refused"));

    render(<ApiStatusCard />);

    await waitFor(() => {
      expect(screen.getByText("Backend unreachable")).toBeInTheDocument();
    });
    expect(screen.getByText("Connection refused")).toBeInTheDocument();
  });

  it("renders overview quick-start links and downloadable sample CSV", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          status: "ok",
          service: "DataForge API",
          version: "0.1.0",
          environment: "test",
          timestamp: "2026-12-05T10:00:00Z",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    render(
      <AuthProvider>
        <HomePage />
      </AuthProvider>,
    );

    expect(screen.getByText("DataForge Workspace")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Download Sample CSV/i })).toHaveAttribute(
      "href",
      "/sample-datasets/customer_churn_demo.csv",
    );
    expect(screen.getByRole("link", { name: "Open Projects" })).toHaveAttribute("href", "/projects");
    expect(screen.getByRole("link", { name: "Open Reports & Exports" })).toHaveAttribute(
      "href",
      "/reports",
    );

    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeInTheDocument();
    });
  });
});
