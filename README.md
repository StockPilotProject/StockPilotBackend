# StockChat

AI portfolio evaluation from the analysts you follow. StockChat monitors financial analysts across YouTube (Twitter/X and Instagram planned), matches their insights against your portfolio, and delivers per-stock evaluations with reasoning.

> **We evaluate, we don't recommend. You decide.** Nothing here is financial advice.

## Architecture

- **Backend** — FastAPI + LangGraph agent graph. Provider-agnostic LLM (currently Gemini, swappable to Claude/OpenAI via `app/config.py`).
- **Frontend** — React + Vite + TailwindCSS, with React Router and dark mode.
- **Auth + DB** — Supabase (Google OAuth + PostgreSQL with Row Level Security).

### Agent graph
```
youtube_agent → orchestrator → market_data_agent → evaluation_agent
```
- **youtube_agent** — pass-through for text; fetches + summarizes transcript when given a YouTube URL
- **orchestrator** — picks which portfolio tickers are relevant to the context
- **market_data_agent** — fetches live price/PE/52w/news via yfinance, validates tickers
- **evaluation_agent** — produces Hold/Sell/Buy More + reasoning grounded in market data

See [DESIGN.md](DESIGN.md) for the full product design and roadmap.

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
- [ ] Supabase data persistence (portfolio, analysts, evaluations)
- [ ] Phase 4 — Twitter/X
- [ ] Phase 5 — Instagram
- [ ] Background analyst monitoring
