# Architecture

Living document — key components and the decisions behind them, kept
up to date so a new session (human or agent) can pick up context quickly.
For product vision see [DESIGN.md](DESIGN.md); for setup see
[README.md](README.md); for house rules see [CLAUDE.md](CLAUDE.md).

## System overview

```
Frontend (React + Vite + Tailwind) — thin client
  Chat · Dashboard · Analysts · Brokers · Login/Signup
        │ Bearer token (Supabase session) on every call
        ▼
Backend (FastAPI, app/)
  POST /api/route ─── intent router (Gemini) ──┬─ portfolio_summary → /portfolio-summary (yfinance)
                                                 ├─ chart            → /stock/{t}/candles (yfinance)
                                                 ├─ evaluate         → /chat (agent graph)
                                                 ├─ research         → /research (research agent)
                                                 ├─ answer           → /answer (answer agent)
                                                 ├─ analyst          → /analyst-digest (DB only, no LLM)
                                                 └─ other            → frontend renders a static welcome card
  /holdings /analysts /evaluations /analyst-digest  (store.py, service-role Supabase client)
  /broker/*  Robinhood MCP (OAuth, ephemeral token, never persisted)
  /stock/search  Yahoo search via yfinance (ticker/company-name autocomplete)
        │
        ▼
Supabase (Postgres + Auth)          Robinhood Trading MCP (agent.robinhood.com)
  Auth: Google OAuth + email/password
  Data: profiles, holdings, analyst_sources,
        evaluations, fact_ledger, strategies,
        connected_accounts, ingested_videos
```

## Frontend

