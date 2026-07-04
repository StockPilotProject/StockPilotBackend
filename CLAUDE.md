# CLAUDE.md

Guidance for Claude Code (or any agent) working in this repository.

## 1. Vision & Goal

StockPilot monitors the financial analysts a user follows (YouTube today;
Twitter/X and Instagram planned) and evaluates the user's own portfolio
against what those analysts are actually saying — grounded in live market
data, not just LLM opinion.

**Core principle: we evaluate, we don't recommend.** No buy/sell/hold
verdicts anywhere in the product. Evaluations present data, signals, and
both sides of a case; the user decides. This is a deliberate, repeated
product decision — do not reintroduce a "stance" or recommendation field.

**Long-term vision** (see [DESIGN.md](DESIGN.md) for full detail): a
learning system that closes the loop — observes analyst claims, records
what actually happened, and uses the gap between claim and outcome to stay
calibrated and cautious rather than confidently wrong. Five knowledge
pillars (Strategy Library, Fact Ledger, Outcome Ledger, Pattern
Observations, Derived Narrative) build toward this; only the Fact Ledger
and Strategy Library are live today.

### Features currently available
- **Portfolio tracking** — manual holdings or synced via Robinhood (official
  Trading MCP, OAuth, ephemeral token, read-only, nothing stored)
- **Analyst following** — add YouTube channels; daily auto-sync + on-demand,
  extracts claims (fact ledger) and trading strategies/frameworks per analyst
- **Intent-routed chat** — one router classifies each message into 7 intents:
  `portfolio_summary`, `chart`, `evaluate`, `research`, `answer`, `analyst`,
  `other`. See README.md for the full table.
- **Evaluation agent** — bounded tool-calling loop (market data, candles,
  ratings, transcripts, patterns, analyst facts) → synthesis → grounded,
  balanced evaluation with structured detail for the "Full analysis" view
- **Research mode** — same market-context treatment for stocks *not* in the
  user's portfolio, still no verdict
- **Analyst digest** — "what did my analysts say" renders structured data
  (grouped by analyst: stock calls + strategies) directly from the DB —
  deliberately *not* routed through the LLM, to avoid prose-ifying data that
  is already structured (see `app/api/data.py::analyst_digest`)
- **Stock search/autocomplete** — ticker or company-name search (Yahoo
  search via yfinance) with validation before a holding is saved
- **Onboarding tour** — first-login spotlight walkthrough (Portfolio →
  Analysts), skippable, once per user
- **Auth** — Google OAuth + email/password, both via Supabase Auth

## 2. Testing & Repository Workflow

**Always test before raising a PR / before considering work done.**
- Backend: `python3 -c "import ast; ast.parse(open('app/path/to/file.py').read())"`
  as a minimum syntax check; prefer actually hitting the endpoint via curl
  against a running `uvicorn` process when the change touches request/response
  shape.
