# StockPilot — Product Design Document

## Vision

StockPilot is an autonomous AI agent platform that monitors your favorite financial analysts across YouTube, Twitter/X, and Instagram, matches their insights against your personal stock portfolio, and delivers daily evaluations with reasoning — so you never miss a signal even when you don't have time to check every platform.

> **We evaluate, we don't recommend. You decide.**

---

## North Star (the long-term vision — design everything toward this)

StockPilot is not a context cache or a fancier aggregator. The end goal is a **learning system that closes the loop**: it observes what analysts recommend, records what actually happened, learns from the gap, and uses that to keep users grounded and cautious — never overconfident.

Three pillars define the vision. Every small feature should be shaped to fit them so the
vision assembles incrementally instead of requiring a rewrite.

### 1. Close the loop — recommendation vs. reality
Don't just store "Analyst X said BUY NVDA." Store **what happened next** (NVDA fell 8% over
the following month) and **what we learned**. The outcome is the intelligence. This powers
honest, grounded guidance: "the last 3 times this analyst made this call on a stock like
this, here's how it played out."

### 2. A strategy library — borrowed wisdom, applied tentatively
Capture the frameworks top analysts use (candlestick structures, chart patterns, setups) as
**reusable lenses**, separate from stock-specific observations. When we *observe* a known
pattern on a user's holding, we can say "this resembles X — here's what that has historically
tended to mean," always tentatively.

### 3. Do not overfit — stay honest and keep users cautious
The cautious tone is **enforced by data discipline**, not a UI choice. Hard guardrails:

1. **Base rates first** — a pattern "predicting up" is worthless if the stock rises anyway. Compare against the null.
2. **Minimum sample size** — never assert a pattern from a handful of instances; below threshold, say "too little data."
3. **Calibration over confidence** — if we say 70% likely, we should be right ~70% of the time. Track and display this.
4. **Surface disagreement** — when signals conflict, say so. Don't force a false winner.
5. **Recency / regime awareness** — patterns from a past market regime may not hold; weight by recency, flag shifts.
6. **Observation, not law** — always "has historically tended to…", never "will". Reinforces *evaluate, don't recommend*.

### Knowledge architecture (layers that realize the vision)

```
STRATEGY LIBRARY (reference)    what top analysts teach — reusable lenses
FACT LEDGER (append-only)       what we observed — market data, mentions, news (immutable, timestamped)
OUTCOME LEDGER (learning loop)  what actually happened — recommendation → realized move → hit/miss → lesson
PATTERN OBSERVATIONS            what we recognize now — "doji near 52w high, like strategy P"
DERIVED NARRATIVE               recency-weighted synthesis — rebuilt from the ledgers, NEVER from itself
```

**Shared vs. per-user.** The strategy library, fact ledger, outcome ledger, and stock
narratives are **shared, public/derived knowledge** — reusable across all users (Stock A
analyzed for User X serves User Y). The per-user layer (holdings, followed analysts, private
eval history) stays RLS-protected and is overlaid at request time.

**Core rules baked in from day one:**
- Append, never overwrite — the *change* is often the signal (powers signal-change alerts).
- The narrative is always derived from the immutable ledgers, never from a previous narrative (or hallucination compounds).
- Recency is **per-fact-type** (price decays in days; a structural change effectively never).
- Every evaluation records a **falsifiable claim** we can later check against reality (feeds the outcome ledger).

### Implementation note for the "build small" phase
Even early tables should anticipate this:
- `mentions` needs an eventual `outcome` linkage (close the loop later).
- Narrative synthesis must accept recency weights.
- Evaluations should store a checkable prediction, not just prose.

Tech stays pragmatic: **Postgres + pgvector (already in Supabase)** model all of this via
fact/outcome ledgers + join tables + embedded stock narratives. A dedicated graph DB (Neo4j)
is deferred until relationship-traversal queries actually demand it — likely far off.

---

## Knowledge Correlation & Evaluation Assembly

### How the five pillars correlate
Everything joins on two universal keys — **`ticker`** and **`time`** — with **`analyst`** as a
secondary entity. The stock is the spine; all knowledge hangs off it.

```
                    ┌─────────────┐
                    │   STOCK X   │  ← join key; everything references it
                    └──────┬──────┘
        ┌──────────────────┼──────────────────┐
        ▼                  ▼                  ▼
  Fact Ledger        Pattern Obs        Outcome Ledger
  (facts on X)       (patterns on X)    (past claims on X, resolved)
        └──────────────────┼──────────────────┘
                           ▼
                  DERIVED NARRATIVE for X   ← pre-computed, recency-weighted
                  (the compression of all the above; one doc per stock)
                           │
                  overlaid with USER Y:
                  holdings, cost basis, analysts Y follows
                           ▼
                      EVALUATION  → writes a new falsifiable claim back to the ledgers
```

