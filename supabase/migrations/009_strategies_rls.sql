-- Strategies — enable Row Level Security and restrict writes.
--
-- 003_strategies.sql originally created public.strategies without RLS,
-- on the assumption it would hold only shared read-only knowledge and
-- never be written from the frontend. 004_fact_ledger.sql later added
-- analyst_id, source_url and user_id columns and the backend now writes
-- per-tenant analyst-sourced strategy rows into it (see app/store.py:
-- save_analyst_strategy / get_analyst_strategies).
--
-- The table therefore stores per-user data, but — unlike every other
-- per-user table in this project (connected_accounts, fact_ledger,
-- ingested_videos, chat_sessions, chat_messages, broker_credentials) —
-- it had no database-level access control. With Supabase's default
-- public-schema grants, this leaves the PostgREST endpoint reachable
-- by the anon role (whose JWT ships in the browser bundle) for both
-- read and write.
--
-- This migration:
--   1. Enables RLS on public.strategies.
--   2. Allows authenticated users to SELECT built-in rows
--      (analyst_id is null) and their own analyst-sourced rows
--      (auth.uid() = user_id).
--   3. Creates no INSERT/UPDATE/DELETE policy — the backend writes via
--      the service_role client, which bypasses RLS.
--   4. Revokes INSERT/UPDATE/DELETE on public.strategies from the anon
--      and authenticated roles so direct PostgREST writes are rejected
--      at the grant layer too.
--   5. Installs a trigger guard that makes built-in rows
--      (analyst_id is null) immutable at the database level. Modifying
--      or deleting a built-in row requires an explicit
--      `set local app.allow_builtin_strategy_write = 'on'` inside a
--      service_role transaction (used only for schema maintenance).

alter table public.strategies enable row level security;

-- Read access: built-in patterns are shared knowledge; analyst-sourced
-- strategies are per-user and must only be visible to their owner.
drop policy if exists "strategies - read built-in" on public.strategies;
create policy "strategies - read built-in" on public.strategies
    for select
    to authenticated
    using (analyst_id is null);

drop policy if exists "strategies - read own analyst rows" on public.strategies;
create policy "strategies - read own analyst rows" on public.strategies
    for select
    to authenticated
    using (auth.uid() = user_id);

-- No INSERT/UPDATE/DELETE policy is created: with RLS enabled and no
-- permissive policy, every write attempted by anon/authenticated is
-- denied. The backend uses the service_role client, which bypasses RLS.

-- Belt-and-braces: explicitly drop the default public-schema write
-- grants so a direct PostgREST write is refused at the grant layer too.
revoke insert, update, delete on public.strategies from anon, authenticated;

-- ============================================================
-- Protect built-in (seeded) strategy rows from modification
-- ============================================================
-- Even the service_role client should not silently rewrite the 25
-- seeded pattern interpretations that every tenant's analysis consumes
-- (app/tools/candle_patterns.py renders `interpretation`/`stance_hint`
-- into pattern-tool output). Modifications/deletions of built-in rows
-- (analyst_id is null) are blocked unless the caller explicitly opts
-- in by setting `app.allow_builtin_strategy_write` to 'on' within the
-- transaction — a conscious maintenance action, not an app-code write.

create or replace function public.strategies_protect_builtin()
returns trigger
language plpgsql
as $fn$
declare
    override text := current_setting('app.allow_builtin_strategy_write', true);
begin
    if override is not null and lower(override) in ('on', 'true', '1') then
        if tg_op = 'DELETE' then
            return old;
        end if;
        return new;
    end if;

    if tg_op = 'DELETE' then
        if old.analyst_id is null then
            raise exception
              'built-in strategy rows (analyst_id is null) are immutable';
        end if;
        return old;
    end if;

    -- UPDATE: block if the row was or becomes a built-in row.
    if old.analyst_id is null or new.analyst_id is null then
        raise exception
          'built-in strategy rows (analyst_id is null) are immutable';
    end if;
    return new;
end;
$fn$;

drop trigger if exists strategies_protect_builtin_trg on public.strategies;
create trigger strategies_protect_builtin_trg
    before update or delete on public.strategies
    for each row execute function public.strategies_protect_builtin();
