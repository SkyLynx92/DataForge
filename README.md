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
│   └── migrations/               # SQL schema and RLS migrations (Milestone 1+)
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

## Running Locally

Start the backend API and the frontend web app in separate terminals from the repository root:

1. **Start the FastAPI backend** (listens on `http://localhost:8000`):
   ```bash
   uv run uvicorn services.api.app.main:app --reload --port 8000
   ```
   Verify the health endpoints:
   - `http://localhost:8000/health`
   - `http://localhost:8000/api/v1/health`

2. **Start the Next.js frontend** (listens on `http://localhost:3000`):
   ```bash
   npm --prefix apps/web run dev
   ```
   *(Or `npm.cmd --prefix apps/web run dev` in Windows PowerShell.)*

## Lint, Typecheck, and Tests

### Backend (`services/` and `ml/`)
```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy services ml
uv run pytest -v
```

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
| Milestone 1 | Authentication, projects, and database | Planned |
| Milestone 2 | Dataset upload and inspection | Planned |
| Milestone 3 | Profiling and EDA | Planned |
| Milestone 4 | Cleaning and preprocessing | Planned |
| Milestone 5 | Model training and evaluation | Planned |
| Milestone 6 | Gemini explanations and reporting | Planned |
| Milestone 7 | Hardening, deployment, and portfolio release | Planned |
