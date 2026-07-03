# StockPilot

AI portfolio evaluation from the analysts you follow. StockPilot monitors financial analysts across YouTube (Twitter/X and Instagram planned), matches their insights against your portfolio, and delivers per-stock evaluations with reasoning.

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
- Node 18+
- A Supabase project (free tier works)
- Google Gemini API key (or swap to Claude/OpenAI in `app/config.py`)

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

uvicorn app.main:app --port 8000
# Runs on http://localhost:8000
# APScheduler triggers a daily YouTube analyst sync at 06:00 UTC automatically
```

### 3 — Frontend
```bash
cd frontend
npm install

cp .env.example .env
# Edit .env and fill in:
#   VITE_SUPABASE_URL       — same Supabase project URL
#   VITE_SUPABASE_ANON_KEY  — anon/public key (safe for the browser)

npm run dev
# Runs on http://localhost:5173
# Proxies /api/* to http://localhost:8000 via vite.config.js
```

Both servers must be running at the same time. The frontend is a thin client — all data
operations go through the FastAPI backend; Supabase is used only for auth tokens in the browser.

## Status

- [x] Core evaluation agent (LangGraph tool-calling loop + synthesis)
- [x] Live market data — yfinance (price, P/E, 52w range, analyst ratings)
- [x] YouTube transcript analysis
- [x] Candlestick pattern recognition (LLM on OHLC data, matched against strategy library)
- [x] Auth — Google OAuth via Supabase
- [x] Per-user persistence — portfolio, analysts, evaluations
- [x] Broker sync — Robinhood (official Trading MCP, OAuth, ephemeral token)
- [x] Intent router — 7 intents with conversation state continuity (no raw history)
- [x] YouTube analyst monitoring — daily APScheduler sync + on-demand trigger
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
