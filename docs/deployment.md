# Zelphi Deployment & Operations Guide

Zelphi uses a three-part production topology:

1. **Supabase** — PostgreSQL with Row Level Security (RLS), Supabase Auth, and private Storage buckets (`datasets`, `dataforge-artifacts`).
2. **Render (or any Docker host)** — FastAPI backend + in-process background worker (`Dockerfile`, `render.yaml`).
3. **Vercel** — Next.js TypeScript frontend (`apps/web/`, `apps/web/vercel.json`).

> **Security Principle:** Never place `SUPABASE_SERVICE_ROLE_KEY`, `GROQ_API_KEY`, or `DATABASE_URL` in `apps/web/.env*` or Vercel `NEXT_PUBLIC_*` environment variables.

---

## 1. Supabase Setup & SQL Migrations

Apply all 6 versioned SQL migrations in order via `supabase db push` or the Supabase SQL Editor:

1. `supabase/migrations/20261204000001_create_profiles_and_projects.sql`
2. `supabase/migrations/20261204000002_create_datasets_and_storage.sql`
3. `supabase/migrations/20261204000003_create_analysis_jobs_and_profiles.sql`
4. `supabase/migrations/20261204000004_create_preprocessing_configs.sql`
5. `supabase/migrations/20261204000005_create_experiments_and_artifacts.sql`
6. `supabase/migrations/20261204000006_create_reports.sql`
7. `supabase/migrations/20261208000007_harden_storage_and_rls.sql` *(Milestone 8 hardening: run the read-only pre-apply verification query in the file header before applying)*

Verify in Supabase **Authentication → URL Configuration**:
- Set **Site URL** to your verified production Zelphi frontend origin (for example `https://<your-zelphi-domain>.vercel.app`).
- Add **Redirect URLs** for both production and local development:
  - `https://<your-zelphi-domain>.vercel.app/auth/confirm`
  - `https://<your-zelphi-domain>.vercel.app/**`
  - `http://localhost:3000/auth/confirm`
  - `http://127.0.0.1:3000/auth/confirm`
- Update **Authentication → Email Templates → Confirm signup** to use a scanner-safe token-hash link so email link prefetchers cannot consume the single-use OTP before the user clicks:
  `{{ .SiteURL }}/auth/confirm?token_hash={{ .TokenHash }}&type=signup`

---

## 2. Backend Deployment (Render via `Dockerfile` & `render.yaml`)

1. Connect the repository in Render using [`render.yaml`](../render.yaml) (or create a Web Service pointing at [`Dockerfile`](../Dockerfile)).
2. Configure the environment variables marked `sync: false` in Render:
   - `APP_ENV=production` (disables `/docs`, `/redoc`, and `/openapi.json` automatically)
   - `CORS_ORIGINS=https://your-vercel-domain.vercel.app` (comma-separated exact origins, no trailing slashes)
   - `SUPABASE_URL`
   - `SUPABASE_ANON_KEY`
   - `SUPABASE_SERVICE_ROLE_KEY` (server-side only)
   - `AI_PROVIDER=groq` (set `disabled` to force deterministic fallback without external API calls)
   - `GROQ_API_KEY` (optional; deterministic fallback activates if omitted or rate-limited)
   - `GROQ_MODEL=openai/gpt-oss-20b`
   - `GROQ_BASE_URL=https://api.groq.com/openai/v1`
3. Render probes `GET /health` automatically.
4. **Single-instance vs. multi-instance rate limiting & `TRUSTED_PROXY_HOPS`:**
   - The built-in `InMemorySlidingWindowRateLimiter` tracks quotas in process memory and is intended **only for single-instance deployments**.
   - `TRUSTED_PROXY_HOPS` defaults to `0` (safe for direct/unproxied exposure: `X-Forwarded-For` is ignored and `request.client.host` is used). Behind a reverse proxy (e.g., Render, or CDN + Render), set `TRUSTED_PROXY_HOPS` to the exact number of trusted proxies that append to `X-Forwarded-For`. **Do not assume the hop count**—verify it empirically by sending a request with a marker header (e.g. `X-Forwarded-For: 198.51.100.1`) to your deployed service and inspecting how many rightmost hops are appended by your proxy chain.
   - If you horizontally scale the backend across multiple replicas/workers, implement `RateLimitBackend` (`services/api/app/rate_limit.py`) backed by Redis or another shared store and assign it to `app.state.rate_limiter`.
