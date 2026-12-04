# DataForge — AI Data Analysis & AutoML Platform
## AI IDE / Agent Implementation Design Document

**Document type:** Product requirements + technical implementation specification  
**Product name:** DataForge  
**Version:** 1.0  
**Status:** Ready for implementation  
**Intended audience:** Antigravity, Codex, Claude Code, and human engineering contributors

---

## 1. Agent Operating Instructions

You are the senior full-stack and ML engineering agent responsible for implementing DataForge. Treat this document as the source of truth.

### 1.1 Working rules
1. Implement only the milestone currently requested. Do not scaffold the entire product in one uncontrolled pass.
2. Before editing, inspect the repository and report the current state, relevant files, and proposed changes.
3. Maintain a working application at the end of every milestone.
4. Prefer small, reviewable changes. Do not replace working modules without a clear reason.
5. Never fabricate model metrics, dataset statistics, test results, or successful deployment status.
6. Keep secrets out of source control. Use environment variables and provide `.env.example` with placeholders only.
7. Validate inputs, handle errors explicitly, and log useful diagnostic information without logging secrets or raw sensitive datasets.
8. Add or update automated tests for every meaningful backend, frontend, and ML change.
9. Keep README and technical documentation synchronized with implementation.
10. If a requirement is ambiguous, document the assumption and choose the simplest safe implementation. Ask before making destructive or expensive changes.

### 1.2 Required response after each milestone
Provide:
- What was implemented.
- Files added/changed.
- Commands to run locally.
- Tests executed and their actual results.
- Known limitations and deferred work.
- Confirmation that acceptance criteria were met, with evidence.

### 1.3 Definition of done
A milestone is done only when its acceptance criteria pass, the application starts, relevant tests pass, and the documentation is updated. A feature that only has a UI mockup is not complete.

---

## 2. Product Overview

### 2.1 Product vision
DataForge is a web-first data science workspace that turns uploaded tabular datasets into reproducible, understandable analysis and machine-learning experiments. It guides users from dataset inspection through cleaning, exploratory data analysis (EDA), model training, comparison, interpretation, and export.

DataForge combines deterministic Python data-science operations with Gemini-powered explanations. Gemini explains results and assists users; it must not invent or silently calculate authoritative statistics. Numeric outputs must come from executed Python code.

### 2.2 Problem statement
Students, analysts, and early-career data practitioners often need to move between separate tools for data profiling, EDA, preprocessing, model training, and reporting. DataForge provides a guided workflow in one application, with transparent steps and reproducible results.

### 2.3 Target users
- Students learning data analysis and machine learning.
- Beginner/intermediate data analysts.
- Researchers exploring structured datasets.
- Developers who need a quick baseline model and a readable report.

### 2.4 Product goals
- Make dataset quality and structure easy to understand.
- Automate common EDA tasks while keeping every operation inspectable.
- Train and compare baseline classification and regression models.
- Explain charts and metrics in plain language with Gemini.
- Preserve experiment configurations and results.
- Export a useful report and trained model artifact.

### 2.5 Non-goals for the first release
- No unrestricted Python notebook execution by users.
- No AutoML claim of finding the globally optimal model.
- No deep-learning training platform.
- No distributed training or GPU orchestration.
- No production-grade multi-tenant enterprise governance.
- No automatic upload of user datasets to Gemini. Only explicitly selected, minimized summaries may be sent for explanations.
- No guarantee that generated recommendations are statistically or causally valid.

---

## 3. Scope and Release Strategy

### MVP scope
1. User authentication (optional for local development; required for deployed multi-user use).
2. CSV and XLSX upload with file validation.
3. Dataset preview and schema inference.
4. Data profiling and quality checks.
5. Guided EDA with charts.
6. Target-column selection and task-type selection.
7. Preprocessing pipeline.
8. Baseline classification and regression model training.
9. Model evaluation and comparison.
10. Gemini-generated explanations grounded in computed results.
11. Experiment history.
12. Export analysis report and model artifact.

