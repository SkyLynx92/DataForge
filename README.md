# DataForge

DataForge is a web-first AI data analysis and baseline AutoML workspace that turns uploaded tabular datasets into reproducible, inspectable analysis and machine-learning experiments.

- **Specification:** [`docs/DATAFORGE_DESIGN.md`](docs/DATAFORGE_DESIGN.md)
- **Architecture Notes:** [`docs/architecture.md`](docs/architecture.md)

## Core Principles

- **Python is the source of truth:** Statistics, profiling, preprocessing, and model metrics are computed deterministically by backend Python code (`services/` and `ml/`).
- **Grounded AI assistance:** Gemini explanations (Milestone 6) run strictly server-side over compact computed summaries—never directly from the browser or on raw uploaded datasets by default.
- **Reproducibility & privacy:** Original uploaded files remain immutable, preprocessing fits only on training data, and secrets stay out of source control.

## Repository Structure

```text
dataforge/
├── apps/
│   └── web/                      # Next.js + TypeScript frontend shell
├── services/
│   ├── api/                      # FastAPI service, schemas, and tests
│   └── worker/                   # Background job worker package (Milestone 3+)
├── ml/                           # Deterministic profiling, EDA, preprocessing, and ML
├── supabase/
│   ├── config.toml               # Local Supabase project settings
│   ├── seed.sql                  # Seed instructions (no hardcoded secrets)
│   └── migrations/               # Versioned SQL schema and RLS migrations
├── docs/
│   ├── DATAFORGE_DESIGN.md       # Product & technical specification
│   └── architecture.md           # High-level architecture overview
├── .github/workflows/ci.yml      # Backend and frontend CI checks
├── .env.example                  # Environment variable template (no real secrets)
├── pyproject.toml                # Python dependencies and Ruff/mypy/pytest config
└── README.md
```

## Prerequisites

- **Python:** 3.12+ (tested locally with Python 3.15.2)
- **uv:** 0.13+
- **Node.js & npm:** Node.js 20+ / 22+ LTS (tested locally with Node.js v26.14.0 and npm 11.21.3)

## Local Setup

1. **Create a local environment file** from `.env.example` (do not commit `.env`):

   **Windows PowerShell:**
   ```powershell
   Copy-Item .env.example .env
   ```

   **macOS / Linux:**
   ```bash
   cp .env.example .env
   ```

2. **Install Python dependencies:**
   ```bash
   uv sync
   ```

3. **Install frontend dependencies:**
   ```bash
   npm --prefix apps/web install
   ```
   *(On Windows PowerShell with `Restricted` script execution policy, use `npm.cmd --prefix apps/web install`.)*

