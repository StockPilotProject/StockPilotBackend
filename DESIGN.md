# StockChat — Product Design Document

## Vision

StockChat is an autonomous AI agent platform that monitors your favorite financial analysts across YouTube, Twitter/X, and Instagram, matches their insights against your personal stock portfolio, and delivers daily evaluations with reasoning — so you never miss a signal even when you don't have time to check every platform.

> **We evaluate, we don't recommend. You decide.**

---

## Implementation Status (as of 2026-06)

### Built
- **Agent graph (LangGraph)** — `youtube_agent → orchestrator → market_data_agent → evaluation_agent`
  - `youtube_agent` — pass-through for text; fetches + summarizes transcript when given a YouTube URL (`youtube-transcript-api`)
  - `orchestrator` — selects which portfolio tickers are relevant to the context
  - `market_data_agent` — live price/PE/52w/news via `yfinance`, validates tickers
  - `evaluation_agent` — Hold/Sell/Buy More + reasoning grounded in market data, JSON-structured output
- **Backend** — FastAPI, `POST /api/chat`, structured per-node logging (`app/logger.py`), global exception handler
- **LLM provider** — abstracted in `app/config.py`; currently **Google Gemini** (`gemini-2.5-flash`) for free-tier dev, swappable to Claude/OpenAI in one line
- **Frontend** — React + Vite + Tailwind; pages: Chat, Dashboard, Analysts; dark/light mode; responsive collapsing sidebar
- **Auth** — Supabase Google OAuth, protected routes, auto-profile creation trigger
- **Database** — Supabase Postgres schema with Row Level Security: `profiles`, `holdings`, `analyst_sources`, `evaluations` (see `supabase/schema.sql`)

- **Persistence** — portfolio (`holdings`), analysts (`analyst_sources`), and evaluation history (`evaluations`) all stored in Supabase Postgres, scoped per-user via RLS. Frontend reads/writes Supabase directly (`frontend/src/lib/db.js`); backend stays a stateless agent service.

### Not started
- Phase 4 (Twitter/X), Phase 5 (Instagram), background analyst monitoring, notifications
- **Broker portfolio sync** (planned — see Roadmap)

### Key decisions made
- **LangGraph over Strands** — maturity, native Claude support, clean conditional routing
- **Supabase over Clerk + separate DB** — bundles Auth + Postgres in one free tier
- **Gemini for dev** — Anthropic API costs avoided during build; provider swap is one line
- **Mobile path** — stay web-first; wrap with Capacitor later (high React reuse). Keep API base URL configurable, stay responsive.

---

## Problem Statement

Retail investors already have a trusted circle of analysts they follow across social media. Their current workflow:

1. Manually check each platform daily
2. Mentally map what the analyst said → to stocks they hold
3. Decide what to do

This is time-consuming, incomplete (easy to miss posts), and mentally taxing. StockChat automates steps 1 and 2, presenting step 3 as a structured, reasoned evaluation — keeping the human in the loop for the final decision.

---

## Competitive Landscape

| Feature | ChatGPT | Magnifi | Tiingo/Benzinga | **StockChat** |
|---|---|---|---|---|
| Portfolio-aware analysis | Manual | ✅ | ❌ | ✅ |
| Follows YOUR specific analysts | ❌ | ❌ | ❌ | ✅ |
| Multi-platform (YT + Twitter + IG) | ❌ | ❌ | ❌ | ✅ |
| Autonomous background monitoring | ❌ | ❌ | Partial | ✅ |
| Chat-driven context + evaluation | ✅ | Partial | ❌ | ✅ |
| Hold/Sell/Buy reasoning per stock | Manual | ✅ | ❌ | ✅ |
| User controls analyst sources | ❌ | ❌ | ❌ | ✅ |

**Differentiator:** The combination of personalized analyst tracking + portfolio matching + autonomous background agents + multi-platform is the moat. No existing solution does all four together.

---

## Core Concepts

### StockChatAgent
The primary AI agent. Given a context (news, earnings, macro event, or analyst content), it:
- Identifies the relevant pattern or market signal
- Maps the signal to stocks in the user's portfolio
- Evaluates each affected stock: performance context, outlook based on the signal
- Returns a structured evaluation: **Hold / Sell / Buy More** with reasoning

### Analyst Sources (User-Configured)
Users add their trusted analysts by platform handle/URL:
- YouTube channel URL
- Twitter/X username
- Instagram username (future)

Background tools monitor these sources and feed content into the agent pipeline.

### Portfolio
User's holdings: ticker symbols + quantities. Used to filter and prioritize which stocks get evaluated from each analyst's content.

---

## Technology Decisions

### Agent Framework: LangGraph
LangGraph is the orchestration layer. It provides:
- Graph-based agent topology — nodes are independently addable as the platform grows
- Conditional routing — orchestrator decides which agents to invoke based on user configuration
- Built-in human-in-the-loop support
- Async execution for background agents

