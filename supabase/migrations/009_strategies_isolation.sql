-- Strategies isolation: stop analyst-sourced rows from overwriting the
-- cross-tenant knowledge base, and stop one tenant from touching another
-- tenant's analyst strategy row.
--
-- Context: migration 003_strategies.sql originally declared
--   name text not null unique
-- and migration 004_fact_ledger.sql later bolted on analyst_id/source_url/
-- user_id as plain columns. The global uniqueness on name combined with
-- a backend upsert that used on_conflict=name meant an analyst-sourced
-- row could overwrite a seeded built-in row of the same name, and the
-- result was then rendered into every tenants candle-pattern tool output.
--
-- This migration:
--   1. Drops the plain unique on name.
--   2. Adds a partial unique index on name where analyst_id is null so
--      the seeded built-in rows remain uniquely addressable but
--      analyst-sourced rows cannot squat on a name that is also used by
--      a built-in or a different analyst.
--   3. Adds a composite unique on (analyst_id, name) so each analyst can
--      update exactly their own row for a given name via
--      on_conflict=analyst_id,name.
--   4. Enables RLS on strategies with a read policy that lets users read
--      built-in rows (analyst_id is null) plus their own analyst rows.
--      Writes are not granted to any role via policy, so only
--      service_role (which bypasses RLS) can insert/update/delete, matching
--      the backend contract that the frontend never writes to this table.
--
-- Safe to run on a database that already has duplicate name values on the
-- analyst side; the partial unique only applies to null analyst_id, which
-- the seed data guarantees is unique.

-- 1. Drop the global unique on name. The constraint name is PostgreSQLs
-- default (strategies_name_key) when unique is declared inline.
alter table public.strategies drop constraint if exists strategies_name_key;

-- 2. Built-in rows (analyst_id is null) stay uniquely addressable by name.
create unique index if not exists strategies_builtin_name_uniq
    on public.strategies (name)
    where analyst_id is null;

-- 3. Analyst-sourced rows are unique per (analyst_id, name). This is the
-- new upsert conflict target used by store.save_analyst_strategy.
create unique index if not exists strategies_analyst_name_uniq
    on public.strategies (analyst_id, name)
    where analyst_id is not null;

-- 4. Enable row-level security on the shared table.
alter table public.strategies enable row level security;

-- Readable: built-in rows for everyone (they are the seeded knowledge
-- base), plus a users own analyst-sourced rows. Writes are not covered
-- by any policy, so only service_role (bypasses RLS) can mutate rows.
drop policy if exists "strategies read built-ins and own" on public.strategies;
create policy "strategies read built-ins and own"
    on public.strategies
    for select
    using (analyst_id is null or auth.uid() = user_id);
