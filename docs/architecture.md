# DataForge Architecture (Milestones 0–6)

## Overview
DataForge is a web-first data science and baseline AutoML workspace built as a monorepo with clear boundaries between the UI, API orchestration, background compute, and data storage.

## Monorepo Layout
- `apps/web/` — Next.js + TypeScript frontend (`/` overview, `/auth` sign-in/sign-up, `/projects` & `/projects/[projectId]` project workspace, `/datasets` & `/datasets/[datasetId]` preview, schema overrides, profiling dashboard, Recharts EDA workspace, Cleaning & Preprocessing workspace, Model Lab, AI insights, and `/reports` report builder & export workspace).
- `services/api/` — FastAPI service, request/response schemas, JWT auth verifier, PostgREST repositories (`projects`, `datasets`, `analysis_jobs`, `preprocessing_configs`, `experiments`, `reports`), server-side Gemini explanation client with deterministic fallback (`gemini.py`), private Supabase Storage clients (`datasets`, `dataforge-artifacts`), middleware, and tests.
- `services/worker/` — Asynchronous `ThreadPoolExecutor` worker (`services/worker/jobs.py`) executing profiling, EDA, and ML training/evaluation jobs off the API request thread.
- `ml/` — Deterministic Python CSV/XLSX validation and schema inference (`ml/datasets/`), data profiling (`ml/profiling/`), EDA chart aggregations (`ml/eda/`), leak-free scikit-learn `ColumnTransformer` + `Pipeline` preprocessing (`ml/preprocessing/`), evaluation metrics (`ml/evaluation/`), supervised ML training (`ml/training/`), and deterministic reporting, CSV/JSON exporters, and pure-Python PDF 1.4 generation (`ml/reporting/`).
- `supabase/` — Supabase local config (`config.toml`), versioned SQL schema/RLS migrations (`migrations/`), and seed notes (`seed.sql`).
- `docs/` — Product specification (`DATAFORGE_DESIGN.md`) and architecture notes.

## Core Architectural Boundaries
1. **Database & Row Level Security (Milestone 1):** `public.profiles` and `public.projects` enforce `ENABLE` + `FORCE ROW LEVEL SECURITY`, revoke `anon` grants, and restrict all reads/writes to `(SELECT auth.uid()) = owner_id` (or `id`).
2. **Backend Authorization:** FastAPI verifies Bearer JWTs via Supabase Auth (`/auth/v1/user`) and forwards the caller's own user JWT (`Authorization: Bearer ...` + `apikey: SUPABASE_ANON_KEY`) to PostgREST so database RLS is always enforced alongside explicit `owner_id` filtering. `SUPABASE_SERVICE_ROLE_KEY` is never exposed to the browser or used to bypass user RLS in Milestone 1 routes.
3. **Deterministic Python Source of Truth:** Statistics, data quality profiles, preprocessing transforms, and evaluation metrics will be computed by backend Python code (`services/` and `ml/`).
4. **Server-Only AI Explanations (Milestone 6):** The frontend never communicates directly with the Gemini API. `POST /api/v1/datasets/{id}/explanations` constructs compact computed summaries (`raw_rows_included: false`), instructs Gemini to cite only supplied metrics without causal claims, labels output as AI-assisted with model/prompt version, and falls back deterministically when Gemini is unavailable.
5. **Immutable Original Datasets (Milestone 2):** Uploaded CSV/XLSX files are validated (`ml/datasets/io.py`), stored privately in the `'datasets'` Supabase Storage bucket with `x-upsert: false` and owner-folder RLS (`(storage.foldername(name))[1] = auth.uid()::text`), and never mutated during preview or schema overrides.
6. **Deterministic Reporting & Safe Exports (Milestone 6):** Report PDFs (`ml/reporting/pdf.py`) and CSV/JSON exports use stored backend results verbatim, embed dataset IDs, random seeds, and runtime package versions, persist PDFs in `'dataforge-artifacts'` with `public.reports` RLS, and gate `.joblib` model exports behind explicit security-warning acknowledgement.

## API Conventions
- **Versioning:** MVP endpoints live under `/api/v1` (`/api/v1/health`, `/api/v1/auth/me`, `/api/v1/projects`, `/api/v1/projects/{id}`, `/api/v1/projects/{id}/datasets`, `/api/v1/datasets`, `/api/v1/datasets/{id}`, `/api/v1/datasets/{id}/preview`, `/api/v1/datasets/{id}/schema`, `/api/v1/datasets/{id}/profile`, `/api/v1/datasets/{id}/eda`, `/api/v1/datasets/{id}/jobs`, `/api/v1/jobs/{id}`, `/api/v1/datasets/{id}/preprocessing/preview`, `/api/v1/datasets/{id}/preprocessing`, `/api/v1/preprocessing/{id}`, `/api/v1/datasets/{id}/target-inspect`, `/api/v1/datasets/{id}/experiments`, `/api/v1/projects/{id}/experiments`, `/api/v1/experiments/{id}`, `/api/v1/experiments/compare`, `/api/v1/datasets/{id}/explanations`, `/api/v1/projects/{id}/reports`, `/api/v1/reports`, `/api/v1/reports/{id}`, `/api/v1/reports/{id}/download`, `/api/v1/datasets/{id}/exports/analysis`, `/api/v1/experiments/{id}/exports/metrics`, `/api/v1/experiments/{id}/exports/model`). Root `GET /health` is also exposed for infrastructure health probes.
- **Request Correlation:** Every request accepts or generates a sanitized `X-Request-ID` header, echoed on the response and included in error payloads.
- **Error Envelope:** All HTTP, validation, and unhandled errors return a consistent JSON structure:
  ```json
  {
    "code": "string",
    "message": "string",
    "details": null,
    "request_id": "string"
  }
  ```