### LLM Provider: Abstracted via LangChain `BaseChatModel`
The LLM provider is **never imported directly inside agent nodes**. All agents receive an `llm` object injected from a single `config.py`. Switching providers (Anthropic → OpenAI → Bedrock → Gemini) requires changing one line with zero restructuring.

```python
# config.py — the only place the provider is named
from langchain_anthropic import ChatAnthropic
LLM = ChatAnthropic(model="claude-sonnet-4-6")

# Any agent node — provider-agnostic
def evaluation_agent(state, llm):
    return llm.invoke(...)
```

**Default:** Claude via Anthropic API (best reasoning quality for evaluation tasks)
**Swap targets:** OpenAI GPT-4o, AWS Bedrock Claude, Google Gemini — all drop-in via LangChain

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────┐
│                    User Interface                    │
│         (Chat + Portfolio Manager + Settings)        │
└────────────────────┬────────────────────────────────┘
                     │
┌────────────────────▼────────────────────────────────┐
│                 StockChatAgent                       │
│   - Context analysis                                 │
│   - Portfolio mapping                                │
│   - Hold/Sell/Buy evaluation                         │
│   - Reasoning generation                             │
└──────┬──────────────────────┬───────────────────────┘
       │                      │
┌──────▼──────┐    ┌──────────▼──────────────────────┐
│  Market     │    │       Background Tools           │
│  Data Tool  │    │  ┌─────────────────────────────┐ │
│             │    │  │ YouTube Tool                │ │
│ - Price     │    │  │ - Fetch new videos          │ │
│ - PE ratio  │    │  │ - Extract transcripts       │ │
│ - News feed │    │  │ - Summarize analyst view    │ │
└─────────────┘    │  └─────────────────────────────┘ │
                   │  ┌─────────────────────────────┐ │
                   │  │ Twitter/X Tool              │ │
                   │  │ - Fetch analyst tweets      │ │
                   │  │ - Filter by ticker mentions │ │
                   │  │ - Sentiment extraction      │ │
                   │  └─────────────────────────────┘ │
                   │  ┌─────────────────────────────┐ │
                   │  │ Instagram Tool (future)     │ │
                   │  │ - Monitor reel posts        │ │
                   │  │ - Transcribe video content  │ │
                   │  │ - Extract stock mentions    │ │
                   │  └─────────────────────────────┘ │
                   └─────────────────────────────────┘
                                  │
┌─────────────────────────────────▼───────────────────┐
│                   Data Store                         │
│   Portfolio | Analysts | Evaluations | Raw Content   │
└─────────────────────────────────────────────────────┘
```

---

## Phased Roadmap

### Phase 1 — Core Chat Agent (MVP)
**Goal:** Validate the core evaluation loop before any social media integration.

- User inputs portfolio (tickers + quantities)
- User types a context in chat: *"Fed raised rates today"*, *"NVDA missed earnings"*
- Agent analyzes each relevant stock in portfolio against that context
- Returns per-stock: summary, outlook, and Hold/Sell/Buy More reasoning
- Simple web UI: chat panel + portfolio sidebar

**Stack:**
- Backend: Python + FastAPI
- AI: Claude API (`claude-sonnet-4-6`)
- Storage: SQLite (portfolio + chat history)
- Frontend: React + TailwindCSS

---

### Phase 2 — Market Data Integration
**Goal:** Ground the agent's analysis in real market data.

- Integrate market data API (Yahoo Finance / Alpha Vantage / Tiingo)
- Agent can pull live price, P/E, 52-week range, recent news headlines
- Add daily automated portfolio summary (scheduled background job)
- Email/push notification on significant signal changes

---

### Phase 3 — YouTube Analyst Tracking
**Goal:** First social media platform — cleanest legal path.

- User adds YouTube channel URLs of analysts they follow
- Background job (daily): fetch new videos from each channel
- Extract transcripts via `youtube-transcript-api` (official captions)
- For videos without captions: use `yt-dlp` + OpenAI Whisper transcription
- Agent processes transcript: extract stock mentions, analyst stance, reasoning
- Match mentions against user portfolio → generate evaluation

**Why YouTube first:** Official transcript API exists, legally clean, financial analysts are extremely active on the platform.

---

### Phase 4 — Twitter/X Integration
**Goal:** Real-time signal layer from analyst tweets.

- User adds Twitter/X handles of analysts they follow
- Use official X API v2 (Basic tier ~$100/mo) to fetch recent tweets
- Filter tweets by ticker mentions matching user portfolio
- Agent extracts sentiment and stance per stock
- Merge with YouTube signals for consolidated evaluation

---

### Phase 5 — Instagram Integration
**Goal:** Complete the social media trifecta.

- User adds Instagram handles of analysts they follow
- Options (TBD based on legal assessment at Phase 5):
  - Third-party scraping service (e.g., Apify Instagram Scraper)
  - User provides their own Instagram session token
- Extract reel captions + video transcription (Whisper)
- Same pipeline as YouTube: stock mentions → portfolio match → evaluation

---

## Future Features (Roadmap Ideas)

| Feature | Description |
|---|---|
| **Analyst credibility scoring** | Track how accurate each analyst's past calls were against actual stock performance |
| **Conflict detection** | "Analyst A says Buy NVDA, Analyst B says Sell — here's why they disagree" |
| **Portfolio gap analysis** | Based on analyst content, surface stocks they're bullish on that you don't hold |
| **Signal change alerts** | Notify when an analyst who previously said Hold now says Sell |
| **Sentiment timeline** | Visualize how analyst sentiment on a stock has shifted over weeks/months |
| **Multi-analyst consensus** | Aggregate stance across all your analysts: majority says Hold, 1 outlier says Sell |
| **Watchlist mode** | Track stocks you don't own yet but analysts are discussing |

---

## Planned: Broker Portfolio Sync

Let users connect a brokerage account (Robinhood, Fidelity, etc.) so their portfolio
auto-populates and stays current — no manual ticker entry.

### Architecture — pluggable `PortfolioSource`
Mirror the LLM-provider abstraction: one interface, swappable implementations. The rest
of the app consumes normalized `{ ticker, shares, avg_cost }` holdings and doesn't care
where they came from.

```
PortfolioSource (interface)  .get_holdings() → [Holding]
   ├── ManualSource        (current manual entry)
   ├── RobinhoodMCPSource   (user already has a Robinhood MCP returning holdings)
   └── AggregatorSource     (SnapTrade — covers Robinhood, Fidelity, Schwab, …)
