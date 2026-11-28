# JOBLO: AI Job Searcher & Auto-Apply Platform

JOBLO finds jobs that fit your **verified** profile (India + remote: US, UK, Germany, France), scores each one
transparently, and applies automatically wherever that's permitted, using your original resume or a tailored one
built only from verified facts. It then tracks every application and notifies you. A background scheduler runs the
whole loop. An Angular dashboard at **http://localhost:8000** covers everything.

**Quick start (desktop):** fill `.env` (see [Run it](#run-it-windows--powershell)), then
`docker compose up -d db redis`, `alembic upgrade head`, build the UI once (`cd frontend; npm ci; npx ng build`) and
run `uvicorn app.main:app`. Server and AWS deployment: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Status

| Phase | Scope | State |
|---|---|---|
| 1. Foundation | Auth (JWT), candidate profile, preferences, auto-apply settings, audit log, rate limiting | Done |
| 1+. Original resume | Upload a PDF/DOCX, stored byte-for-byte and used as-is in `SAME_RESUME` mode | Done |
| 2. Resume parsing | PDF/DOCX text extraction, rules + optional OpenAI extraction, grounding check, import as *unverified* items, review flow, Answer Bank | Done |
| 3. Job aggregation | 14 independent connectors, India/remote market filter, cross-source dedup, discovery runs | Done |
| 4. AI matching | Transparent weighted score, verified-skills matching, role cap, embeddings/TF-IDF, optional LLM requirement analysis, filtering & eligibility | Done |
| 5. Settings & automation rules | AUTO/SEMI_AUTO/HYBRID decision engine, HYBRID rules, master switch, low-confidence safety rule, daily + per-company limits (timezone-aware), duplicate prevention, per-source auto-apply, readiness, queue preview | Done |
| 6. Resume intelligence | Job-specific tailored resumes (verified facts only, grounding check), HTML→PDF, versions, preview | Done |
| 7. Auto-apply | Queue runner, Playwright ATS forms (CAPTCHA/login stop), email apply, assisted browser, approvals, questions, evidence, dry-run | Done |
| 8. Tracking & notifications | Manual statuses + history, notes, stats, dashboard, in-app + grouped email notifications, daily summary, high-match alerts, inbox-based status suggestions | Done |
| 9. Dashboard | Angular 19 + Material: 11 pages (dashboard, profile, resumes, answers, preferences, jobs, applications, settings, integrations, notifications, history) | Done |
| Scheduler | Background discovery, auto-apply, inbox scan and daily summary per user (in-process or Celery beat) | Done |
| 10. Deployment | Multi-stage Docker image, compose (api/worker/beat/db/redis), health/readiness, S3 storage, JSON logs, CI, AWS guide | Done |

## Job discovery (Phase 3)

`POST /jobs/discover?wait=true` runs every enabled source **in parallel and independently**. Each connector has
its own timeout, retries and error handling, and its results are stored in their own DB savepoint. One source
failing never stops the others: the run is then reported as `PARTIAL`, with each source's status.

| Source | How | Auto-apply | Setup |
|---|---|---|---|
| Greenhouse, Lever, Ashby, SmartRecruiters, Workable | Documented public job-board APIs, one request per tracked company | Yes (public ATS form) | None. 33 companies are pre-loaded; edit them at `/companies` |
| Company career pages | schema.org `JobPosting` data, **only where robots.txt allows** | Assist | Add with `ats_type=careers_page` |
| Adzuna (India), Jooble | Official search APIs | Assist, or Email when the ad says "send your CV to …" | Free API keys in `.env` + desired titles |
| Remotive, Arbeitnow | Public remote-job feeds (Remotive: at most every 6 h, always links back) | Assist | Desired titles |
| LinkedIn, Naukri, Indeed, Foundit | **Your own job-alert emails**, read via read-only IMAP. These sites are never contacted | Assist only | `PUT /integrations/email` (Gmail: App Password) |

- **Market filter.** A job is kept if it is on-site/hybrid in one of your `markets` (default: India), remote and
  open worldwide/APAC, or remote but limited to one of your `remote_countries` (default: US, UK, Germany, France;
  this also covers "Remote – EMEA/Europe/North America"). Other remote restrictions, such as "Remote – Brazil" or
  "LATAM", and on-site roles abroad are dropped.
- **De-duplication.** The same company, a near-identical title and a compatible location across sources become one
  job; the other copies appear under `also_on`. A copy that can be auto-applied (an ATS form) becomes the main
  entry.
- **Freshness.** A complete board fetch closes jobs that have disappeared from the board.
- **Politeness.** Requests are spaced out, 429/5xx responses are retried with backoff and `Retry-After` is honoured.
  A source that keeps rate-limiting is marked as failing and retried on a later run, never bypassed. Each source
  has a minimum interval between runs.
- **Every job keeps its `original_url`.** `auto_apply_supported=false` marks jobs you apply to yourself.
- Job descriptions are stored as plain text, with scripts and markup stripped, and treated as untrusted data.

Check sources at `GET /sources` (health, configured or not, and why), and browse jobs at `GET /jobs` (filter by
`q`, `company`, `location`, `source`, `remote`, `auto_apply`, `apply_channel`, `posted_after`).

> Discovery is deliberately broad: big boards such as Bosch or ServiceNow add many unrelated roles. The match score
> (Phase 4) ranks them.

## Job matching (Phase 4)

Every discovered job gets a **0–100 match score** right after discovery, along with an explanation you can check
line by line. `GET /jobs` sorts by score; `GET /jobs/{id}` shows the full breakdown.

| Component (default weight) | How it's scored |
|---|---|
| Skills (40) | Your **verified** skills (plus technologies in verified experience/projects) vs the job's required skills (full weight) and nice-to-haves (half). If fewer than 3 skills are listed, the result is pulled toward neutral |
| Experience (20) | Your verified total years vs the stated range, or the range the title implies (intern, senior, staff, …). Over-qualification counts against a match |
| Role & description similarity (20) | 65% title similarity with your desired titles (related role families such as software/backend/SDK count as close) + 35% description similarity (OpenAI embeddings, or local TF-IDF without a key) |
| Location (10) | Preferred city > other city in your market > remote; "remote but US-only" scores 0.85 and notes work authorisation |
| Employment type (5) | In your preferred types or not |
| Salary (5) | Pay vs your floor, same currency only (no FX guessing) |

- **Missing information is not counted.** A component the job doesn't state (e.g. salary) is left out, the other
  weights are re-scaled, and the confidence drops (HIGH/MEDIUM/LOW).
- **Clearly different roles are capped at 45%,** for example "Billing Specialist" when you target "Backend
  Engineer". The explanation says so. Add a title to `desired_titles` if you want those roles.
- **Nothing is invented.** Only verified profile data counts, so unverified resume suggestions are ignored until
  you verify them. With an AI key, the model refines requirements for the most promising jobs (at most
  `AI_JD_ANALYSIS_MAX_PER_RUN` per run, cached per job). It never produces the score, and any skill it names that
  isn't in the posting is dropped. Job text is treated as untrusted data.
- **Filtering** (`job_filtering_enabled`, `minimum_match_score`) only decides which jobs are `MATCHED`, meaning
  eligible for the auto-apply queue. Scores are always shown. Changing the threshold, the toggle or the weights
  updates every job immediately, without re-analysis.
- **Incremental.** A job is re-scored only when your verified profile, preferences, the job, or the scoring rules
  change. Use `POST /jobs/rescore?force=true` to redo everything.

`GET /jobs/stats` gives the dashboard numbers: discovered, matching preferences, above threshold, eligible for
auto-apply, user-assisted.

## Automation rules (Phase 5)

Auto-apply (Phase 7) follows one decision engine, and you can see its decisions **now**. `GET /automation/preview`
is a dry run: for every job, best scores first, it shows what would happen and why. `GET /jobs/{id}` includes the
same `automation` decision.

| Outcome | When |
|---|---|
| `AUTO_APPLY` (today / later) | Passes every rule. "Later" means today's daily or per-company limit is used up |
| `NEEDS_APPROVAL` | `SEMI_AUTO` mode; automatic submission switched off; auto-apply off for that source; LOW-confidence score; a previous attempt failed; or a HYBRID rule triggered |
| `USER_ASSISTED` | The site doesn't allow automated applications (LinkedIn/Naukri/Indeed/Foundit, most aggregator links): open the original link |
| `BLOCKED` | Job closed or dismissed; already applied; below your minimum score (filtering on); duplicate of an earlier or higher-scored application; automation paused; profile not verified; no resume |

- **HYBRID rules** (`hybrid_rules`): auto-apply only at or above `hybrid_auto_apply_min_score`, with confidence at
  least `min_confidence`. You can also always ask for chosen channels (e.g. `EMAIL`) or companies, when required
  skills are missing, or for remote roles limited to another country. Every rule that triggers is listed.
- **Limits:** `daily_application_limit`, plus `per_company_daily_limit` (default 3, `null` = no cap). Days follow
  your `timezone` (default Asia/Kolkata). With the daily limit switched off, a responsible-use ceiling of
  `HARD_DAILY_APPLICATION_CAP` (100/day) still applies.
- **Duplicate prevention:** the same job, or the same company with a near-identical title, is blocked within
  `duplicate_window_days`. That covers earlier applications and copies of a higher-scored job in the same queue.
- **Safety:** `require_approval_low_confidence` (default on) holds back jobs scored on thin information.
  `auto_apply_enabled=false` turns off all automatic submission without changing your other settings.
- **Readiness** (`GET /settings/readiness`) lists blockers (verified profile, resume) and warnings, for example
  that AUTO mode with filtering off would submit any scored job. **Turning filtering on at about 70% is
  recommended.**

## Resume parsing (Phase 2)

1. **Upload** your resume (`POST /resumes`). It stays untouched and can still be sent as-is.
2. **Parse** it (`POST /resumes/{id}/parse`):
   - *Rules* (always, free): name, email, phone, LinkedIn/GitHub/portfolio links, stated years of experience,
     summary and skills (a dictionary of ~150 tech skills plus your Skills section).
   - *AI* (if `OPENAI_API_KEY` is set): adds experience, education, certifications and projects.
   - **Grounding check**: anything the AI returns that isn't in your resume text is dropped and listed in
     `warnings`, for example an employer, school or skill it made up. An unrecognised skill also has to appear in
     your Skills section. Text inside the resume is treated as data, never as instructions.
   - If the AI fails, parsing falls back to the rules. Scanned PDFs (no text layer) report `NO_TEXT`; OCR isn't
     supported yet.
3. **Import** (`POST /resumes/{id}/import`): suggestions are added as `source=RESUME`, `is_verified=false`.
   Existing values are never overwritten. A differing value is reported under `conflicts`. Re-importing never
   creates duplicates.
4. **Review** (`GET /profile/pending-review`, `POST /profile/review`): verify or reject each item, and confirm or
   clear resume-filled fields. Editing an item or field also counts as reviewing it. `POST /profile/verify` works
   only once nothing is pending.

## Answer Bank (Phase 2)

Your verified answers to screening questions (notice period, CTC, work authorisation, relocation, …), stored
encrypted. Auto-apply (Phase 7) fills a question **only** from here or from your verified profile. If there's no
verified answer, the application pauses and asks you, and the answer you give is saved for next time.

- `POST /answers/suggest-from-profile` drafts answers from your own profile values, marked unverified. Confirm
  them with `PATCH /answers/{id}`.
- `GET /answers/lookup?question=…` shows what automation would answer: the best verified match, or `null`.

## Auto-apply (Phase 7)

`POST /applications/run` turns today's plan (the same one `GET /automation/preview` shows) into applications and
works through the ready ones, at most `APPLY_MAX_PER_RUN` per run.

**Safety first: `dry_run_mode` is ON by default.** Forms are filled and screenshotted (`GET
/applications/{id}/evidence`) but nothing is submitted. Review a few, then `PATCH /settings {"dry_run_mode": false}`
to go live.

| What happens | Resulting status |
|---|---|
| Form submitted and the site shows a confirmation | `APPLIED` (`confirmation_type=PAGE`) |
| Application email accepted by your mail server | `APPLIED` (`EMAIL_SENT`: sent, not "confirmed by the employer") |
| Submitted, but no confirmation seen | `NEEDS_REVIEW` (counted, never retried automatically) |
| A required question has no verified answer | `NEEDS_INPUT`. Answer via `POST …/answers`; it's saved to your Answer Bank |
| CAPTCHA, login wall, or no form | `ASSISTED`: automation stops and hands over to you |
| Validation/browser error | `APPLICATION_FAILED` (approve to retry) |
| Your rules require approval | `PENDING_APPROVAL` (`…/approve` or `…/reject`) |

- **Form values come only from your verified profile and verified Answer Bank.** Demographic questions are never
  answered for you, and consent checkboxes are ticked only if you approved that exact wording before. Your
  original resume is uploaded byte-for-byte; the SHA-256 is recorded on the application.
- **CAPTCHAs are never bypassed.** In a live check (read-only) of real application pages, **every Greenhouse,
  Lever, Ashby and Workable form sampled had a CAPTCHA**, and SmartRecruiters needs a sign-in. So most ATS jobs end
  up `ASSISTED`. For those, `POST /applications/{id}/assist-browser` opens a **visible, pre-filled browser window**
  on your machine. You solve the CAPTCHA, complete anything left, and click submit yourself. The engine watches for
  the confirmation and records it as `APPLIED` (mode `ASSISTED`), with a screenshot. This needs the API running on
  your desktop (`APPLY_ALLOW_ASSISTED_BROWSER`).
- **Email applications** ("send your CV to …") go out from your own account once you add SMTP settings and
  `send_enabled=true` to `PUT /integrations/email` (Gmail: smtp.gmail.com:465 + App Password). The email uses only
  verified facts, with the original resume attached.
- **User-assisted jobs** (LinkedIn/Naukri/Indeed/Foundit, most aggregator links): `POST /jobs/{id}/apply` creates
  an `ASSISTED` application. `GET …/kit` gives copy-ready details and answers, and `POST …/mark-submitted`
  records it as `MANUAL`, kept separate from system-confirmed submissions.
- **Resume mode:** `SAME_RESUME` sends your original file exactly as uploaded. `JOB_SPECIFIC_RESUME` sends a
  tailored PDF (see below). If tailoring isn't possible, it falls back to the original and the application says so.

## Tailored resumes (Phase 6)

`POST /jobs/{id}/tailored-resume` (also done automatically in `JOB_SPECIFIC_RESUME` mode) builds a one-job resume
**only from your verified profile**:

- Skills the job asks for move to the top. Experience bullets and projects that mention the job's requirements come
  first, and the summary leads with the matching skills. Nothing is reworded into new claims.
- A **grounding check** (`assert_grounded`) rejects the result if any skill, employer, title or school isn't in your
  verified profile, so a fabricated line can never ship.
- Rendered as HTML (`GET /resumes/generated/{id}/preview`) and printed to PDF with headless Chromium
  (`…/download`, with an integrity hash). Versions are kept. The same profile and job reuse the existing version.

## Background automation (scheduler)

With the API running (`SCHEDULER_MODE=inprocess`, the default) or Celery beat + worker (`SCHEDULER_MODE=celery`,
used in Docker), every active user gets:

| Task | When | What |
|---|---|---|
| `discovery` | every `search_interval_minutes` (your setting, default 120) | Fetch all enabled sources, dedupe, score |
| `apply` | every `APPLY_RUN_INTERVAL_MINUTES` (60) | Run the decision engine and submit what's allowed (dry run until you switch it off) |
| `inbox` | every `INBOX_SCAN_INTERVAL_MINUTES` (360), if an inbox is connected | Suggest status updates from employer replies |
| `daily_summary` | once a day after `DAILY_SUMMARY_HOUR` (8, your timezone) | One summary notification/email |

`GET /automation/schedule` shows the last and next run of each task. `POST /automation/schedule/{task}/run-now`
runs one immediately. Database claims make each task run once, even with several workers. Pausing automation
stops discovery and apply runs.

## Dashboard (Phase 9)

The Angular app (`frontend/`) is built into `frontend/dist` and served by the API at `/`. It provides sign-in and
registration, a dashboard with readiness checks and today's usage, profile editing and verification, resume
upload/parse/import/review, the Answer Bank, preferences, a job list with score breakdowns and automation decisions,
applications with approve/answer/assist/kit actions and history, every setting, integrations (inbox, sources,
companies), notifications and the audit history. For live-reload development: `cd frontend; npx ng serve`
(port 4200, `/api` is proxied to 8000).

## Tracking & notifications (Phase 8)

- **Statuses after submission:** `PATCH /applications/{id}/status` sets SHORTLISTED, INTERVIEW_SCHEDULED (with
  `interview_at`), REJECTED or OFFER_RECEIVED, with an optional note. `GET …/history` shows the timeline, and who
  made each change (you or the system).
- **Dashboard** (`GET /dashboard`): jobs discovered, jobs matching your preferences, jobs above threshold,
  applications submitted, pending, failures, interviews, offers, plus today's usage and unread notifications.
  `GET /applications/stats` adds a per-status breakdown, confirmed-by-system vs reported-by-you, sources and
  response rate.
- **Notifications** are always in-app, and also emailed as **one grouped message per batch** (after a discovery
  run, an auto-apply run, an inbox scan or the daily summary). They cover high-match jobs, applications
  submitted or failed, actions waiting on you (approval, answers, CAPTCHA/assisted, review), interviews and status
  suggestions. Emails go only to your account email. They are sent through a system mailer (`NOTIFY_SMTP_*`) if
  configured, otherwise through your own email integration when `send_enabled` is on. Choose which types are
  emailed in `notification_settings`.
- **Daily summary:** `POST /notifications/daily-summary` creates it at most once per day (your timezone). The
  scheduler sends it automatically each morning.
- **Inbox tracking (read-only):** `POST /applications/inbox-scan` reads recent emails and matches company replies
  to your applications. It *suggests* a status (rejection, shortlist, interview, offer, or a receipt confirming a
  NEEDS_REVIEW submission) and never changes anything until you accept. An email is attributed only when it names
  the role or you have exactly one open application at that company. Email content is untrusted:
  pattern-matched, never followed.

## Run it (Windows / PowerShell)

1. Create your `.env`:
   ```powershell
   Copy-Item .env.example .env
   ```
   Generate the two secrets and paste them into `JWT_SECRET_KEY` and `FIELD_ENCRYPTION_KEY`:
   ```powershell
   .venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```
   ```powershell
   .venv\Scripts\python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
   Back up `FIELD_ENCRYPTION_KEY`. Without it, stored resumes and phone numbers can't be decrypted.

2. Start Docker Desktop, then PostgreSQL (with pgvector) and Redis:
   ```powershell
   docker compose up -d db redis
   ```
3. Install dependencies (skip if `.venv` already exists), the browser used for forms and PDFs, and build the
   dashboard:
   ```powershell
   python -m venv .venv; .venv\Scripts\python -m pip install -r requirements-dev.txt
   ```
   ```powershell
   .venv\Scripts\python -m playwright install chromium
   ```
   ```powershell
   cd frontend; npm ci; npx ng build; cd ..
   ```
4. Create the tables:
   ```powershell
   .venv\Scripts\alembic upgrade head
   ```
5. Run the API:
   ```powershell
   .venv\Scripts\uvicorn app.main:app --reload
   ```
   Dashboard: http://localhost:8000. Swagger UI: http://localhost:8000/docs (click **Authorize** and sign in). The
   background scheduler starts with the API.

Alternatively, run the whole stack in Docker (`docker compose up -d --build`: api, Celery worker + beat, db,
redis). The container runs migrations on start. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

### Tests
```powershell
.venv\Scripts\python -m pytest -q
```
Tests use in-memory SQLite and a temporary storage folder. No external services are called (the AI provider is
faked). To run the same suite on PostgreSQL, create a `jobsearcher_test` database and set `TEST_DATABASE_URL`:
```powershell
$env:TEST_DATABASE_URL = "postgresql+asyncpg://jobsearcher:<password>@localhost:5432/jobsearcher_test"; .venv\Scripts\python -m pytest -q
```

### Postman
Import `postman/JobSearcher.postman_collection.json` and run the folders top to bottom. **Login** saves the tokens
automatically. For the resume upload requests, pick your file in the request's *Body → form-data → file* field.

## API (prefix `/api/v1`)

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/register`, `POST /auth/login`, `POST /auth/token` (Swagger form), `POST /auth/refresh` |
| User | `GET /users/me` |
| Profile | `GET/PATCH /profile`, `GET /profile/verification`, `POST /profile/verify` |
| Profile items | `GET/POST /profile/{skills,education,experience,certifications,projects}`, `PATCH/DELETE …/{id}` |
| Preferences | `GET/PATCH /preferences` (titles, locations, markets `IN`/`REMOTE`, salary, exclusions) |
| Settings | `GET/PATCH /settings`, `POST /settings/automation/pause`, `POST /settings/automation/resume`, `POST /settings/reset` |
| Resumes | `POST /resumes`, `GET /resumes`, `GET/PATCH/DELETE /resumes/{id}`, `GET /resumes/{id}/download`, `PUT /resumes/{id}/file` |
| Parsing | `POST/GET /resumes/{id}/parse`, `POST /resumes/{id}/import` |
| Review | `GET /profile/pending-review`, `POST /profile/review` |
| Answer Bank | `GET/POST /answers`, `PATCH/DELETE /answers/{id}`, `GET /answers/lookup`, `POST /answers/suggest-from-profile` |
| Sources | `GET /sources`, `PATCH /sources/{key}` |
| Companies | `GET/POST /companies`, `PATCH/DELETE /companies/{id}`, `POST /companies/seed`, `POST /companies/detect` |
| Email alerts | `GET/PUT/DELETE /integrations/email`, `POST /integrations/email/test` |
| Jobs | `POST /jobs/discover`, `GET /jobs/runs`, `GET /jobs/runs/{id}`, `GET /jobs`, `GET /jobs/{id}`, `PATCH /jobs/{id}/status` |
| Matching | `GET /jobs/stats`, `POST /jobs/rescore`, `POST /jobs/{id}/rescore`; `GET /jobs?sort=score&min_score=&eligible=` |
| Applications | `POST /applications/run`, `GET /applications`, `GET /applications/{id}`, `GET …/evidence`, `POST …/approve`, `POST …/reject`, `POST …/answers`, `POST …/assist-browser`, `GET …/kit`, `POST …/mark-submitted`, `POST /jobs/{id}/apply` |
| Tracking | `GET /dashboard`, `GET /applications/stats`, `PATCH /applications/{id}/status`, `GET …/history`, `PUT …/notes`, `POST /applications/inbox-scan`, `POST …/suggestion/accept|dismiss` |
| Notifications | `GET /notifications`, `GET /notifications/unread-count`, `POST /notifications/{id}/read`, `POST /notifications/read-all`, `POST /notifications/daily-summary`, `POST /notifications/dispatch`, `POST /notifications/test-email` |
| Tailored resumes | `POST /jobs/{id}/tailored-resume`, `GET /resumes/generated`, `GET /resumes/generated/{id}/preview`, `GET …/download` |
| Scheduler | `GET /automation/schedule`, `POST /automation/schedule/{task}/run-now` (`discovery`, `apply`, `inbox`, `daily_summary`) |
| Health | `GET /health` (liveness), `GET /health/ready` (database check, 503 when down) |
| Automation | `GET /automation/preview`, `GET /settings/readiness`, `GET /settings/usage`, `GET /settings/history`; `PATCH /sources/{key}` (`auto_apply_enabled`) |

### Original resume, used as-is
- Upload PDF or DOCX (max 5 MB). The file's real content is checked, not just its extension.
- The file is encrypted on disk but **never altered**: downloads return the exact uploaded bytes, and the
  `sha256` field and `X-Content-SHA256` header prove it.
- Your first upload becomes the **primary** resume. With `resume_mode = SAME_RESUME`, that exact file goes with every
  application. You can switch primary, relabel, replace the file, or delete it.
- Uploading the same file twice is rejected (409).

### Verification rules
- Anything you type in is treated as verified. Facts extracted from a resume (Phase 2) start **unverified**.
- `POST /profile/verify` only succeeds when the required fields (name, email, phone, location, experience, at least
  one skill) are present and nothing is left unverified. Automation will only use a verified profile.
- Marking an item unverified again, or clearing a required field, removes the profile's verified status.

### Initial settings (stored per user, all editable)
| Setting | Initial value |
|---|---|
| `job_filtering_enabled` | `false` |
| `minimum_match_score` | `60` |
| `daily_limit_enabled` / `daily_application_limit` | `true` / `15` |
| `approval_mode` | `AUTO` (`SEMI_AUTO`, `HYBRID` + `hybrid_auto_apply_min_score` = 80) |
| `duplicate_prevention` / `duplicate_window_days` | `true` / `90` |
| `resume_mode` | `JOB_SPECIFIC_RESUME` (or `SAME_RESUME`) |
| `automation_paused` | `false` |
| `search_interval_minutes` | `120` |
| `match_weights` | skills 40, experience 20, semantic 20, location 10, employment type 5, salary 5 |

## Data model (Phases 1–3)

```mermaid
erDiagram
    users ||--|| candidate_profiles : has
    users ||--|| job_preferences : has
    users ||--|| user_job_settings : has
    users ||--o{ resumes : uploads
    users ||--o{ audit_logs : "acts in"
    users ||--o{ answer_bank : answers
    users ||--o{ tracked_companies : tracks
    users ||--o{ user_source_configs : configures
    users ||--o| email_integrations : connects
    users ||--o{ discovery_runs : runs
    users ||--o{ job_matches : discovers
    jobs ||--o{ job_matches : "linked to"
    jobs ||--o{ job_skills : requires
    jobs ||--o{ jobs : "duplicate of"
    resumes ||--o{ candidate_skills : "suggested"
    candidate_profiles ||--o{ candidate_skills : lists
    candidate_profiles ||--o{ education : lists
    candidate_profiles ||--o{ experience : lists
    candidate_profiles ||--o{ certifications : lists
    candidate_profiles ||--o{ projects : lists
```

Every profile item carries `source` (`MANUAL`/`RESUME`), `is_verified` and `source_resume_id`. Phone numbers, extracted resume text/data and Answer Bank answers are encrypted at rest.

## Layout

```
app/
  core/          config, security (Argon2 + JWT), crypto (Fernet), dependencies, rate limiting, audit
  database/      Base + mixins, async session, models/, repositories/
  ai_engine/     LLM provider interface (OpenAI), resume analyzer, JD analyzer, embeddings, job matcher
  job_sources/   one connector per platform + HTTP client (retries/backoff), market filter, registry
  jobs/          discovery runner, dedup, matching, jobs API
  automation/    decision engine, limits, queue preview, schedule API
  apply_engine/  runner, Playwright form engine, answer resolver, email apply
  applications/ tracking/ notifications/   application lifecycle, inbox suggestions, notifications
  resumes/       upload/storage (local or S3, encrypted), parsing, tailoring + PDF
  scheduler/     per-user background tasks;  tasks/  Celery app (worker + beat)
  auth/ users/ profiles/ settings/ answers/   routers, schemas, services
frontend/        Angular 19 + Material dashboard
alembic/         migrations (initial schema also enables pgvector)
tests/           pytest suite (no real sites, emails or applications)
docs/            DEPLOYMENT.md (desktop, Docker, AWS)
postman/         Postman collection
```
