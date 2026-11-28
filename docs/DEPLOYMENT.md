# Deploying JOBLO

There are three ways to run JOBLO. Pick the one that fits.

| Mode | Best for | Background automation | Assisted browser window |
|---|---|---|---|
| **Desktop** (API from `.venv`, DB+Redis in Docker) | Personal use on your own PC | Built-in scheduler (`SCHEDULER_MODE=inprocess`) | ✅ opens on your screen |
| **Docker Compose** (full stack) | A home server / single VM | Celery worker + beat (`SCHEDULER_MODE=celery`) | ❌ (use the apply-yourself kit) |
| **AWS** (ECS Fargate + RDS + ElastiCache + S3) | Always-on, multi-user | Celery worker + beat services | ❌ |

---

## 1. Desktop (recommended for one person)

```powershell
Copy-Item .env.example .env        # then fill JWT_SECRET_KEY and FIELD_ENCRYPTION_KEY (see README)
docker compose up -d db redis
python -m venv .venv; .venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m playwright install chromium
.venv\Scripts\alembic upgrade head
cd frontend; npm ci; npx ng build; cd ..
.venv\Scripts\uvicorn app.main:app --port 8000
```

Open **http://localhost:8000**. The dashboard, the API (`/api/v1`) and the docs (`/docs`) are all served by that
one process. The built-in scheduler runs discovery, auto-apply, inbox checks and the daily summary for every
active user.

Frontend development with live reload: `cd frontend; npx ng serve`, then open http://localhost:4200. Requests to
`/api` are proxied to port 8000.

## 2. Docker Compose (full stack)

```powershell
docker compose up -d --build
```

| Service | What it does |
|---|---|
| `db` | PostgreSQL 16 + pgvector (data in the `pgdata` volume) |
| `redis` | Celery broker, rate-limit store and scheduler lock |
| `api` | Applies migrations, then serves the dashboard and API on :8000 (health: `/health`, readiness: `/health/ready`) |
| `worker` | Celery worker running discovery, auto-apply (headless Chromium), inbox scans and summaries. Concurrency 1, so browser work is serialised |
| `beat` | Triggers one scheduler tick per minute. A Redis lock plus database claims prevent duplicate runs |

Files (resumes, tailored resumes, evidence) live in the `app_storage` volume, encrypted with
`FIELD_ENCRYPTION_KEY`. **Back up both the volume and the key.**

## 3. AWS (production, multi-user)

```
            ┌──────────── ALB (HTTPS, ACM certificate) ────────────┐
Internet ──▶│  /*  →  ECS service "api" (2 tasks, port 8000)       │
            └───────────────────────────────────────────────────────┘
ECS service "worker" (1 task, celery worker)   ECS service "beat" (exactly 1 task)
        │                 │                 │
   RDS PostgreSQL 16   ElastiCache Redis   S3 bucket (resumes/evidence, SSE + client-side encryption)
   (pgvector enabled)                       Secrets Manager → env vars    CloudWatch Logs (LOG_FORMAT=json)
```

1. **Image:** build this Dockerfile and push it to ECR. All three services use the same image; `worker` and
   `beat` override the command, as in `docker-compose.yml`.
2. **Database:** RDS for PostgreSQL 16, then run `CREATE EXTENSION vector;` once (RDS supports pgvector). Set
   `DATABASE_URL=postgresql+asyncpg://…`. Migrations run when the `api` task starts.
3. **Redis:** ElastiCache with TLS (`rediss://…`). Set `REDIS_URL` and `RATE_LIMIT_STORAGE_URI`.
4. **Storage:** `STORAGE_BACKEND=s3`, `S3_BUCKET`, `S3_PREFIX`, `S3_REGION`. Give the task role
   `s3:GetObject/PutObject/DeleteObject` on that prefix only. Objects are encrypted client-side before upload and
   also use SSE-S3.
5. **Secrets:** put `JWT_SECRET_KEY`, `FIELD_ENCRYPTION_KEY`, `OPENAI_API_KEY`, `ADZUNA_*`, `JOOBLE_API_KEY` and
   `NOTIFY_SMTP_*` in Secrets Manager and inject them as environment variables. Never bake them into the image.
6. **Settings:** `APP_ENV=production`, `SCHEDULER_MODE=celery`, `APPLY_ALLOW_ASSISTED_BROWSER=false`,
   `LOG_FORMAT=json`, `CORS_ORIGINS=["https://your-domain"]`.
7. **Scaling:** run `api` with 2 or more tasks behind the ALB. Keep `beat` at **exactly one** task. Scale
   `worker` carefully: each worker drives a browser, and per-user claims prevent double work.
8. **Health:** use the ALB target health check on `/health`, and alarm on `/health/ready` returning 503.

## Environment reference

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL`, `REDIS_URL` | local | Connections |
| `JWT_SECRET_KEY`, `FIELD_ENCRYPTION_KEY` | required | Auth signing / encryption of PII and files |
| `SCHEDULER_MODE` | `inprocess` | `inprocess` / `celery` / `off` |
| `APPLY_RUN_INTERVAL_MINUTES`, `INBOX_SCAN_INTERVAL_MINUTES`, `DAILY_SUMMARY_HOUR` | 60 / 360 / 8 | Background cadence (discovery uses each user's `search_interval_minutes`) |
| `STORAGE_BACKEND`, `STORAGE_DIR`, `S3_*` | `local` | File storage |
| `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_EMBEDDING_MODEL` | unset | Optional AI (rules + TF-IDF without it) |
| `ADZUNA_APP_ID/KEY`, `JOOBLE_API_KEY` | unset | Optional job APIs |
| `NOTIFY_SMTP_*` | unset | System mailer for notifications (otherwise each user's own SMTP) |
| `HARD_DAILY_APPLICATION_CAP` | 100 | Responsible-use ceiling per user per day |
| `APPLY_ALLOW_ASSISTED_BROWSER` | true | Set false on servers without a screen |
| `LOG_FORMAT` | `text` | `json` for log collectors |
| `FRONTEND_DIST` | `frontend/dist/frontend/browser` | Built dashboard served at `/` |

## Operations checklist

- Back up the database (RDS snapshots / `pg_dump`) **and** `FIELD_ENCRYPTION_KEY`. Without the key, stored files
  and encrypted fields can't be read.
- Rotate `JWT_SECRET_KEY` to sign everyone out. Rotating `FIELD_ENCRYPTION_KEY` requires re-encrypting the data.
- New users start in **dry-run mode with filtering off**: review a few dry runs before going live.