4. **Configure Supabase & apply SQL migrations (Milestone 1):**
   - **Backend environment (`.env` at repository root):** FastAPI reads `.env` from the repository root. Set `SUPABASE_URL` and `SUPABASE_ANON_KEY` (either the newer `sb_publishable_...` key or legacy `anon` key works).
   - **Frontend environment (`apps/web/.env.local`):** Next.js only reads environment files inside `apps/web/`, **not** the repository root `.env`. Create `apps/web/.env.local` with `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, and `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000`.
   - **Never add server secrets (`SUPABASE_SERVICE_ROLE_KEY`, `GEMINI_API_KEY`, `DATABASE_URL`) to `apps/web/.env.local` or any `NEXT_PUBLIC_*` variable.**
   - **Restart/rebuild note:** `NEXT_PUBLIC_*` variables are embedded by Next.js at startup/build time. Whenever you edit `apps/web/.env.local`, restart `npm --prefix apps/web run dev` (or re-run `npm --prefix apps/web run build` for `next start`), and restart `uvicorn` if you edit root `.env`.
   - Apply the SQL migrations in order via Supabase CLI (`supabase db push` / `supabase migration up`) or your Supabase project SQL editor:
     1. [`supabase/migrations/20261204000001_create_profiles_and_projects.sql`](supabase/migrations/20261204000001_create_profiles_and_projects.sql) — `public.profiles`, `public.projects`, indexes, triggers, column-scoped grants, and owner RLS.
     2. [`supabase/migrations/20261204000002_create_datasets_and_storage.sql`](supabase/migrations/20261204000002_create_datasets_and_storage.sql) — `public.datasets` metadata table, column-scoped grants, owner + project-ownership RLS, and private `'datasets'` Storage bucket + RLS.
     3. [`supabase/migrations/20261204000003_create_analysis_jobs_and_profiles.sql`](supabase/migrations/20261204000003_create_analysis_jobs_and_profiles.sql) — `public.analysis_jobs` table, indexes, column-scoped grants, and owner + dataset-ownership RLS.
     4. [`supabase/migrations/20261204000004_create_preprocessing_configs.sql`](supabase/migrations/20261204000004_create_preprocessing_configs.sql) — `public.preprocessing_configs` table, indexes, column-scoped grants, and owner + dataset-ownership RLS.
     5. [`supabase/migrations/20261204000005_create_experiments_and_artifacts.sql`](supabase/migrations/20261204000005_create_experiments_and_artifacts.sql) — `public.experiments` table, indexes, column-scoped grants, owner + project/dataset-ownership RLS, and private `'dataforge-artifacts'` Storage bucket + RLS.
     6. [`supabase/migrations/20261204000006_create_reports.sql`](supabase/migrations/20261204000006_create_reports.sql) — `public.reports` table, indexes, least-privilege grants, and owner + project/dataset/experiment-ownership RLS.

## Running Locally

Start the backend API and the frontend web app in separate terminals from the repository root:

1. **Start the FastAPI backend** (listens on `http://localhost:8000`):
   ```bash
   uv run uvicorn services.api.app.main:app --reload --port 8000
   ```
   Verify the health and Milestone 1–2 routes:
   - `http://localhost:8000/health`
   - `http://localhost:8000/api/v1/health`
   - `http://localhost:8000/api/v1/auth/me` (requires Bearer token)
   - `http://localhost:8000/api/v1/projects` (requires Bearer token)
   - `http://localhost:8000/api/v1/datasets` (requires Bearer token)
   - `http://localhost:8000/api/v1/datasets/{id}/profile` (`POST` 202 / `GET` 200, requires Bearer token)
   - `http://localhost:8000/api/v1/datasets/{id}/eda` (`POST` 202 / `GET` 200, requires Bearer token)
   - `http://localhost:8000/api/v1/datasets/{id}/explanations` (`POST` 200, server-side grounded Gemini/fallback explanation, requires Bearer token)
   - `http://localhost:8000/api/v1/projects/{id}/reports` (`POST` 201 / `GET` 200, requires Bearer token)
   - `http://localhost:8000/api/v1/reports` & `http://localhost:8000/api/v1/reports/{id}/download` (requires Bearer token)
   - `http://localhost:8000/api/v1/datasets/{id}/exports/analysis`, `/api/v1/experiments/{id}/exports/metrics`, `/api/v1/experiments/{id}/exports/model` (requires Bearer token)

2. **Start the Next.js frontend** (listens on `http://localhost:3000`, with `/`, `/auth`, `/projects`, `/datasets`, and `/reports`):
   ```bash
   npm --prefix apps/web run dev
   ```
   *(Or `npm.cmd --prefix apps/web run dev` in Windows PowerShell.)*

## Lint, Typecheck, and Tests

### Backend (`services/`, `ml/`, and `tests/`)
```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy services ml tests
uv run pytest -v
```

To also run the live Supabase integration tests in [`tests/integration/test_rls_live.py`](tests/integration/test_rls_live.py), [`tests/integration/test_datasets_live.py`](tests/integration/test_datasets_live.py), [`tests/integration/test_analysis_live.py`](tests/integration/test_analysis_live.py), [`tests/integration/test_preprocessing_live.py`](tests/integration/test_preprocessing_live.py), [`tests/integration/test_experiments_live.py`](tests/integration/test_experiments_live.py), and [`tests/integration/test_reports_live.py`](tests/integration/test_reports_live.py) (each skips safely when unconfigured or when its migration is not yet applied), set `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `TEST_USER_A_EMAIL`, `TEST_USER_A_PASSWORD`, `TEST_USER_B_EMAIL`, and `TEST_USER_B_PASSWORD` in your environment or root `.env` before running `uv run pytest -v`.

### Frontend (`apps/web/`)
```bash
npm --prefix apps/web run lint
npm --prefix apps/web run typecheck
npm --prefix apps/web test
npm --prefix apps/web run build
```
*(In Windows PowerShell with restricted script policy, substitute `npm.cmd` for `npm`.)*

## Milestone Status

| Milestone | Scope | Status |
|---|---|---|
| Milestone 0 | Repository and engineering foundation | Complete |
| Milestone 1 | Authentication, projects, and database | Complete |
| Milestone 2 | Dataset upload and inspection | Complete |
| Milestone 3 | Profiling and EDA | Complete |
| Milestone 4 | Cleaning and preprocessing | Complete |
| Milestone 5 | Model training and evaluation | Complete |
| Milestone 6 | Gemini explanations and reporting | Complete |
| Milestone 7 | Hardening, deployment, and portfolio release | Planned |