5. **Render Free Tier Notes & Resource Limits (`plan: free`):**
   - [`render.yaml`](../render.yaml) defaults to `plan: free` (**512 MB RAM / 0.1 CPU**, single Uvicorn worker, no persistent disk—all uploaded datasets, `.joblib` models, and PDF reports persist externally in Supabase Storage).
   - **Cold starts & idle spin-down:** Render Free instances spin down after ~15 minutes of inactivity (causing ~30–60s cold starts on the next request) and reset in-memory rate-limit counters or any in-flight `ThreadPoolExecutor` background job if spun down/restarted mid-job.
   - **Memory budget for pandas / scikit-learn:** [`render.yaml`](../render.yaml) configures `MAX_UPLOAD_MB=10`, `MAX_DATASET_ROWS=100000`, `MAX_DATASET_COLUMNS=200`, `MAX_ROWS_FOR_INTERACTIVE_EDA=50000`, and `MAX_TRAINING_ROWS=50000` to keep pandas/scikit-learn workloads within the 512 MB Free-tier memory budget. On Free tier, keep uploaded datasets modest (recommended `<= 10 MB` and `<= 50,000` rows for multi-model `RandomForest` / `HistGradientBoosting` runs); larger datasets are deterministically sampled at `50,000` rows using the configured `RANDOM_SEED`.

---

## 3. Frontend Deployment (Vercel)

1. Import the repository in Vercel and set **Root Directory** to `apps/web`.
2. Vercel reads [`apps/web/vercel.json`](../apps/web/vercel.json) (`framework: "nextjs"`).
3. Configure **only** these public environment variables in Vercel:
   - `NEXT_PUBLIC_SUPABASE_URL`
   - `NEXT_PUBLIC_SUPABASE_ANON_KEY`
   - `NEXT_PUBLIC_SITE_URL=https://<your-zelphi-domain>.vercel.app` *(canonical origin used for `emailRedirectTo`; falls back to `window.location.origin` / `http://localhost:3000` in local dev)*
   - `NEXT_PUBLIC_API_BASE_URL=https://your-render-api.onrender.com`
   - `NEXT_PUBLIC_MAX_UPLOAD_MB=10`
4. Deploy and verify [`apps/web/next.config.mjs`](../apps/web/next.config.mjs) security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`) are present.

---

## 4. Resource Limits & Data Retention Policy

- **Upload bounds:** `MAX_UPLOAD_MB=10`, `MAX_DATASET_ROWS=100000`, `MAX_DATASET_COLUMNS=200`, ZIP uncompressed cap for `.xlsx`, macro (`vbaProject.bin`) rejection, and binary signature checks on `.csv`.
- **Interactive EDA & training scale:** `MAX_ROWS_FOR_INTERACTIVE_EDA=50000` and `MAX_TRAINING_ROWS=50000` (deterministic sampling with `RANDOM_SEED` above threshold).
- **Rate limits (configurable per minute):** `15` uploads, `20` compute jobs (profile/EDA/train), `20` AI explanations, `15` PDF reports per authenticated user; `120` public requests per client IP.
- **Privacy & retention:** Original datasets, model `.joblib` artifacts, and PDF reports live in private Supabase Storage buckets under `{owner_id}/...` RLS folders. Deleting an experiment or report removes its metadata row and best-effort deletes the stored artifact. Groq API calls receive compact computed summaries only (`raw_rows_included: false`), never raw dataset rows.
