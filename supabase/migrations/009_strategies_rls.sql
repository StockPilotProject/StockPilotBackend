-- Enable Row Level Security on public.strategies.
--
-- Context: 003_strategies.sql originally created this table without RLS under
-- the assumption that strategies are "shared read-only knowledge, not per-user
-- data" and that there would be "no writes from the frontend". Migration
-- 004_fact_ledger.sql invalidated both assumptions by adding analyst_id,
-- source_url and user_id columns so that app/store.py:save_analyst_strategy
-- can store per-user, analyst-sourced strategies in the same table.
--
-- Under Supabase's default grants on schema public (GRANT ALL ON TABLES TO
-- anon, authenticated), RLS is the only access gate against the public
-- PostgREST endpoint — the project URL and anon key are shipped in the SPA
-- bundle. Without RLS, any caller holding the public anon key can read every
-- tenant's analyst-ingested rows and INSERT/UPDATE/DELETE the shared pattern
-- rows that feed every tenant's analysis.
--
-- Fix (matches the house pattern):
--   1. enable row level security on public.strategies;
--   2. a SELECT policy that:
--        - exposes built-in rows (analyst_id is null) to any authenticated user
--        - exposes analyst-sourced rows (analyst_id is not null) only to their
--          owner (auth.uid() = user_id)
--   3. NO insert/update/delete policy — so only the service_role backend
--      (which bypasses RLS) can write, same approach as ingested_videos in
--      004_fact_ledger.sql.
--   4. REVOKE insert, update, delete from anon and authenticated to strip the
--      Supabase default public-schema grants, belt-and-braces in case RLS is
--      ever disabled or a permissive write policy is added by mistake.

alter table public.strategies enable row level security;

-- Read policy: built-in patterns are globally readable to signed-in users;
-- analyst-sourced rows are visible only to the owning user.
drop policy if exists "strategies - read own or builtin" on public.strategies;
create policy "strategies - read own or builtin" on public.strategies
    for select
    to authenticated
    using (analyst_id is null or auth.uid() = user_id);

-- No insert/update/delete policy on purpose: writes are performed by the
-- FastAPI backend via the service_role key, which bypasses RLS.

-- Remove the Supabase default write grants on this table so that even if a
-- future change weakened RLS, the anon/authenticated PostgREST roles still
-- could not mutate it.
revoke insert, update, delete on public.strategies from anon, authenticated;
