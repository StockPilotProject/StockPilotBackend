-- Analyst strategies tenant isolation
--
-- Context: public.strategies was created as a *shared, read-only* knowledge
-- table of 25 built-in candlestick patterns (003_strategies.sql). Later,
-- 004_fact_ledger.sql added nullable user_id / analyst_id / source_url
-- columns so analyst-sourced strategies could be stashed in the same table,
-- but kept the original UNIQUE(name) constraint. As a result, an
-- analyst-sourced row produced from one tenant's ingested YouTube transcript
-- upserted on name alone and silently overwrote either a seeded built-in
-- row or another tenant's previously ingested row — and that poisoned row
-- was then served back to every other tenant through
-- store.get_strategies_by_names (used by the candle-pattern tool for every
-- evaluate request).
--
-- Fix: split analyst-sourced strategies into their own table scoped by
-- (user_id, analyst_id, name). The built-in strategies table becomes
-- immutable from the ingest path again, and the pattern-interpretation
-- read-back (store.get_strategies_by_names) is restricted to built-in rows
-- (analyst_id is null) only. The attribution columns on public.strategies
-- are left in place so the backfill below and the hardened read query are
-- idempotent; the application no longer writes them.

create table if not exists public.analyst_strategies (
    id             uuid primary key default gen_random_uuid(),
    user_id        uuid not null references auth.users(id) on delete cascade,
    analyst_id     uuid not null references public.analyst_sources(id) on delete cascade,
    name           text not null,
    category       text not null check (category in ('single', 'double', 'triple')),
    candle_count   int  not null,
    signal         text not null check (signal in ('bullish', 'bearish', 'neutral')),
    pattern_type   text not null check (pattern_type in ('reversal', 'continuation', 'indecision')),
    description    text not null default '',
    interpretation text not null default '',
    stance_hint    text not null check (stance_hint in ('consider_buy', 'consider_sell', 'hold', 'watch')),
    reliability    text not null check (reliability in ('low', 'medium', 'high')),
    source_url     text,
    created_at     timestamptz default now(),
    -- Per-tenant / per-analyst uniqueness: an analyst can refine their own
    -- "Hammer" entry, but tenants cannot clobber each other or the built-ins.
    unique (user_id, analyst_id, name)
);

alter table public.analyst_strategies enable row level security;

-- Users can read / manage only their own analyst-sourced strategies.
drop policy if exists "Users see own analyst strategies" on public.analyst_strategies;
create policy "Users see own analyst strategies" on public.analyst_strategies
    for all using (auth.uid() = user_id);

-- Backfill: move any rows that were upserted into public.strategies with a
-- non-null analyst_id (i.e. not built-in seed rows) into the new table.
insert into public.analyst_strategies
    (user_id, analyst_id, name, category, candle_count, signal, pattern_type,
     description, interpretation, stance_hint, reliability, source_url, created_at)
select
    s.user_id,
    s.analyst_id,
    s.name,
    s.category,
    s.candle_count,
    s.signal,
    s.pattern_type,
    coalesce(s.description, ''),
    coalesce(s.interpretation, ''),
    s.stance_hint,
    s.reliability,
    s.source_url,
    coalesce(s.created_at, now())
from public.strategies s
where s.analyst_id is not null
  and s.user_id is not null
on conflict (user_id, analyst_id, name) do nothing;

-- Remove analyst-sourced rows from the shared table so the pattern-
-- interpretation read-back (now restricted to analyst_id is null in
-- application code) can no longer surface user-ingested content to another
-- tenant. If a built-in row was previously overwritten by an analyst upsert,
-- its original seeded content is lost — operators should re-run the seed
-- INSERTs in 003_strategies.sql (wrapped with ON CONFLICT (name) DO NOTHING)
-- after applying this migration to restore any clobbered built-in rows.
delete from public.strategies where analyst_id is not null;
