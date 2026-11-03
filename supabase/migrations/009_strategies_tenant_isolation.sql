-- Strategies tenant isolation + RLS backstop.
-- Context:
--   Before this migration, public.strategies had a single global UNIQUE(name)
--   constraint (003_strategies.sql:7) and no RLS. save_analyst_strategy()
--   upserted LLM-extracted, analyst-sourced rows with on_conflict="name", so
--   any authenticated tenant could overwrite a seeded shared pattern row
--   (e.g. 'Hammer') for every other tenant via a crafted YouTube transcript.
--
-- This migration makes the write-side tenant-scoped and adds RLS as a backstop.
-- The application-layer fix (app/store.py: validate + reject reserved names +
-- on_conflict="user_id,analyst_id,name") is the primary gate; this migration
-- makes the database refuse the vulnerable write even if that gate regresses.

-- 1) Drop the global UNIQUE(name) that let one tenant collide with built-in seeds.
alter table public.strategies drop constraint if exists strategies_name_key;

-- 2) Keep built-in seed names globally unique (one 'Hammer' built-in across the whole table).
--    analyst_id IS NULL identifies the built-in, read-only, shared rows.
create unique index if not exists strategies_builtin_name_unique
    on public.strategies (name)
    where analyst_id is null;

-- 3) Make analyst-sourced strategies unique per (user_id, analyst_id, name) so
--    different tenants ingesting the same name produce separate rows, and
--    on_conflict="user_id,analyst_id,name" cannot cross tenants.
create unique index if not exists strategies_analyst_name_unique
    on public.strategies (user_id, analyst_id, name)
    where analyst_id is not null;

-- 4) Hard rule: an analyst-sourced row must carry both user_id and analyst_id.
--    This prevents an upsert from writing an unattributed row that could later
--    be mistaken for a built-in seed.
alter table public.strategies
    drop constraint if exists strategies_analyst_attribution_consistent;
alter table public.strategies
    add constraint strategies_analyst_attribution_consistent
    check (
        (analyst_id is null and user_id is null and source_url is null)
        or (analyst_id is not null and user_id is not null)
    );

-- 5) Reserve the built-in seed names: no analyst-sourced row may use a name
--    that is (or could become) a built-in. This is enforced in the application
--    (app/store.py _RESERVED_STRATEGY_NAMES) and here as a DB backstop by
--    disallowing an analyst row whose name matches an existing built-in row.
--    A trigger is used because the check needs a correlated subquery.
create or replace function public.strategies_block_builtin_name_collision()
returns trigger
language plpgsql
as $$
begin
    if new.analyst_id is not null then
        if exists (
            select 1 from public.strategies s
            where s.analyst_id is null
              and s.name = new.name
        ) then
            raise exception
                'analyst-sourced strategy name % collides with a built-in pattern',
                new.name
                using errcode = 'check_violation';
        end if;
    end if;
    return new;
end;
$$;

drop trigger if exists trg_strategies_block_builtin_collision on public.strategies;
create trigger trg_strategies_block_builtin_collision
    before insert or update on public.strategies
    for each row execute function public.strategies_block_builtin_name_collision();

-- 6) Enable RLS as a backstop. The backend uses the service_role client which
--    bypasses RLS, so the primary access control is still application-layer
--    user_id scoping (see app/store.py). RLS here protects against (a) a
--    future direct-from-frontend read with the anon key, and (b) an accidental
--    service_role bypass regression on tenant isolation.
alter table public.strategies enable row level security;

-- Read: anyone authenticated can read built-in (shared) rows; tenants can read
-- only their own analyst-sourced rows.
drop policy if exists "strategies_read_builtin" on public.strategies;
create policy "strategies_read_builtin" on public.strategies
    for select
    using (analyst_id is null);

drop policy if exists "strategies_read_own_analyst" on public.strategies;
create policy "strategies_read_own_analyst" on public.strategies
    for select
    using (analyst_id is not null and auth.uid() = user_id);

-- Writes from the anon/authenticated roles are not allowed at all. Only the
-- service_role (backend) may write, and even then only via the validated
-- store.save_analyst_strategy() path. We revoke write privileges from the
-- anon/authenticated roles explicitly as defense-in-depth.
revoke insert, update, delete on public.strategies from anon;
revoke insert, update, delete on public.strategies from authenticated;
-- service_role keeps full access (it is the backend's identity).