### Post-MVP candidates
- Scheduled or background jobs for larger datasets.
- Feature importance and SHAP explanations.
- Clustering and anomaly detection.
- Time-series forecasting.
- Dataset versioning and lineage.
- Team workspaces and sharing.
- More file formats and database connectors.

---

## 4. User Journeys

### Journey A — Explore a dataset
1. User opens DataForge and creates a project.
2. User uploads CSV/XLSX.
3. Backend validates file type, size, and content.
4. User sees a preview and inferred column types.
5. Profiling job computes missing values, duplicates, distributions, cardinality, and summary statistics.
6. User explores generated charts and asks Gemini to explain selected results.

### Journey B — Train a model
1. User selects a dataset and target column.
2. User chooses classification or regression, or accepts a suggested task.
3. User chooses a reproducible train/test split and random seed.
4. DataForge builds preprocessing pipelines.
5. User selects baseline algorithms or uses recommended defaults.
6. Training runs in a background job.
7. Metrics, confusion matrix/residual plots, and model comparison appear.
8. User saves the experiment and optionally exports the model.

### Journey C — Generate a report
1. User selects profiling, EDA, and experiment results.
2. DataForge generates a deterministic report from stored results.
3. Gemini may provide a plain-language executive summary grounded in the report payload.
4. User downloads PDF and/or CSV/model artifacts.

---

## 5. Functional Requirements

### FR-01 Project management
- Create, list, rename, and archive projects.
- A project may contain multiple dataset versions and experiments.
- Enforce user ownership for all persisted resources.

### FR-02 Dataset ingestion
- Accept `.csv` and `.xlsx` in MVP.
- Configurable maximum upload size; default 50 MB.
- Validate extension, MIME type, and file signature where practical.
- Reject empty files, malformed files, unsupported formats, and excessive dimensions with actionable messages.
- Never trust the client-provided filename or MIME type.
- Store original file in private object storage; persist metadata separately.
- Do not execute macros or formulas.

### FR-03 Dataset preview and schema
- Preview first 100 rows by default.
- Detect numeric, categorical, boolean, datetime, and text-like columns.
- Preserve original column names while generating safe internal identifiers if needed.
- Show row count, column count, inferred types, and memory estimate.
- Treat inference as a suggestion that users can override.

### FR-04 Data profiling
Compute with Python:
- Missing count and percentage per column.
- Duplicate row count.
- Unique count and cardinality.
- Numeric descriptive statistics and quantiles.
- Categorical frequency summaries.
- Potential constant columns.
- Potential ID columns.
- Basic outlier flags using configurable IQR rule.
- Date range for datetime columns.
All statistics must be computed by backend code, not generated by the LLM.

### FR-05 EDA
Generate appropriate charts based on data type:
- Numeric: histogram, box plot.
- Categorical: top-category bar chart.
- Numeric pairs: correlation heatmap and scatter plot.
- Datetime: time trend where meaningful.
- Target analysis: target distribution and selected feature relationships.
Charts must handle high cardinality and large data safely through sampling/aggregation.

### FR-06 Cleaning and preprocessing
MVP operations:
- Drop selected columns.
- Drop duplicate rows.
- Missing-value handling: drop rows, median/mean for numeric, most-frequent/constant for categorical.
- Categorical encoding: one-hot encoding.
- Numeric scaling: standard scaling or no scaling.
- Optional train-only fitting to avoid leakage.
All transformations must be represented in a reproducible pipeline configuration. Do not mutate the original uploaded file.

### FR-07 ML task setup
- Support binary/multiclass classification and regression.
- User selects target column.
- Provide a task suggestion, but require confirmation.
- Detect likely leakage columns and warn; do not silently remove them.
- Reject invalid targets and explain why.
- Provide class balance and target distribution information.

### FR-08 Model training
Initial algorithms:
**Classification:** DummyClassifier baseline, LogisticRegression, RandomForestClassifier, HistGradientBoostingClassifier.  
**Regression:** DummyRegressor baseline, LinearRegression/Ridge, RandomForestRegressor, HistGradientBoostingRegressor.