The **narrative is the compression**: heavy synthesis happens once when new facts land, then
serves every user request cheaply. We never re-read the whole ledger at request time.

### Fact sources (Fact Ledger inputs)
1. User chat context
2. Scraped analyst content (YouTube now; Twitter/Instagram later)
3. Market data (yfinance) — price, P/E, earnings

### Assembly recipe (bounded context per evaluation)
Pull a little from each layer, never everything:
1. **Stock narrative** (1 doc) — the spine
2. **Active pattern observations** on the stock
3. **Relevant strategy lenses** — fetched via pgvector for the active patterns
4. **Outcome stats** — track record of the analysts the user follows, on similar situations
5. **User overlay** — holdings, cost basis, followed-analyst filter

→ evaluation LLM → evaluation **+ a falsifiable claim** → claim written back to Fact + Outcome
ledgers. Every evaluation enriches the system (the flywheel).

### Confidence model
Confidence is **not** the LLM's vibe — it is computed from how independent layers agree:

| Confidence rises when… | Confidence falls when… |
|---|---|
| Multiple independent sources corroborate | Single source, no corroboration |
| Outcome ledger has enough samples | Sample size below threshold |
| The analyst is well-calibrated historically | Analyst's past calls were coin-flips |
| Pattern + fundamentals + analysts agree | Layers contradict each other |
| Facts are recent / same regime | Evidence is old or regime-shifted |

