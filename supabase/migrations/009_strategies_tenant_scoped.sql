-- Strategies tenant isolation + RLS
--
-- Fixes a cross-tenant integrity defect in the shared `strategies` table
-- (CWE-921). Previously the table was globally UNIQUE on `name` and
-- `save_analyst_strategy` upserted with `on_conflict = "name"`, so any
-- customer's analyst-ingestion flow could overwrite the deployment-wide
-- built-in rows (e.g. "Hammer") that every other tenant's evaluate request
-- reads back through `identify_candle_patterns`. That let one tenant place
-- attacker-authored text into every other tenant's LLM context bundle.
--
-- This migration:
--   1. Drops the global unique constraint on `strategies.name`.
--   2. Reinstates uniqueness on a per-tenant basis so analyst-sourced rows
--      cannot collide with each other or with the seeded built-in rows.
--   3. Enables Row Level Security on `strategies` so direct Supabase client
--      access (anon / authenticated keys) can only read the seed library and
--      the tenant's own analyst-sourced rows. The backend uses the
--      service-role client, which bypasses RLS by design; the application
--      layer (store.get_builtin_strategies_by_names,
--      store.get_user_analyst_strategies_by_names) is responsible for
--      scoping reads correctly there.

alter table public.strategies
    drop constraint if exists strategies_name_key;

create unique index if not exists strategies_builtin_name_uq
    on public.strategies (name)
    where analyst_id is null and user_id is null;

create unique index if not exists strategies_tenant_name_uq
    on public.strategies (user_id, analyst_id, name)
    where analyst_id is not null and user_id is not null;

alter table public.strategies enable row level security;

drop policy if exists "Anyone reads built-in strategies" on public.strategies;
create policy "Anyone reads built-in strategies" on public.strategies
    for select
    using (analyst_id is null and user_id is null);

drop policy if exists "Users read own analyst strategies" on public.strategies;
create policy "Users read own analyst strategies" on public.strategies
    for select
    using (auth.uid() = user_id);
