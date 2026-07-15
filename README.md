# StockPilot Backend

AI portfolio evaluation from the analysts you follow. StockPilot monitors financial analysts across YouTube (Twitter/X and Instagram planned), matches their insights against your portfolio, and delivers per-stock evaluations with reasoning.

This is the backend (FastAPI) repo. The frontend lives separately in
[StockPilotFrontend](https://github.com/MaheshParamati/StockPilotFrontend) —
run both side by side for local dev (see Setup below).

> **We evaluate, we don't recommend. You decide.** Nothing here is financial advice.

## Vision

StockPilot is not a context cache or a fancier aggregator. The goal is a **learning system that closes the loop**: it observes what analysts recommend, records what actually happened, learns from the gap, and uses that to keep users grounded and cautious — never overconfident. See [DESIGN.md](DESIGN.md) for the full North Star and roadmap.

## Architecture

- **Backend** — FastAPI. An intent **router** classifies each message; evaluations run through a LangGraph agent graph. Provider-agnostic LLM (currently Gemini, swappable to Claude/OpenAI via `app/config.py`). The backend owns **all** data operations.
- **Frontend** — React + Vite + TailwindCSS, React Router, dark mode. A thin client — calls the backend for everything; Supabase is used only for auth/session.
- **Auth + DB** — Supabase (Google OAuth + PostgreSQL with Row Level Security).
- **Broker sync** — official Robinhood Trading MCP (OAuth, ephemeral token — never persisted).

```
┌───────────────────────────────────────────────────────────────┐
│  Frontend (React + Vite + Tailwind) — thin client             │
│  Chat · Dashboard · Analysts · Brokers · dark/light · login    │
└───────────────┬───────────────────────────────────────────────┘
                │ Bearer token on every call (Supabase session)
                ▼
┌───────────────────────────────────────────────┐   ┌──────────────────────┐
│  Backend (FastAPI)                             │   │  Supabase            │
│                                                │   │  - Auth (Google)     │
│  POST /route ── intent router (LLM) ──┐        │   │  - Postgres (RLS)    │
│     ├─ chart    → /stock/{t}/candles ─┼──►yfin │   │    profiles,         │
│     ├─ evaluate → /chat (agent below) │        │   │    holdings,         │
│     ├─ answer   → /answer (agent)     │        │   │    analyst_sources,  │
│     └─ other    → guidance            ▼        │   │    evaluations,      │
│  Tool-calling agent: context_agent ⇄ tools     │   │    connected_accounts│
│     → synthesis ──► grounded evaluations       │   └──────────────────────┘
│  tools: market_data · candles · news ·         │
│         analyst_ratings · youtube_transcript   │   ┌──────────────────────┐
│  /holdings /analysts /evaluations (store.py)   │   │ agent.robinhood.com  │
│  /broker/* ── Robinhood MCP (OAuth, ephemeral) │──►│ (Trading MCP, OAuth) │
└────────────────────────────────────────────────┘   └──────────────────────┘
```

### Intent router (`POST /api/route`)
One LLM call classifies each message and extracts entities. Uses a compact **conversation state
object** (~30 tokens) instead of raw history for continuity — resolves references like "it",
"same stock", "my analyst" without re-reading full history.

| Intent | What happens |
|---|---|
| `portfolio_summary` | Fetch live prices + P&L for all holdings via yfinance |
| `chart` | Fetch OHLC candles and render a candlestick chart — no LLM |
| `evaluate` | Run the tool-calling agent for stocks **in the user's portfolio** |
| `research` | Run the research agent for stocks **not in the portfolio** — market context only, no verdict |
| `answer` | Run the answer agent for informational questions (concepts, video summaries) |
| `analyst` | Run the answer agent primed to call `get_all_analyst_facts` first |
| `other` | Brief guidance |

### Tool-calling agent (`/chat`)
A bounded loop dynamically gathers context, then a synthesis step produces a balanced evaluation:
```
context_agent ⇄ tools   (think → call tool → observe, max 4 hops)
      → synthesis        (grounded evaluation — no buy/sell verdict, user decides)
```
- **context_agent** — decides which tools to call (transcript, candles, ratings, analyst facts)
- **tools** — `get_market_data`, `get_candles`, `get_news`, `get_analyst_ratings`, `get_youtube_transcript`, `identify_candle_patterns`, `get_analyst_facts`
- **synthesis** — produces signal + reasoning presenting bull/bear sides; structured detail (metrics, patterns, analyst facts) passed to frontend for the "Full analysis" expand view
- Adding a capability = adding a `@tool` in `app/tools/registry.py`

## The Five Knowledge Pillars

The long-term knowledge layer that powers high-confidence, cautious evaluations. Everything joins on **`ticker`** and **`time`** (with **`analyst`** as a secondary entity) — the stock is the spine.

| Pillar | What it holds | Reuse |
|---|---|---|
| **1. Strategy Library** | Frameworks top analysts teach (candlestick structures, chart patterns) as reusable lenses | Shared |
| **2. Fact Ledger** | What we observed — market data, analyst mentions, chat context. Append-only, immutable, timestamped | Shared |
| **3. Outcome Ledger** | What actually happened — recommendation → realized move → hit/miss → lesson (closes the loop) | Shared |
| **4. Pattern Observations** | What we recognize now — "doji near 52w high, like strategy P" | Shared |
| **5. Derived Narrative** | Recency-weighted synthesis of pillars 2–4. Rebuilt from the ledgers, **never from itself** | Shared |

### How they correlate
```
                    ┌─────────────┐
                    │   STOCK X   │  ← join key; everything references it
                    └──────┬──────┘
        ┌──────────────────┼──────────────────┐
        ▼                  ▼                  ▼
  Fact Ledger        Pattern Obs        Outcome Ledger
        └──────────────────┼──────────────────┘
                           ▼
                  DERIVED NARRATIVE for X   (pre-computed, one doc per stock)
                           │  overlaid with USER (holdings, followed analysts)
                           ▼
                      EVALUATION  → writes a new falsifiable claim back to the ledgers
```

The **narrative is the compression**: heavy synthesis happens once when new facts land, then serves every user cheaply. **Confidence = convergence of independent evidence**, gated by calibration and sample size. When pillars disagree, we surface the split rather than fake confidence. Full detail in [DESIGN.md](DESIGN.md).

## Database Schema

Supabase Postgres with Row Level Security — every row scoped to its owner via `auth.uid()`. Full DDL in [supabase/schema.sql](supabase/schema.sql).

```
profiles                          analyst_sources
─────────────────                 ─────────────────
id          uuid PK (auth.users)  id           uuid PK
email       text                  user_id      uuid FK → auth.users
name        text                  platform     text (youtube|twitter|instagram)
picture_url text                  handle       text
created_at  timestamptz           url          text
last_login_at timestamptz         last_fetched timestamptz
                                  created_at   timestamptz
holdings                          unique (user_id, platform, handle)
─────────────────
id         uuid PK               evaluations
user_id    uuid FK → auth.users  ─────────────────
ticker     text                  id            uuid PK
shares     numeric               user_id       uuid FK → auth.users
avg_cost   numeric               ticker        text
source     text (manual|broker:*) signal        text
created_at timestamptz           reasoning     text
unique (user_id, ticker, source) confidence    text (low|medium|high)
connected_accounts               source        text
─────────────────                context       text
id          uuid PK              youtube_source text
user_id     uuid FK              generated_at  timestamptz
broker      text
status      text
last_synced timestamptz
unique (user_id, broker)
```

Migrations in [supabase/migrations/](supabase/migrations/) add `holdings.source` and
`connected_accounts` (broker sync). Tables for the five knowledge pillars (fact/outcome
ledgers, strategies, pattern observations, stock narratives + pgvector) are planned — see the
build order in [DESIGN.md](DESIGN.md).

## Setup

### Prerequisites
- Python 3.12+
- A Supabase project (free tier works)
- Google Gemini API key (or swap to Claude/OpenAI in `app/config.py`)
- The [StockPilotFrontend](https://github.com/MaheshParamati/StockPilotFrontend) repo cloned alongside this one, for local dev

### 1 — Database
Run [supabase/schema.sql](supabase/schema.sql) in the Supabase SQL Editor, then run each
file in [supabase/migrations/](supabase/migrations/) in order. Enable the Google auth
provider in Authentication → Providers.

### 2 — Backend
```bash
# From the repo root
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env and fill in:
#   GOOGLE_API_KEY        — Gemini API key (or swap provider in app/config.py)
#   SUPABASE_URL          — your Supabase project URL
#   SUPABASE_SERVICE_KEY  — service role key (bypasses RLS, backend only)
#   YOUTUBE_API_KEY       — YouTube Data API v3 key (for analyst sync)
#   SYNC_CRON_ENABLED     — must be "true" for POST /api/sync/cron to run (default: disabled)
#   SYNC_CRON_SECRET      — shared secret for POST /api/sync/cron (GCP Cloud Scheduler)
#   CORS_ORIGINS          — comma-separated frontend origin(s) allowed to call this API
#   WEBSHARE_PROXY_USERNAME / WEBSHARE_PROXY_PASSWORD
#                         — residential proxy for YouTube transcript fetches.
#                           REQUIRED in any cloud deploy (Cloud Run), optional
#                           locally. See "Transcript fetching" under Deployment.

uvicorn app.main:app --port 8000
# Runs on http://localhost:8000
# Daily YouTube analyst sync is triggered externally by GCP Cloud Scheduler
# hitting POST /api/sync/cron (see "Deployment" below); locally, trigger it
# by hand: curl -X POST localhost:8000/api/sync/cron -H "X-Sync-Secret: $SYNC_CRON_SECRET"
```

### 3 — Frontend
Clone [StockPilotFrontend](https://github.com/MaheshParamati/StockPilotFrontend)
next to this repo and follow its README. It runs on `http://localhost:5173`
and proxies `/api/*` to this backend on `http://localhost:8000` for local dev.

Both servers must be running at the same time. The frontend is a thin client — all data
operations go through the FastAPI backend; Supabase is used only for auth tokens in the browser.

## Deployment — GCP

### Backend container (Cloud Run)

`Dockerfile` in the repo root builds the backend only (`app/`) — the frontend
deploys separately (Firebase Hosting or its own Cloud Run service). It reads
`$PORT` at runtime, which Cloud Run sets automatically.

```bash
gcloud run deploy stockpilot-backend \
  --source . \
  --region us-central1 \
  --allow-unauthenticated \
  --set-env-vars="CORS_ORIGINS=https://your-frontend-origin"
# then set the remaining secrets (GOOGLE_API_KEY, SUPABASE_URL,
# SUPABASE_SERVICE_KEY, YOUTUBE_API_KEY, SYNC_CRON_SECRET,
# WEBSHARE_PROXY_USERNAME, WEBSHARE_PROXY_PASSWORD) via
# `gcloud run services update ... --set-secrets` from Secret Manager
```

### Transcript fetching (required for analyst sync in the cloud)

YouTube blocks transcript requests from most cloud/datacenter IP ranges,
including Cloud Run. Without a proxy, analyst sync still finds new videos but
**silently fetches zero transcripts** — so no facts or strategies are saved,
and on-demand "Sync all / Sync channel" appears to do nothing (the sync API
now reports a `Transcript fetch blocked by YouTube (IP throttled)` error
instead of failing silently). Route these requests through a residential
proxy — this is a proxy service, **not** a GCP cost; [Webshare](https://www.webshare.io)'s
free tier (10 proxies, ~1 GB/month) is plenty, since transcript text is only
a few KB per video. Local dev needs nothing set (a residential home IP isn't
blocked).

```bash
# Store the Webshare credentials in Secret Manager, then wire them in.
# NOTE: --update-secrets (additive), NOT --set-secrets — the latter replaces
# the service's entire secret set and would drop the existing GOOGLE_API_KEY /
# SUPABASE_* / YOUTUBE_API_KEY / SYNC_CRON_SECRET bindings.
gcloud run services update stockpilot-backend --region us-central1 \
  --update-secrets="WEBSHARE_PROXY_USERNAME=webshare-proxy-username:latest,\
WEBSHARE_PROXY_PASSWORD=webshare-proxy-password:latest"
# Alternatively, any generic proxy works via YT_TRANSCRIPT_PROXY_HTTP /
# YT_TRANSCRIPT_PROXY_HTTPS (see .env.example).
```

### CORS

The frontend and backend are separate origins in this deployment, so the
browser enforces CORS on every request from the frontend to the API. Set
`CORS_ORIGINS` on the backend to the deployed frontend's origin(s)
(comma-separated if there's more than one, e.g. a custom domain plus the
Cloud Run default URL used for testing) — otherwise the browser will block
the frontend's requests even though the API itself is reachable.

### Daily sync via GCP Cloud Scheduler

The backend has no in-process scheduler. In production, a Cloud Scheduler
job calls `POST /api/sync/cron` once a day, authenticated with the
`X-Sync-Secret` header checked against the `SYNC_CRON_SECRET` env var. The
endpoint is gated behind `SYNC_CRON_ENABLED` (defaults to `false`/disabled) —
we're leaving it off until there are real users, then flipping it to `true`
in the deployed environment. Create the Cloud Scheduler job once per
environment (replace `SERVICE_URL` and `SECRET`):

```bash
gcloud scheduler jobs create http daily-analyst-sync \
  --schedule="0 6 * * *" \
  --uri="https://SERVICE_URL/api/sync/cron" \
  --http-method=POST \
  --headers="X-Sync-Secret=SECRET" \
  --time-zone="UTC" \
  --location=us-central1
```

## Status

- [x] Core evaluation agent (LangGraph tool-calling loop + synthesis)
- [x] Live market data — yfinance (price, P/E, 52w range, analyst ratings)
- [x] YouTube transcript analysis
- [x] Candlestick pattern recognition (LLM on OHLC data, matched against strategy library)
- [x] Auth — Google OAuth via Supabase
- [x] Per-user persistence — portfolio, analysts, evaluations
- [x] Broker sync — Robinhood (official Trading MCP, OAuth, ephemeral token)
- [x] Intent router — 7 intents with conversation state continuity (no raw history)
- [x] YouTube analyst monitoring — daily GCP Cloud Scheduler sync + on-demand trigger
- [x] Analyst fact/strategy extraction and per-user knowledge base
- [x] Portfolio P&L summary — daily + total unrealized gain/loss per holding
- [x] Research mode — market context for stocks not in portfolio, no verdict
- [x] Evaluation cards — short summary + inline "Full analysis" expand
- [x] No buy/sell/hold recommendations — evaluation presents data, user decides
- [ ] Knowledge layer (five pillars) — build order in DESIGN.md
- [ ] Session management / chat history
- [ ] Twitter/X analyst monitoring
- [ ] Instagram analyst monitoring
- [ ] More brokers (Fidelity, Coinbase)