Lives in a separate repo, [StockPilotFrontend](https://github.com/MaheshParamati/StockPilotFrontend)
(split out of this monorepo for independent deploys — Cloud Run backend,
Firebase Hosting/Cloud Run frontend, talking over HTTP with CORS). File
paths below (`frontend/src/...`) are relative to that repo, not this one.

- **React 18 + Vite + Tailwind**, no component library — everything is
  hand-built Tailwind + a small set of CSS custom properties for the theme.
- **Routing**: `react-router-dom`, routes in `App.jsx` — `/login`, `/chat`,
  `/dashboard`, `/analysts`, `/brokers`, all but login wrapped in a
  `Protected` + `Layout` shell (`Sidebar` + `<main>`).
- **State**: React context for `Auth`, `Portfolio`, `Theme` — no Redux/Zustand.
  Chat conversation state is a plain ref object (`ConversationState`, see
  below), not global state.
- **Data access**: every component calls `frontend/src/api.js` functions,
  which go through `frontend/src/lib/client.js` (`apiGet`/`apiSend`) — a
  single fetch wrapper that attaches the Supabase session bearer token.
  **The frontend never queries Supabase tables directly**; only
  `lib/supabase.js` (auth) touches the Supabase client.
- **Auth**: `AuthContext.jsx` wraps Supabase Auth — Google OAuth
  (`signInWithGoogle`) and email/password (`signUpWithEmail` /
  `signInWithEmail`). Sign-up captures First + Last name into
  `user_metadata.full_name` so email users get the same display name /
  avatar-initials treatment Google users get for free.

### Design system (decided this project)
- **Register**: product (design serves the task, not brand marketing) — see
  `PRODUCT.md`.
- **Theme**: deep slate → emerald gradient (`from-slate-950 via-slate-900
  to-emerald-950`), glass surfaces (`bg-white/5` + `backdrop-blur`).
- **Glass tiering (deliberate, not decorative-everywhere)**:
  - *Shell panels* (sidebar, portfolio panel, chat container, login card) —
    keep `backdrop-blur-xl`. These are the "surfaces the app floats on."
  - *Content cards* (evaluation cards, portfolio summary, analyst digest
    blocks, holding rows) — **solid tinted, no blur** (`bg-white/[0.05]`).
    Reasoning: glass-on-glass reads as decoration, not hierarchy, and is a
    GPU cost with no payoff (see session history — this was corrected after
    an initial glass-everywhere pass).
  - *Chart containers* — **never** blurred (GPU + candlestick legibility).
- **Typography**: Geist Sans (UI) + Geist Mono (tickers/prices/numbers),
  self-hosted under `frontend/public/fonts/` (not a CDN import).
- **Accent**: emerald (`emerald-400`/`500`) for primary actions and state;
  green/red reserved strictly for price direction, never for a
  recommendation — enforces the "we evaluate, we don't recommend" rule at
  the color level.
- **Logo**: `components/Logo.jsx` — "SP" monogram on a dark glass badge with
  an emerald glow. (An earlier candlestick-icon design was tried and
  reverted back to the simple monogram per explicit user preference.)
- **Sidebar**: click-to-expand (not hover), 72px collapsed / ~220-240px
  expanded, chevron toggle on the panel's own edge.

## Backend (`app/`)

FastAPI app, routers included with `/api` prefix in `main.py`:

| Router | File | Responsibility |
|---|---|---|
| `chat_router` | `api/chat.py` | `/chat` — evaluation agent graph |
| `broker_router` | `api/broker.py` | Robinhood OAuth connect/sync/disconnect |
| `data_router` | `api/data.py` | holdings, analysts, evaluations CRUD; `analyst-digest` |
| `market_router` | `api/market.py` | candles, `stock/search` autocomplete |
| `intent_router` | `api/intent.py` | `/route`, `/answer`, `/research` |
| `sync_router` | `api/sync.py` | on-demand + scheduled analyst sync |
| `portfolio_router` | `api/portfolio.py` | `/portfolio-summary` (live P&L) |

- **Auth**: `app/auth.py` validates the Supabase JWT from the `Authorization`
  header on every route via `get_current_user_id` — this is the *only*
  source of `user_id`; never trust a client-supplied user id.
- **Data layer**: `app/store.py` — every function takes a verified
  `user_id` and uses the Supabase **service-role** client (`app/supa.py`),
  which bypasses RLS. RLS on the tables is a backstop, not the enforcement
  mechanism; the backend is the actual gate.
- **LLM provider**: `app/config.py` (`LLM`), currently Gemini
  (`GOOGLE_API_KEY`). Swappable to Claude/OpenAI — the agents call `LLM`
  as an abstraction, not the Gemini SDK directly.

### Intent router (`app/agents/router.py`)
One LLM call per user message classifies into 7 intents using a compact
**ConversationState** object (~30 tokens: `focus_ticker`, `focus_analyst`,
`last_intent`, `last_period`, `recent_tickers`, `last_youtube_url`) instead
of raw chat history — this was a deliberate rewrite (5→7 intents,
history→state) to cut router token cost roughly 10x while improving
reference resolution ("it", "same stock", "my analyst").

`/api/route` also does two things the router prompt itself doesn't know
about:
- **Research-mode override**: if `evaluate` intent resolves to tickers that
  are *entirely* outside the user's portfolio, the backend reclassifies to
  `research` — decouples "is this a portfolio stock" from the LLM's prompt.
- **`ALL_PORTFOLIO` sentinel expansion**: router can return this sentinel
  instead of enumerating every holding; backend expands it.

### Evaluation agent (`/chat`)
```
context_agent ⇄ tools   (LangGraph, max 4 hops)
      → synthesis        (grounded evaluation, no verdict)
```
- Tools (`app/tools/registry.py`): `get_market_data`, `get_candles`,
  `get_news`, `get_analyst_ratings`, `get_youtube_transcript`,
  `identify_candle_patterns`, `get_analyst_facts`.
- **Synthesis** (`app/agents/synthesis.py`) produces a `signal` + balanced
  `reasoning` (bull/bear framing) plus a structured `detail` dict (metrics,
  ratings breakdown, candle patterns, analyst facts) parsed from tool output
  text via regex — this is what powers the frontend's "Full analysis"
  expand view without extra round-trips.
- **No `stance` field** — this was a full-stack removal (prompt → Pydantic
  model → `store.py` → DB column dropped via migration
  `005_drop_stance.sql`). Do not reintroduce a buy/hold/sell verdict field
  anywhere; this is a firm product decision, not an oversight.

### Analyst digest — deliberately *not* LLM-routed
`GET /api/analyst-digest` (`api/data.py`) answers "what did my analysts
say" by querying `fact_ledger` + `strategies` directly and grouping by
analyst handle in Python — no LLM call. This replaced an earlier version
that routed the same question through the free-text answer agent, which
paraphrased structured DB rows into unstructured markdown prose. Rule of
thumb going forward: **if the answer to a question is already structured
data sitting in the DB, render it directly — don't ask an LLM to
re-narrate it.** Reserve the LLM path (`answer_agent`) for genuinely
open-ended questions that need synthesis or reasoning over unstructured
sources (video transcripts, "explain X").

### Ingestion / knowledge layer
- `app/agents/ingest_agent.py` + `youtube_agent.py` — pull new videos per
  followed YouTube analyst, extract facts (`fact_ledger`) and
  strategies/frameworks (`strategies` table), dedupe within a batch before
  upsert (fixed a `ON CONFLICT DO UPDATE` duplicate-row error where the LLM
  extracted the same fact twice in one run).
- Daily sync via `POST /api/sync/cron` — triggered by GCP Cloud Scheduler
  (shared-secret header, `SYNC_CRON_SECRET`), plus on-demand sync via
  `/api/sync/analysts`. `app/services/sync.py::sync_all_users()` holds the
  "sync everyone" logic; previously an in-process APScheduler job, moved to
  Cloud Scheduler to cut Cloud Run always-on cost.
- `get_analysts()` selects `last_fetched` explicitly — a prior bug omitted
  it and the UI always showed "Never synced" even after a successful sync.
- **Transcript IP blocking (prod gotcha):** YouTube blocks most cloud/
  datacenter IP ranges from fetching transcripts, so on Cloud Run
  `youtube-transcript-api` raises `RequestBlocked`/`IpBlocked` and sync
  ingests 0 facts even though it "runs." `app/tools/youtube.py` now (a) raises
  a dedicated `TranscriptBlocked` so sync reports it as an error instead of
  mislabeling every video "captions not ready yet" and holding the cursor
  forever, and (b) routes requests through a residential proxy when
  `WEBSHARE_PROXY_USERNAME/PASSWORD` (or `YT_TRANSCRIPT_PROXY_HTTP/HTTPS`) are
  set — required in prod, unset for local dev. On a block, sync aborts the run
  and leaves `last_fetched` untouched so the window is re-processed once a
  proxy is configured.

### Portfolio / brokers
- Holdings: `manual` source or `broker:<name>` source, unique on
  `(user_id, ticker, source)` — lets manual and broker-synced rows for the
  same ticker coexist without clobbering.
- **Robinhood**: official Trading MCP, OAuth, **ephemeral token — never
  persisted**. Refresh = reconnect, by design (no stored access = smaller
  attack surface). `RobinhoodConsentModal` explains this tradeoff to the
  user before connecting.
- Fidelity / Coinbase: UI placeholders only ("Coming soon"), not
  implemented.

## Database (Supabase Postgres + RLS)

Full DDL: `supabase/schema.sql` + incremental `supabase/migrations/*.sql`
(applied manually, no migration runner). Every table scoped to
`auth.uid()` via RLS as a backstop; the backend's service-role client is
the actual enforcement point (see above).

Key tables: `profiles`, `holdings`, `analyst_sources`, `evaluations`
(no `stance` column — dropped), `fact_ledger`, `strategies`,
`connected_accounts`, `ingested_videos`. Five-knowledge-pillar tables
(outcome ledger, pattern observations, derived narrative + pgvector) are
planned, not yet built — see DESIGN.md for build order.

## Decisions log (chronological, most consequential first)

1. **No recommendations, ever.** Full-stack removal of `stance`
   (buy/hold/sell). Evaluations present data + balanced reasoning; the user
   decides. This shapes color usage, copy, and the synthesis prompt.
2. **Frontend is a thin client.** All data operations go through FastAPI;
   Supabase is auth-only in the browser. Never add direct
   `supabase.from(...)` data calls in frontend code.
3. **ConversationState over raw history** for the router — cheaper, and
   resolves references more reliably than re-reading N turns of chat.
4. **Structured data bypasses the LLM.** Analyst digest, portfolio summary,
   and evaluation "detail" are all rendered from structured
   API/DB responses, not LLM prose, wherever the data is already structured.
5. **Glass is a hierarchy tool, not wallpaper.** Blur reserved for shell
   panels and overlays; content cards are solid-tinted. (Reversed an
   earlier "blur everything" pass after design review.)
6. **Email/password auth**: identifier is email (not a custom username) —
   simplest path, no extra username→email lookup infrastructure needed.
   Passwords never touch our backend; Supabase Auth hashes them.
7. **Apple Sign-In was scoped out** (not just deferred) — code for it was
   written and then explicitly removed; don't re-add without being asked,
   since it needs a paid Apple Developer account + rotating OAuth secret
   that wasn't judged worth it for the beta.
8. **No `Co-Authored-By` trailer** in commits (explicit preference).
9. **Rebrand StockChat → StockPilot** is complete in frontend, backend, docs,
   and GitHub repo names: `StockPilotBackend` (this repo, renamed from
   `StockChat`) and `StockPilotFrontend` (split out with full git history via
   `git subtree split`, see commit history around 2026-07-04).

## Deployed (GCP, project `gen-lang-client-0727616221`, region `us-central1`)
- `stockpilot-backend` and `stockpilot-frontend` — both Cloud Run, deployed
  via `gcloud run deploy --source .` from each repo's own Dockerfile.
- Secrets (`GOOGLE_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`,
  `YOUTUBE_API_KEY`, `SYNC_CRON_SECRET`) live in Secret Manager, granted to
  the default Compute service account, wired via `--set-secrets`.
- `daily-analyst-sync` Cloud Scheduler job hits `/api/sync/cron` at 06:00 UTC
  — still inert since `SYNC_CRON_ENABLED=false` on the backend; flip that env
  var once there are real users.
- Frontend's Vite env vars (`VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`,
  `VITE_API_URL`) are baked in at Docker build time via `--set-build-env-vars`
  — all three are public-safe values, not treated as secrets.

## Known open items (not yet done)
- No custom domain/SSL — both services are on their default `*.run.app`
  Cloud Run URLs.
- Supabase Auth → URL Configuration still needs the deployed frontend's
  `*.run.app` URL added as an allowed redirect URL, or Google OAuth sign-in
  will fail in prod (email/password auth is unaffected).
- Cost estimate for the beta (5 users × 25 evals/day) not yet done —
  worth checking Gemini token spend + Cloud Run billing after a few days live.
- Twitter/X and Instagram analyst sources — UI shows "Coming soon"
  (blurred, disabled), no backend support.
- Five knowledge pillars beyond Fact Ledger + Strategy Library.
- Font: currently Geist; Space Grotesk was proposed as a bolder alternative
  for headings/wordmark but not decided.