- Use scikit-learn Pipelines and ColumnTransformer.
- Use stratified split for classification where appropriate.
- Make random seed configurable; default 42.
- Fit preprocessing only on training data.
- Handle class imbalance transparently; do not automatically oversample in MVP.
- Use safe limits for rows/features and configurable timeouts.
- Run jobs asynchronously for workloads that may take more than a short request.
- Save model, preprocessing pipeline, config, and metrics as one versioned experiment artifact.

### FR-09 Evaluation and comparison
Classification metrics:
- Accuracy, precision, recall, F1 (macro and weighted as appropriate).
- Confusion matrix.
- ROC-AUC only when mathematically applicable and probabilities are available.
- Clearly state averaging method and positive-class convention.

Regression metrics:
- MAE, RMSE, R².
- Residual plot and actual-vs-predicted plot.

- Show baseline comparison.
- Explain that metrics depend on dataset, split, and leakage.
- Never rank models using a metric that is not appropriate to the task.

### FR-10 Gemini explanations
- Use Gemini API through a backend service only.
- API key is server-side.
- Send compact structured summaries, not full datasets by default.
- Prompt must instruct the model to use only supplied computed facts, identify uncertainty, avoid causal claims, and say when information is insufficient.
- Label generated text as AI-assisted.
- Provide a non-AI fallback if Gemini is unavailable.
- Record model name and prompt version for auditability; do not store hidden reasoning.

### FR-11 Reports and exports
- Export profiling/EDA report as PDF.
- Export chart data and metrics as CSV/JSON.
- Export trained model only with a warning that serialized Python models should only be loaded from trusted sources and compatible environments.
- Include dataset identifier, experiment configuration, random seed, package versions, metrics, and timestamp in report.

### FR-12 Experiment history
- Store experiment configuration, status, timestamps, model name, metrics, and artifact location.
- Allow viewing and comparing previous experiments.
- MVP does not require arbitrary experiment editing; rerun with a new configuration.

---

## 6. Non-Functional Requirements

- **Security:** private storage, authorization checks, server-side secrets, file validation, rate limits on expensive operations.
- **Privacy:** dataset content is private by default; no raw data sent to Gemini unless a future explicit consent feature is added.
- **Reliability:** clear error states, job status tracking, retry only safe operations.
- **Performance:** interactive API responses should generally return quickly; long-running profiling/training uses background jobs.
- **Reproducibility:** persist random seed, split strategy, preprocessing configuration, algorithm parameters, and dependency versions.
- **Accessibility:** keyboard-accessible controls, readable contrast, labels, and responsive layouts.
- **Maintainability:** typed API contracts, modular services, linting, tests, and documented environment setup.
- **Observability:** structured logs, job status, duration, and safe error details.

---

## 7. Recommended Technology Stack

| Layer | Technology | Responsibility |
|---|---|---|
| Web frontend | Next.js + TypeScript | Workspace and dashboards |
| UI | Tailwind CSS + shadcn/ui | Responsive components |
| Charts | Plotly.js or Recharts | EDA and metrics |
| Mobile (later MVP extension) | Expo + React Native | Dataset/project companion; upload and result viewing |
| Backend | Python + FastAPI | APIs and orchestration |
| Data processing | Pandas, NumPy | Profiling and transformations |
| ML | scikit-learn | Pipelines, training, evaluation |
| Explainability (stretch) | SHAP | Feature explanations |
| LLM | Gemini API | Natural-language explanations |
| Database/Auth/Storage | Supabase | PostgreSQL, auth, private file storage |
| Background jobs | RQ + Redis, or a simple worker process initially | Profiling/training jobs |
| Deployment | Vercel (web), Render (API/worker) | Hosting |
| Testing | Pytest, Vitest, Playwright | Backend, frontend, end-to-end |
| Tracking | MLflow (optional stretch) | Experiment metadata |

**Important:** Do not introduce Redis/MLflow until the simpler MVP works. Start with a background worker appropriate to the chosen host and scale only when necessary.

---

## 8. High-Level Architecture

