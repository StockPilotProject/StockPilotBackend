-- Enable Row Level Security on public.strategies
--
-- Migration 003_strategies.sql created `strategies` without RLS on the
-- premise that it only held "shared read-only knowledge". Migration
-- 004_fact_ledger.sql invalidated that premise by adding `analyst_id`,
-- `source_url` and `user_id` columns, so the table now stores per-tenant,
-- analyst-attributed rows (written by app/store.py `save_analyst_strategy`
-- and read back per-tenant by `get_analyst_strategies`).
--
-- Because the Supabase project URL and `anon` key are shipped in the
-- frontend bundle, every row of this table was reachable from any
-- unauthenticated internet caller via PostgREST, bypassing the backend's
-- per-user predicates entirely (CWE-1220).
--
-- Fix:
--   * Enable RLS.
--   * Allow SELECT only on the shared built-in rows (user_id is null)
--     or the caller's own rows (auth.uid() = user_id).
--   * No INSERT/UPDATE/DELETE policy: all writes continue to go through
--     the service_role client in app/store.py, which bypasses RLS.
--   * Revoke INSERT/UPDATE/DELETE grants from the `anon` and
--     `authenticated` roles so client keys cannot mutate the shared
--     knowledge base even if a permissive policy is added later.

alter table public.strategies enable row level security;

drop policy if exists "read strategies" on public.strategies;
create policy "read strategies" on public.strategies
    for select using (user_id is null or auth.uid() = user_id);

-- Writes stay service-role only. Revoke mutation grants from client roles
-- so a loosened policy in the future cannot re-expose the table.
revoke insert, update, delete on public.strategies from anon, authenticated;