**High confidence = convergence of independent evidence, gated by calibration and sample size.**
When layers disagree, surface the split (guardrail #4) rather than faking confidence.

### Staying cheap (retrieval mechanics)
1. **Pre-computation** — narratives synthesized on write, not read
2. **Orchestrator narrows by ticker** — only relevant holdings assembled (already built)
3. **pgvector semantic retrieval** — top-k relevant lenses/facts for the specific question
4. **Tiered escalation** — start with the narrative; crack open raw ledger only if needed

### Strategy library scope
Ship **global (shared)** strategies only for now, fed via a doc-upload API. Add a `scope`
column (`global` vs `user_id`) so per-user strategies become a flag-flip later, not a redesign.

### Build order (smallest loop-closing first)
1. Evaluations store a **falsifiable claim** (stance + horizon + price-at-eval) — starts collecting ground truth immediately; cannot be backfilled
2. Fact ledger tables (`facts`, `mentions`) — stop re-scraping
3. Outcome resolver job — resolves claims at their horizon; the loop closes
4. Stock narrative + pgvector — the compression layer
5. Strategy library + pattern observations — the lenses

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

- **Persistence** — portfolio (`holdings`), analysts (`analyst_sources`), and evaluation history (`evaluations`) all stored in Supabase Postgres, scoped per-user via RLS. The frontend never queries Supabase data tables directly — all reads/writes go through the FastAPI backend (`app/store.py`, service-role client); Supabase is used client-side only for auth sessions.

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

This is time-consuming, incomplete (easy to miss posts), and mentally taxing. StockPilot automates steps 1 and 2, presenting step 3 as a structured, reasoned evaluation — keeping the human in the loop for the final decision.

---

## Competitive Landscape

| Feature | ChatGPT | Magnifi | Tiingo/Benzinga | **StockPilot** |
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

### StockPilotAgent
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
│                 StockPilotAgent                       │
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

## Backlog (captured 2026-06-26)

### Architectural direction: every feature is a tool; the orchestrator selects tools
The biggest shift: move from a fixed graph to an **agentic, tool-using orchestrator**. Every
capability (chart fetch, market data, YouTube transcript, Twitter/Insta scrape, strategy
lookup, fact retrieval, pattern detection, evaluation) is exposed as a **tool**. The
orchestrator builds a prompt from the user's message and lets the LLM decide **which tools to
call to gather the right context** for that specific request — instead of always running the
full pipeline. The intent router (`/api/route`) is the first step toward this.

1. **Scope evaluation to the stock(s) asked about.** When a user asks about a specific stock,
   evaluate only that stock — not the entire portfolio every time. The router already extracts
   the relevant tickers; feed that subset into evaluation so it doesn't re-evaluate everything.

2. **Source-type-aware ingestion.** When scraping YouTube / Twitter / Instagram, classify what
   kind of content it is (chart/technical setup vs. strategy vs. fundamental fact vs. opinion)
   and route it to the right pillar — pull chart data, strategies, or facts accordingly, and
   answer based on that. Don't treat all scraped content the same.

3. **Pillar data sources + freshness.** Build and maintain the sources for the three knowledge
   pillars:
   - **Strategy Library** — curated seed + doc-upload API; mostly static, refresh on new docs.
   - **Fact Ledger** — market data (yfinance), analyst mentions (scraped), news; append-only
     with per-type freshness (price minutes, fundamentals daily, mentions event-driven).
   - **Pattern Observations** — computed from Fact Ledger × Strategy Library via deterministic
     detectors; recompute on new price data.
   Define ingestion cadence and staleness rules per source.

4. **Session management.** Group all messages from a user's session into one stored session;
   let users view their **session history** (past conversations) and revisit prior evaluations
   and charts.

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
- **Sync model: merge with broker priority** — when connected, show all broker holdings plus any manual holdings the broker does NOT report. For a ticker held both ways, the broker version wins (manual duplicate suppressed). Manual holdings are labeled "Manual"; broker holdings labeled with the broker name and are read-only. Manual and broker holdings are stored as independent rows (`unique(user_id, ticker, source)`) so broker sync can never destroy manual data.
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

## Robinhood Integration (v1 production path)

**Strategic decision:** Robinhood-first for production. It is the dominant retail broker,
so one integration covers most target users, and it avoids SnapTrade's per-connected-user
production cost. StockPilot is positioned as the user's **personal agent** for Robinhood —
"not everyone builds their own agent; StockPilot is yours."

(SnapTrade remains a viable dev/testing option and a future multi-broker path, but is paid
at production scale.)

### How it works — official Robinhood Trading MCP
Robinhood hosts an MCP server at `https://agent.robinhood.com/mcp/trading` (the official
"Agentic Trading" feature). It is a standard MCP **OAuth 2.0 protected resource** — any MCP
client can connect, so StockPilot's backend connects as one. Verified discovery metadata:

| Field | Value |
|---|---|
| authorization_endpoint | `https://robinhood.com/oauth` |
| token_endpoint | `https://api.robinhood.com/oauth2/token/` |
| registration_endpoint | `https://agent.robinhood.com/oauth/trading/register` (Dynamic Client Registration supported) |
| grant_types | `authorization_code`, `refresh_token` |
| PKCE | required (`S256`) |
| client auth | `none` (public client; security via PKCE) |
| scopes | `internal` (no read-only scope — token is trade-capable) |

### Per-user OAuth flow
```
Connect Robinhood → backend builds PKCE authorization URL
  → redirect user to robinhood.com/oauth (first time: open Agentic account, desktop-only)
  → callback with code → backend exchanges code at token_endpoint (PKCE verifier)
  → access token held IN MEMORY ONLY
  → MCP client calls positions tool → holdings
  → store holdings snapshot in Supabase → DISCARD token
```

### Security decision: ephemeral tokens (do NOT persist)
The MCP only offers a trade-capable scope, so an OAuth token at rest is a serious liability.
Decision: **never persist Robinhood tokens.**
- Token lives only in memory during the holdings fetch; never written to DB, never logged.
- We store only the **holdings snapshot** (tickers + shares — low sensitivity).
- The whole evaluation pipeline, including background analyst monitoring, runs off the stored
  snapshot — it never needs the token again.
- Refresh = user re-authorizes ("Refresh from Robinhood"); we fetch a new snapshot and discard
  the token again.

**Trust story:** "StockPilot never stores your Robinhood credentials. We read your holdings
once, then forget the connection."

**Accepted tradeoff:** no silent background holdings refresh (user must be present to re-auth).
This does not hurt the North Star — background analyst evaluation uses the last-synced snapshot.

**Future upgrade (only if silent background refresh is needed):** store the *refresh token*
under envelope encryption with a key held outside the DB (KMS / secrets manager), never the
access token. Deliberate future decision, not a v1 need. No DB switch required — Supabase +
holdings snapshots is fine for v1 since no tokens are stored.

### v1 scope: read-only
Only read tools (positions/balances) are called. Trade placement is never invoked, despite the
token being capable of it. Consistent with *evaluate, don't advise*.

### Build phases
- **Phase A** ✅ OAuth client — Dynamic Client Registration, PKCE authorization URL, callback
  handler, token exchange, MCP client wiring. Token discarded after fetch.
- **Phase B** ✅ Verified live against a real Robinhood account. Holdings sync end-to-end.

### Verified MCP details (live)
- DCR accepts a `localhost` redirect URI — no tunnel needed for dev.
- `get_accounts` returns all accounts (main individual + the new "Agentic" cash account).
  The agent has **read** access to all; trading is restricted to `agentic_allowed=true` accounts.
- `get_equity_positions` **requires an `account_number` argument** — we list accounts first,
  then fetch positions per account and aggregate (summing shares per ticker across accounts).
- Positions shape: `result.content[0].text` is a JSON string →
  `{"data":{"positions":[{"symbol","quantity","average_buy_price", …}]}}`.
- The empty Agentic account returns `positions: []` and is skipped.
- Snapshot stored as `source = 'broker:robinhood'`; access token never persisted/logged.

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

StockPilot is an informational tool. All evaluations are generated by AI based on publicly available content from user-configured analyst sources. Nothing produced by StockPilot constitutes financial advice, investment recommendations, or endorsement of any security. Always consult a qualified financial advisor before making investment decisions.