```text
[Web: Next.js]                 [Mobile: Expo - later]
       |                                  |
       +--------------- HTTPS ------------+
                         |
                  [FastAPI API]
                         |
          +--------------+---------------+
          |              |               |
     [Auth/ACL]     [Project &       [Gemini
                     Dataset API]     Explain API]
          |              |               |
          |         [Job Queue]      [Gemini API]
          |              |
          |        [Python Worker]
          |              |
          |      +-------+--------+
          |      |       |        |
          |   [Profiling] [EDA] [ML Pipeline]
          |      |       |        |
          +------+-------+--------+
                         |
                 [Supabase]
            PostgreSQL + Storage
```

### Architecture principles
- Frontend never calls Gemini directly.
- Backend owns authorization, validation, and business rules.
- Worker handles CPU-heavy profiling/training.
- Original datasets are immutable.
- Every analysis references a dataset version.
- Every model run is a separate experiment.
- Database stores metadata and result summaries; object storage stores original files and artifacts.
- Large result payloads should be paginated or summarized.

---

## 9. Data Model

Suggested relational entities:

### `profiles`
- `id` UUID, primary key referencing Supabase auth user.
- `display_name` text nullable.
- `created_at` timestamptz.

### `projects`
- `id` UUID primary key.
- `owner_id` UUID foreign key to profiles/auth.users.
- `name` text.
- `description` text nullable.
- `created_at`, `updated_at` timestamptz.
- `archived_at` timestamptz nullable.

### `datasets`
- `id` UUID primary key.
- `project_id` UUID foreign key.
- `owner_id` UUID.
- `name`, `storage_path`, `file_type`.
- `file_size_bytes` bigint.
- `row_count` bigint nullable.
- `column_count` integer nullable.
- `schema_json` jsonb nullable.
- `status` text.
- `created_at` timestamptz.

### `analysis_jobs`
- `id` UUID primary key.
- `dataset_id` UUID foreign key.
- `owner_id` UUID.
- `job_type` text (`profile`, `eda`, `train`, `report`).
- `status` text (`queued`, `running`, `succeeded`, `failed`, `cancelled`).
- `progress` integer default 0.
- `error_code` text nullable.
- `error_message_safe` text nullable.
- `created_at`, `started_at`, `finished_at` timestamptz nullable.

### `experiments`
- `id` UUID primary key.
- `dataset_id` UUID foreign key.
- `owner_id` UUID.
- `task_type` text.
- `target_column` text.
- `config_json` jsonb.
- `metrics_json` jsonb nullable.
- `status` text.
- `artifact_path` text nullable.
- `created_at` timestamptz.

### `reports`
- `id` UUID primary key.
- `project_id` UUID foreign key.
- `dataset_id` UUID foreign key.
- `experiment_id` UUID nullable.
- `owner_id` UUID.
- `report_type` text.
- `storage_path` text.
- `created_at` timestamptz.

### Database rules
- Enable Row Level Security on all user-owned tables.
- Policies must scope reads/writes to authenticated owner.
- Never rely only on frontend filtering for authorization.
- Use private storage buckets and short-lived signed URLs.
- Add indexes for foreign keys, owner IDs, status, and creation timestamps.
- Provide SQL migrations; do not make schema changes only through dashboard clicks.

---

## 10. API Contract (MVP)

