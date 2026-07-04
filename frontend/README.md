# StockPilot Frontend

React + Vite + Tailwind client for StockPilot — analyst monitoring and
portfolio evaluation, grounded in live market data. No buy/sell/hold
verdicts; this app presents data and signals, the user decides.

Backend lives in a separate repo: [StockPilotBackend](https://github.com/MaheshParamati/StockPilotBackend).
This app is a thin client — it never queries data tables directly; every
data/API call goes through the FastAPI backend (see `src/lib/client.js`).
Supabase is used here only for auth (Google OAuth + email/password sessions).

## Setup

```bash
npm install

cp .env.example .env
# Edit .env and fill in:
#   VITE_SUPABASE_URL       — Supabase project URL (same project as backend)
#   VITE_SUPABASE_ANON_KEY  — anon/public key (safe for the browser)
#   VITE_API_URL            — backend origin; leave unset for local dev

npm run dev
# Runs on http://localhost:5173
# Proxies /api/* to http://localhost:8000 via vite.config.js — run the
# backend locally (see StockPilotBackend) alongside this for full functionality.
```

## Deployment

`npm run build` produces a static `dist/` bundle — deploy to Firebase
Hosting, Cloud Run (static container), or any static host. Set
`VITE_API_URL` at build time to the deployed backend's origin, and make sure
the backend's `CORS_ORIGINS` env var includes this app's deployed origin.