```

### Decisions made
- **Sync model: broker is source of truth** — when connected, synced holdings replace manual entry; portfolio mirrors the real account.
- **Read-only** — holdings only, never trading. Keeps the "evaluate, don't advise" posture and minimizes risk/compliance surface.
- **Vendor leaning: SnapTrade** over Plaid — brokerage-native, self-serve signup, usable free tier for dev + early users (Plaid Investments is bank-oriented and sales-gated). Per-connection pricing kicks in only at scale.

### Build plan (when resumed)
1. `PortfolioSource` interface + `connected_accounts` table (broker, status, last_synced)
2. Refactor current manual entry into `ManualSource`
3. Build against a **mock connector** first (sample holdings) — the interface, sync logic, and "Connect a broker" UI are identical regardless of real provider
4. Plug in the real connector (SnapTrade or the existing Robinhood MCP) — a single implementation, everything else already built

### Caveat
Brokerage data is far more sensitive than current stored data: requires secure token
storage, encryption, a privacy policy, and likely the aggregator's compliance terms.
Address before any real broker connection goes live.

---

## Legal & Compliance Notes

### What protects us
- We **evaluate**, not **recommend** — user makes the final decision
- Explicit disclaimers on all evaluations: *"This is not financial advice"*
- User-configured sources — we process content the user already follows publicly

### Risks to manage

| Risk | Mitigation |
|---|---|
| SEC/FINRA — classified as Investment Advisor | Keep all output framed as "evaluation based on content" not advice. Add prominent disclaimers. Consult a securities attorney before launch. |
| Platform ToS (Instagram, Twitter scraping) | Use official APIs where they exist. Use third-party scraping services (Apify) that absorb ToS risk for Instagram. |
| Copyright — storing/reproducing analyst content | Store summaries and extracted insights, not full transcripts. Transformative use. |
| GDPR/CCPA — user portfolio + social data | Privacy policy required. User data stored locally or with explicit consent. |

---

## Data Models

### Portfolio
```
{
  "user_id": "...",
  "holdings": [
    { "ticker": "AAPL", "shares": 50, "avg_cost": 172.30 },
    { "ticker": "NVDA", "shares": 10, "avg_cost": 480.00 }
  ]
}
```

### Analyst Source
```
{
  "user_id": "...",
  "platform": "youtube" | "twitter" | "instagram",
  "handle": "...",
  "url": "...",
  "last_fetched": "2026-06-23T00:00:00Z"
}
```

### Evaluation
```
{
  "ticker": "NVDA",
  "source": "YouTube: @AnalystName — video title",
  "signal": "Bearish — mentioned supply chain concerns and reduced guidance",
  "stance": "Hold" | "Sell" | "Buy More",
  "reasoning": "...",
  "confidence": "low" | "medium" | "high",
  "generated_at": "2026-06-23T08:00:00Z"
}
```

---

## Disclaimer

StockChat is an informational tool. All evaluations are generated by AI based on publicly available content from user-configured analyst sources. Nothing produced by StockChat constitutes financial advice, investment recommendations, or endorsement of any security. Always consult a qualified financial advisor before making investment decisions.