All routes are versioned under `/api/v1`.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/projects` | Create project |
| GET | `/projects` | List current user's projects |
| GET | `/projects/{id}` | Project details |
| PATCH | `/projects/{id}` | Rename/update |
| POST | `/projects/{id}/datasets` | Upload dataset |
| GET | `/datasets/{id}` | Dataset metadata |
| GET | `/datasets/{id}/preview` | Paginated preview |
| POST | `/datasets/{id}/profile` | Start profiling job |
| GET | `/jobs/{id}` | Job status/progress |
| GET | `/datasets/{id}/profile` | Retrieve profile result |
| POST | `/datasets/{id}/eda` | Generate EDA summaries/charts |
| POST | `/datasets/{id}/experiments` | Start model training |
| GET | `/experiments/{id}` | Experiment details |
| GET | `/projects/{id}/experiments` | List project experiments |
| POST | `/experiments/compare` | Compare selected experiments |
| POST | `/datasets/{id}/explanations` | Gemini explanation from computed summary |
| POST | `/projects/{id}/reports` | Generate report |
| GET | `/reports/{id}/download` | Secure report download |

### API conventions
- Pydantic request/response schemas.
- Consistent error envelope: `code`, `message`, optional `details`, `request_id`.
- Return `202 Accepted` for queued jobs with a job ID.
- Validate UUIDs and ownership on every resource route.
- Paginate previews and histories.
- Never return storage service credentials or raw stack traces.

---

## 11. ML and Data Science Design

### 11.1 Processing pipeline
1. Load file with explicit parser options and encoding fallback for CSV.
2. Validate dimensions and reject unsupported data.
3. Infer schema and generate profile.
4. Let user confirm target and task.
5. Separate target from features.
6. Split data before fitting any learned preprocessing.
7. Build `ColumnTransformer`:
   - Numeric: impute, optional scale.
   - Categorical: impute, one-hot encode with unknown-category handling.
8. Train baseline and selected models.
9. Evaluate only on held-out test data.
10. Persist configuration, metrics, and artifact.

### 11.2 Leakage prevention
- Fit imputation, scaling, encoding, feature selection, and resampling only on training folds.
- Do not include target-derived columns without explicit warning and user confirmation.
- Avoid random split for time-dependent data; MVP should warn that time-series data needs chronological validation.
- Do not tune on the final test set.
- Keep the test set untouched until final evaluation.

### 11.3 Evaluation and reporting
- Display train/test split and seed.
- Include class distribution and baseline performance.
- Show confusion matrix and per-class metrics for classification.
- Show residual and actual-vs-predicted plots for regression.
- Explain metric limitations and class imbalance.
- Never describe correlation as causation.

---

## 12. UI / UX Requirements

### Main navigation
- Overview
- Projects
- Datasets
- Experiments
- Reports
- Settings

### Core screens
1. **Dashboard:** recent projects, datasets, jobs, and quick-start upload.
2. **Project workspace:** dataset list and project activity.
3. **Dataset overview:** preview, schema, quality summary.
4. **EDA workspace:** chart gallery, filters, selected-column analysis.
5. **Model lab:** target/task setup, split options, algorithm selection.
6. **Experiment results:** metrics, charts, comparison, artifact export.
7. **Report builder:** sections to include and PDF export.

### UX principles
- Clean, data-focused interface; avoid decorative AI-themed clutter.
- Make progress and job states visible.
- Explain what each metric means.
- Show warnings before destructive or potentially misleading operations.
- Provide sample dataset/demo mode so first-time users can explore without uploading data.
- Responsive desktop-first design; mobile web should remain usable.

---

## 13. Security, Privacy, and Safety

- Validate file extension, MIME, content, size, dimensions, and parser behavior.
- Apply per-user quotas and rate limits.
- Use private Supabase storage buckets.
- Use Row Level Security and backend authorization checks.
- Store Gemini and Supabase service secrets only on server.
- Do not expose service-role keys to browser or mobile bundles.
- Do not send raw uploaded data to Gemini by default.
- Escape user-provided text in UI and report generation.
- Avoid arbitrary code execution and user-supplied Python.
- Set timeouts and memory limits for parsing and model training.
- Consider malware scanning for public deployments.
- Provide dataset deletion and associated artifact cleanup.
- Document retention policy and third-party data processing.

---

## 14. Testing and Quality Strategy

### Backend
- Unit tests for profiling, cleaning, preprocessing, metrics, and file validation.
- API tests for ownership, validation, job states, and errors.
- Integration tests with a test database/storage environment.
- Tests for empty, malformed, high-cardinality, imbalanced, and mixed-type datasets.

### ML
- Test deterministic results for fixed seed where supported.
- Test that preprocessing is fitted only inside pipeline/training folds.
- Test classification and regression paths separately.
- Validate metric calculations against known small fixtures.
- Test unseen categories and missing values at inference.

### Frontend
- Component tests for upload, chart states, and job status.
- End-to-end path: create project → upload dataset → profile → EDA → train → view result.
- Test loading, empty, success, and failure states.

### Release gates
- Lint and type checks pass.
- Backend and frontend tests pass.
- No secrets committed.
- RLS policies verified.
- Upload and inference limits configured.
- README setup instructions tested on a clean environment.

---

## 15. Milestone Plan

Each milestone should be implemented, tested, reviewed, and committed before the next begins. The estimates assume one student developer using an AI IDE agent, with focused daily work. Scope must be reduced if the schedule slips.

### Milestone 0 — Repository and engineering foundation
**Estimate:** 2–3 days

**Deliverables**
- Monorepo structure.
- Next.js TypeScript frontend.
- FastAPI backend.
- Python environment and dependency management.
- Formatting/linting/test setup.
- `.env.example`, README, basic CI.
- Health-check endpoint and frontend shell.

**Acceptance criteria**
- Frontend and backend start locally using documented commands.
- `/health` returns a valid response.
- Lint/type checks and starter tests pass.
- No secrets in repository.

### Milestone 1 — Authentication, projects, and database
**Estimate:** 3–4 days

**Deliverables**
- Supabase project configuration.
- SQL migrations for profiles/projects.
- Authentication flow.
- Protected project CRUD APIs and UI.
- RLS policies and authorization tests.

**Acceptance criteria**
- User can sign up/sign in and create/list/update projects.
- User A cannot read or modify User B's project.
- Database setup is reproducible from migrations.

### Milestone 2 — Dataset upload and inspection
**Estimate:** 4–5 days

**Deliverables**
- Private storage bucket.
- CSV/XLSX upload and validation.
- Dataset metadata persistence.
- Preview endpoint and UI.
- Schema inference and type override.
- Upload error states.

**Acceptance criteria**
- Valid CSV/XLSX uploads and previews correctly.
- Invalid, empty, oversized, and malformed files are rejected safely.
- User cannot access another user's dataset.
- Original uploaded file remains unchanged.

### Milestone 3 — Profiling and EDA
**Estimate:** 5–6 days

**Deliverables**
- Profiling service.
- Background job status and progress.
- Missingness, duplicates, descriptive statistics, cardinality, and outlier flags.
- EDA chart API and UI.
- Sampling/aggregation for large charts.

**Acceptance criteria**
- Profile metrics match independently computed test fixtures.
- Charts use actual backend-computed data.
- Jobs expose queued/running/succeeded/failed states.
- Errors are actionable and do not leak stack traces.

### Milestone 4 — Cleaning and preprocessing
**Estimate:** 4–5 days

**Deliverables**
- User-selectable cleaning configuration.
- Reproducible preprocessing pipeline builder.
- Numeric/categorical transformations.
- Preview of transformation effects where practical.
- Configuration persistence.

**Acceptance criteria**
- Original dataset is not mutated.
- Transformations can be reproduced from saved configuration.
- Train/test leakage is prevented by scikit-learn Pipeline/ColumnTransformer.
- Missing and unseen categories are handled.

### Milestone 5 — Model training and evaluation
**Estimate:** 6–7 days

**Deliverables**
- Classification and regression setup.
- Baseline and selected model training.
- Async training jobs.
- Evaluation metrics and plots.
- Experiment history and model artifact storage.
- Model comparison screen.

**Acceptance criteria**
- Both classification and regression work on test fixtures.
- Metrics are calculated from held-out test data.
- Random seed and model configuration are persisted.
- Failed training jobs produce safe, useful errors.
- Model artifacts can be loaded in a controlled test.

### Milestone 6 — Gemini explanations and reporting
**Estimate:** 3–4 days

**Deliverables**
- Server-side Gemini integration.
- Grounded explanation prompts.
- EDA and experiment explanation UI.
- Deterministic report builder.
- PDF and CSV/JSON exports.

**Acceptance criteria**
- Gemini is called only from backend.
- Explanation receives computed summaries, not raw dataset by default.
- Gemini failure does not break core analysis.
- Report figures and metrics match stored results.
- AI-generated narrative is clearly labeled.

### Milestone 7 — Hardening, deployment, and portfolio release
**Estimate:** 5–6 days

**Deliverables**
- End-to-end tests.
- Responsive UI polish.
- Rate limits and upload/training quotas.
- Deployment of web, API, and worker.
- Demo dataset and guided walkthrough.
- README, architecture diagram, screenshots, and demo video.

**Acceptance criteria**
- Clean setup works using README.
- Deployed happy path completes from upload to report.
- Authorization and RLS checks pass.
- Known limitations and resource limits are documented.
- No critical secrets or private test data are exposed.

**Schedule note:** These estimates total approximately 32–40 focused working days. For a 1–2 month window, prioritize Milestones 0–6 and a lean deployment in Milestone 7. Mobile app is a post-MVP extension; the responsive web app is the first release interface.

---

## 16. Suggested Repository Structure

```text
dataforge/
├── apps/
│   └── web/                      # Next.js + TypeScript
├── services/
│   ├── api/                      # FastAPI routes and schemas
│   └── worker/                   # Profiling and training jobs
├── packages/
│   └── shared-types/             # Shared API types, if useful
├── ml/
│   ├── profiling/
│   ├── eda/
│   ├── preprocessing/
│   ├── training/
│   ├── evaluation/
│   └── tests/
├── supabase/
│   ├── migrations/
│   └── seed.sql
├── tests/
│   ├── integration/
│   └── e2e/
├── docs/
│   ├── architecture.md
│   └── decisions/
├── scripts/
├── .env.example
├── .gitignore
└── README.md
```

The agent may adjust this structure if the repository already has a sound convention. Avoid unnecessary abstractions.

---

## 17. Environment Variables

Provide names and descriptions in `.env.example`; never commit real values.

```env
# Frontend
NEXT_PUBLIC_SUPABASE_URL=
NEXT_PUBLIC_SUPABASE_ANON_KEY=
NEXT_PUBLIC_API_BASE_URL=