- Request/response-shape or UI-observable changes: the frontend now lives in
  a separate repo ([StockPilotFrontend](https://github.com/MaheshParamati/StockPilotFrontend)),
  cloned alongside this one for local dev — start both servers and exercise
  the actual flow with the `preview_*` browser tools, not raw `curl`, when a
  change is user-visible.
- Never claim "done" based on a green build alone if the change is
  user-visible; show it working.

**Repository**
- This repo (backend, FastAPI): `MaheshParamati/StockPilotBackend`
- Frontend (React+Vite+Tailwind), separate repo: `MaheshParamati/StockPilotFrontend`
  — split out from the original monorepo; frontend/backend are deployed
  separately (Cloud Run + Firebase Hosting/Cloud Run), talk over HTTP with
  CORS (`CORS_ORIGINS` env var here, `VITE_API_URL` there)
- **Local layout**: both repos are cloned as sibling folders under a shared
  parent directory, e.g. `~/StockChat/StockChatBackend` (this repo) and
  `~/StockChat/StockPilotFrontend` — the parent folder name doesn't matter,
  but if a task needs both running, check for the sibling folder one level up
  rather than assuming a monorepo `frontend/` subdirectory (that no longer
  exists here).
- Single `main` branch per repo, no branch-per-feature workflow currently —
  commits go straight to `main` after the user approves
- Commit messages: no `Co-Authored-By` trailer (explicit user preference)

## 3. Supabase & Google API

**Supabase** — Postgres + Auth, used for:
- **Auth only** on the frontend (Google OAuth + email/password via
  Supabase Auth / GoTrue). The frontend never queries data tables directly.
- **All data operations** happen through the FastAPI backend using the
  **service-role client** (`app/supa.py`), which bypasses Row Level
  Security — every backend function in `app/store.py` MUST take a verified
  `user_id` (from `app/auth.py`, which validates the Supabase JWT) and scope
  every query to it manually. RLS is a defense-in-depth backstop, not the
  primary access control here.
- Schema lives in `supabase/schema.sql`; incremental changes in
  `supabase/migrations/`, applied manually in the Supabase SQL editor (no
  migration runner configured yet).
- Email/password: passwords go directly to Supabase Auth over TLS and are
  bcrypt-hashed server-side — the backend and this codebase never see or
  store a plaintext or reversible password.

**Google**
- **Google OAuth** (via Supabase's Google provider) for sign-in.
- **Gemini API** (`GOOGLE_API_KEY` in `.env`) is the LLM provider for the
  router, evaluation/synthesis agents, and answer agent — see
  `app/config.py`. Provider is swappable (Claude/OpenAI hooks exist) but
  Gemini is what's configured today.
- **YouTube Data API v3** (`YOUTUBE_API_KEY`) for analyst channel sync.

Never commit `.env` / `.env.local` (already gitignored). Reference
`.env.example` for the full variable list.

## 4. Files to exclude from commits / PRs

- **`.DS_Store`** (macOS Finder metadata) — never commit, anywhere in the
  tree. Gitignored as `.DS_Store` and `**/.DS_Store`; if one is ever staged
  by accident (e.g. via `git add -A`), unstage it before committing.
- `.env`, `.env.local` — secrets.
- `__pycache__/`, `*.pyc`, `.venv/`, `*.db`, `.pytest_cache/`,
  `*.egg-info/` — build artifacts / local state.
- `.claude/settings.local.json` — per-machine Claude Code settings.
- When staging changes, prefer naming files explicitly over `git add -A` /
  `git add .` to avoid sweeping in stray local files.

## Related docs
- [README.md](README.md) — architecture diagram, intent router table, DB
  schema, setup instructions
- [DESIGN.md](DESIGN.md) — product vision, five knowledge pillars, build order
- [PRODUCT.md](PRODUCT.md) — register, users, brand personality, design
  principles (feeds the `impeccable` design skill)
- [ARCHITECTURE.md](ARCHITECTURE.md) — key components and technical
  decisions, kept up to date across sessions for context continuity

## 5. Cross-repo documentation (StockPilotDocs)

A separate sibling repo, `StockPilotDocs` (`~/StockChat/StockPilotDocs`),
holds two living docs shared across backend + frontend:
- **`API.md`** — every backend endpoint with sample request/response, plus
  the full table of local-dev and deployed URLs for both frontend and backend.
- **`KNOWLEDGE_GRAPH.md`** — tech stack, deployed GCP instances (project,
  region, service URLs, secrets, scheduler jobs), and a reverse-chronological
  decision log.

**Update these whenever a change in this repo touches:**
- An API endpoint's route, request shape, response shape, or auth
  requirement → update `API.md`.
- A local-dev or deployed URL (new Cloud Run service, redeploy under a new
  URL, port change, etc.) → update the URL table in `API.md`.
- The tech stack (new dependency that changes how a core piece works, LLM
  provider swap, new infra component) → update `KNOWLEDGE_GRAPH.md`.
- A deployed instance (new Cloud Run service, Secret Manager entry,
  Scheduler job, GCP project/region change) → update the Deployed Instances
  table in `KNOWLEDGE_GRAPH.md`.
- A notable architectural or product decision (especially ones that reject
  an alternative, e.g. "considered X, went with Y because Z") → append to
  the Decisions log in `KNOWLEDGE_GRAPH.md`, newest entry at the top.

Treat this the same way as `ARCHITECTURE.md` updates — part of finishing the
task, not a follow-up. Read `API.md` and `KNOWLEDGE_GRAPH.md` at the start of
a session that touches deployment, endpoints, or architecture — they're the
source of truth for current deployed state, not this file.

## 6. Session tooling & local-dev gotchas

- **Headroom MCP**: if the `headroom` MCP server is available in a session
  (tools named `mcp__headroom__*`), use it for every reasoning step that
  involves large content — before reasoning over a big tool output (file
  reads, verbose command output, subagent reports, log/network dumps), call
  `mcp__headroom__headroom_compress` on it first and reason from the
  compressed result rather than the raw dump. Use
  `mcp__headroom__headroom_retrieve` with the returned hash if full detail
  is needed later. Do this proactively, not just when reminded.
- **Local venv breaks on folder rename**: the backend's `.venv` bakes
  absolute shebang paths (`#!/path/to/.venv/bin/python3.12`) at creation
  time. If this repo's folder is ever moved/renamed on disk, `uvicorn`/pip
  scripts inside `.venv` will fail with "No such file or directory" even
  though the files still exist — the fix is deleting and recreating `.venv`
  in the new location (`python3.12 -m venv .venv && .venv/bin/pip install -r
  requirements.txt`), not debugging the venv in place.
- **`.claude/launch.json`** for the `preview_*` tools lives at the *parent*
  directory (`~/StockChat/.claude/launch.json`), one level above this repo,
  with `cwd` set per service — not inside this repo's own `.claude/`.
