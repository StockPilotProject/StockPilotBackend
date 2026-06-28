# StockChat

AI portfolio evaluation from the analysts you follow. StockChat monitors financial analysts across YouTube (Twitter/X and Instagram planned), matches their insights against your portfolio, and delivers per-stock evaluations with reasoning.

> **We evaluate, we don't recommend. You decide.** Nothing here is financial advice.

## Vision

StockChat is not a context cache or a fancier aggregator. The goal is a **learning system that closes the loop**: it observes what analysts recommend, records what actually happened, learns from the gap, and uses that to keep users grounded and cautious — never overconfident. See [DESIGN.md](DESIGN.md) for the full North Star and roadmap.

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
One LLM call classifies the message (with conversation history for continuity) and extracts
entities, so not every request runs the full pipeline:
- **chart** → fetch OHLC candles (`/stock/{ticker}/candles`) and render a candlestick chart — no further LLM
- **evaluate** → run the tool-calling agent (`/chat`); `tickers` scopes which holdings to evaluate
- **answer** → run the answer agent (`/answer`) for informational questions (summarize a video, explain a concept, look up a fact)
- **other** → brief guidance

### Tool-calling agent (`/chat`)
Replaces the old fixed graph. A bounded loop dynamically gathers context, then a synthesis step answers:
```
context_agent ⇄ tools   (think → call tool → observe, max 4 hops)
      → synthesis        (grounded evaluation from the gathered context)
```
- **context_agent** — decides which tools to call for the question (e.g. transcript first, then candles if the analyst discusses charts)
- **tools** — `get_market_data`, `get_candles`, `get_news`, `get_analyst_ratings`, `get_youtube_transcript`
- **synthesis** — produces Hold/Sell/Buy More + reasoning, citing what it grounded on
- Adding a capability = adding a `@tool` in `app/tools/registry.py` (the knowledge pillars slot in here later)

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
source     text (manual|broker:*) stance       text (Hold|Sell|Buy More)
created_at timestamptz           signal        text
unique (user_id, ticker, source) reasoning     text
                                 confidence    text (low|medium|high)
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

### Backend
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # add GOOGLE_API_KEY + Supabase keys
uvicorn app.main:app --reload --port 8000
```

### Frontend
```bash
cd frontend
npm install
cp .env.example .env          # add VITE_SUPABASE_URL + VITE_SUPABASE_ANON_KEY
npm run dev
```

### Database
Run [supabase/schema.sql](supabase/schema.sql) in the Supabase SQL Editor, then enable the
Google auth provider in Authentication → Providers.

## Status

- [x] Phase 1 — Core chat evaluation agent
- [x] Phase 2 — Live market data (yfinance)
- [x] Phase 3 — YouTube transcript analysis
- [x] Auth (Google OAuth via Supabase)
- [x] Per-user persistence (portfolio, analysts, evaluations)
- [x] Broker sync — Robinhood (official Trading MCP, OAuth, ephemeral token)
- [x] Intent router + candlestick charts in chat
- [x] Tool-calling agent (LLM selects tools per request) + answer path
- [ ] Knowledge layer (five pillars) — build order in DESIGN.md
- [ ] Phase 4 — Twitter/X
- [ ] Phase 5 — Instagram
- [ ] More brokers (Fidelity, Coinbase)
- [ ] Background analyst monitoring
- [ ] Session management / history
