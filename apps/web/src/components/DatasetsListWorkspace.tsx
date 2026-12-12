"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { useAuth } from "@/components/AuthProvider";
import { listDatasets, listProjects, type Dataset, type Project } from "@/lib/api";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function DatasetsListWorkspace() {
  const { user, accessToken, loading: authLoading } = useAuth();

  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [projectsById, setProjectsById] = useState<Record<string, Project>>({});
  const [loading, setLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const loadData = useCallback(
    async (signal?: AbortSignal) => {
      if (!accessToken) {
        setDatasets([]);
        return;
      }
      setLoading(true);
      setErrorMessage(null);
      try {
        const [dsResp, projResp] = await Promise.all([
          listDatasets(accessToken, { signal }),
          listProjects(accessToken, { includeArchived: true, signal }),
        ]);
        const projectMap: Record<string, Project> = {};
        for (const project of projResp.items) {
          projectMap[project.id] = project;
        }
        setProjectsById(projectMap);
        setDatasets(dsResp.items);
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        setErrorMessage(error instanceof Error ? error.message : "Failed to load datasets.");
      } finally {
        setLoading(false);
      }
    },
    [accessToken],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadData(controller.signal);
    return () => controller.abort();
  }, [loadData]);

  if (authLoading) {
    return (
      <div className="rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] p-6 text-sm text-[#5E5A50] dark:border-[#2A2A2A] dark:bg-[#171717] dark:text-[#898989]">
        Checking authentication status…
      </div>
    );
  }

  if (!user || !accessToken) {
    return (
      <section className="rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] p-6 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]">
        <h1 className="text-xl font-semibold text-[#1F1E1B] dark:text-[#EDEDED]">Datasets</h1>
        <p className="mt-2 text-sm text-[#5E5A50] dark:text-[#898989]">
          Sign in to inspect uploaded datasets and schemas.
        </p>
        <Link
          href="/auth"
          className="mt-4 inline-block rounded-lg border border-[#3ECF8E]/40 bg-[#006239] px-4 py-2 text-sm font-medium text-white hover:bg-[#004F2E] dark:border-[#3ECF8E]/40 dark:bg-[#006239] dark:text-white dark:hover:bg-[#007746]"
        >
          Go to sign in
        </Link>
      </section>
    );
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-4 border-b border-[#E4DFD3] pb-5 dark:border-[#2A2A2A]">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#1F1E1B] dark:text-[#EDEDED]">
            Datasets
          </h1>
          <p className="mt-1 text-sm text-[#5E5A50] dark:text-[#898989]">
            Browse uploaded CSV and XLSX datasets across your projects. Open any project to upload
            a new dataset.
          </p>
        </div>
        <Link
          href="/projects"
          className="rounded-lg border border-[#3ECF8E]/40 bg-[#006239] px-4 py-2 text-sm font-medium text-white hover:bg-[#004F2E] dark:border-[#3ECF8E]/40 dark:bg-[#006239] dark:text-white dark:hover:bg-[#007746]"
        >
          Open projects to upload
        </Link>
      </header>

      {errorMessage ? (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900 dark:border-rose-800/80 dark:bg-rose-950/60 dark:text-rose-200"
        >
          {errorMessage}
        </div>
      ) : null}

      {loading ? (
        <div className="rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] p-6 text-sm text-[#5E5A50] dark:border-[#2A2A2A] dark:bg-[#171717] dark:text-[#898989]">
          Loading datasets…
        </div>
      ) : datasets.length === 0 ? (
        <div className="rounded-xl border border-dashed border-[#D6D0C2] bg-[#FCFBF8] p-8 text-center text-sm text-[#5E5A50] dark:border-[#333333] dark:bg-[#171717] dark:text-[#898989]">
          No datasets uploaded yet. Open a project from{" "}
          <Link href="/projects" className="font-medium text-[#006239] underline dark:text-[#3ECF8E]">
            Projects
          </Link>{" "}
          to upload a CSV or XLSX file.
        </div>
      ) : (
        <ul className="grid gap-4 md:grid-cols-2">
          {datasets.map((dataset) => {
            const parentProject = projectsById[dataset.project_id];
            return (
              <li
                key={dataset.id}
                className="rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] p-5 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h2 className="text-base font-semibold text-[#1F1E1B] dark:text-[#EDEDED]">
                      {dataset.name}
                    </h2>
                    <p className="mt-0.5 text-xs text-[#5E5A50] dark:text-[#898989]">
                      Project:{" "}
                      {parentProject ? (
                        <Link
                          href={`/projects/${parentProject.id}`}
                          className="font-medium text-[#5E5A50] hover:underline dark:text-[#A1A1A1]"
                        >
                          {parentProject.name}
                        </Link>
                      ) : (
                        dataset.project_id
                      )}
                    </p>
                  </div>
                  <span className="rounded bg-[#F0ECE3] px-2 py-0.5 text-xs font-medium uppercase text-[#5E5A50] dark:bg-[#232323] dark:text-[#A1A1A1]">
                    {dataset.file_type}
                  </span>
                </div>

                <dl className="mt-3 grid grid-cols-3 gap-2 text-xs text-[#5E5A50] dark:text-[#898989]">
                  <div>
                    <dt className="text-[#5E5A50] dark:text-[#898989]">Rows</dt>
                    <dd className="font-medium text-[#1F1E1B] dark:text-[#EDEDED]">
                      {dataset.row_count?.toLocaleString() ?? "—"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[#5E5A50] dark:text-[#898989]">Columns</dt>
                    <dd className="font-medium text-[#1F1E1B] dark:text-[#EDEDED]">
                      {dataset.column_count ?? "—"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[#5E5A50] dark:text-[#898989]">Size</dt>
                    <dd className="font-medium text-[#1F1E1B] dark:text-[#EDEDED]">
                      {formatBytes(dataset.file_size_bytes)}
                    </dd>
                  </div>
                </dl>

                <div className="mt-4 border-t border-[#E4DFD3] pt-3 dark:border-[#2A2A2A]">
                  <Link
                    href={`/datasets/${dataset.id}`}
                    className="inline-block rounded-md border border-[#3ECF8E]/40 bg-[#006239] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#004F2E] dark:border-[#3ECF8E]/40 dark:bg-[#006239] dark:text-white dark:hover:bg-[#007746]"
                  >
                    Inspect preview &amp; schema
                  </Link>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