# Backend
SUPABASE_URL=
SUPABASE_ANON_KEY=
SUPABASE_SERVICE_ROLE_KEY=
GEMINI_API_KEY=
GEMINI_MODEL=
DATABASE_URL=

# Application
MAX_UPLOAD_MB=50
MAX_ROWS_FOR_INTERACTIVE_EDA=200000
RANDOM_SEED=42
ARTIFACT_BUCKET=
```

Use the current supported Gemini model identifier selected during implementation; do not hardcode an obsolete model name. Keep service-role credentials backend-only.

---

## 18. Definition of MVP Success

A user can:
1. Sign in.
2. Create a project.
3. Upload a CSV or XLSX file.
4. Inspect dataset rows and schema.
5. View data-quality profile and EDA charts.
6. Configure a classification or regression task.
7. Train and compare at least two non-dummy models plus a dummy baseline.
8. Inspect relevant evaluation metrics.
9. Ask Gemini to explain computed results.
10. Export a report and revisit experiment history.

The product must demonstrate real data processing and real model execution. Static mock metrics or prewritten AI output do not satisfy the MVP.

---

## 19. First Prompt to Give the AI IDE Agent

Paste this document into the repository as `docs/DATAFORGE_DESIGN.md`, then give the coding agent this prompt:

> Read `docs/DATAFORGE_DESIGN.md` completely and treat it as the product specification. Do not implement the entire project in one pass. First inspect the repository, summarize the architecture and identify any conflicts with the existing code. Then implement **Milestone 0 only**. Create the smallest complete foundation that satisfies Milestone 0 acceptance criteria. Run the relevant tests, lint and type checks. Update the README with exact setup and run commands. At the end, report files changed, commands executed, actual test results, remaining issues, and the proposed plan for Milestone 1. Wait for approval before starting Milestone 1.

For each later milestone, instruct the agent to implement only that milestone and its acceptance criteria.

---

## 20. Product Principles to Preserve

- DataForge is a data science tool first and an AI assistant second.
- Python code is the source of truth for calculations and ML metrics.
- Gemini explains results; it does not fabricate them.
- Reproducibility and transparency matter more than flashy automation.
- Every model result must show how it was produced.
- User data remains private by default.
- A smaller reliable MVP is better than a large collection of unfinished features.
