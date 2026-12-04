# DataForge Architecture (Milestone 0)

## Overview
DataForge is a web-first data science and baseline AutoML workspace built as a monorepo with clear boundaries between the UI, API orchestration, background compute, and data storage.

## Monorepo Layout
- `apps/web/` — Next.js + TypeScript frontend workspace shell (Tailwind CSS).
- `services/api/` — FastAPI application, request/response schemas, middleware, and configuration.
- `services/worker/` — Placeholder package for asynchronous profiling, EDA, and ML training jobs (introduced in Milestone 3).
- `ml/` — Deterministic Python data profiling, preprocessing, training, and evaluation modules (expanded in Milestones 3–5).
- `supabase/migrations/` — Versioned SQL schema and RLS migrations (introduced in Milestone 1).
- `docs/` — Product specification (`DATAFORGE_DESIGN.md`) and architecture notes.

## Core Architectural Boundaries
1. **Deterministic Python Source of Truth:** All statistics, data quality profiles, preprocessing transforms, and evaluation metrics are computed by backend Python code (`services/` and `ml/`).
2. **Server-Only AI Explanations (Milestone 6+):** The frontend never communicates directly with the Gemini API. Only compact, computed summaries are sent by backend services when explicitly requested.
3. **Immutable Original Datasets (Milestone 2+):** Uploaded CSV/XLSX files are stored privately and never mutated in place.
4. **Database & Access Control (Milestone 1+):** PostgreSQL with Row Level Security (RLS) and server-side ownership checks enforce user isolation.

## API Conventions
- **Versioning:** MVP endpoints live under `/api/v1` (e.g. `GET /api/v1/health`). Root `GET /health` is also exposed for infrastructure health probes.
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
