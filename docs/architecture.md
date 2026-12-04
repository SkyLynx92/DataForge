# DataForge Architecture (Milestones 0–1)

## Overview
DataForge is a web-first data science and baseline AutoML workspace built as a monorepo with clear boundaries between the UI, API orchestration, background compute, and data storage.

## Monorepo Layout
- `apps/web/` — Next.js + TypeScript frontend (`/` overview, `/auth` Supabase sign-in/sign-up, `/projects` project workspace).
- `services/api/` — FastAPI service, request/response schemas, JWT auth verifier, PostgREST repositories, middleware, and tests.
- `services/worker/` — Placeholder package for asynchronous profiling, EDA, and ML training jobs (introduced in Milestone 3).
- `ml/` — Deterministic Python data profiling, preprocessing, training, and evaluation modules (expanded in Milestones 3–5).
- `supabase/` — Supabase local config (`config.toml`), versioned SQL schema/RLS migrations (`migrations/`), and seed notes (`seed.sql`).
- `docs/` — Product specification (`DATAFORGE_DESIGN.md`) and architecture notes.

## Core Architectural Boundaries
1. **Database & Row Level Security (Milestone 1):** `public.profiles` and `public.projects` enforce `ENABLE` + `FORCE ROW LEVEL SECURITY`, revoke `anon` grants, and restrict all reads/writes to `(SELECT auth.uid()) = owner_id` (or `id`).
2. **Backend Authorization:** FastAPI verifies Bearer JWTs via Supabase Auth (`/auth/v1/user`) and forwards the caller's own user JWT (`Authorization: Bearer ...` + `apikey: SUPABASE_ANON_KEY`) to PostgREST so database RLS is always enforced alongside explicit `owner_id` filtering. `SUPABASE_SERVICE_ROLE_KEY` is never exposed to the browser or used to bypass user RLS in Milestone 1 routes.
3. **Deterministic Python Source of Truth:** Statistics, data quality profiles, preprocessing transforms, and evaluation metrics will be computed by backend Python code (`services/` and `ml/`).
4. **Server-Only AI Explanations (Milestone 6+):** The frontend never communicates directly with the Gemini API.
5. **Immutable Original Datasets (Milestone 2+):** Uploaded CSV/XLSX files will be stored privately and never mutated in place.

## API Conventions
- **Versioning:** MVP endpoints live under `/api/v1` (`/api/v1/health`, `/api/v1/auth/me`, `/api/v1/projects`, `/api/v1/projects/{id}`). Root `GET /health` is also exposed for infrastructure health probes.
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
