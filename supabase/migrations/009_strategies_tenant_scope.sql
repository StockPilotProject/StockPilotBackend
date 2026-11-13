-- Strategies table: tenant-scoped uniqueness + built-in immutability
--
-- Fixes: a global unique(name) on public.strategies let any authenticated user
-- overwrite built-in pattern rows (e.g. 'Hammer') or another tenant's row via
-- an upsert whose conflict key was just `name`. Those rows feed the candle
-- pattern tool for every user, so a single colliding ingest-LLM output could
-- poison trading guidance cross-tenant.
--
-- Changes:
--   1. Drop the global unique(name) constraint/index.
--   2. Introduce tenant-scoped uniqueness via two partial unique indexes:
--        - built-ins:  one row per name where user_id/analyst_id are NULL
--        - analyst:    unique(user_id, analyst_id, name)
--   3. Trigger: built-in rows (analyst_id IS NULL AND user_id IS NULL) are
--      immutable and cannot be deleted; analyst-sourced rows cannot have
--      their owner (user_id/analyst_id) reassigned on update.

begin;

-- 1. Drop legacy single-column unique on name.
alter table public.strategies drop constraint if exists strategies_name_key;
drop index if exists public.strategies_name_key;

-- 2. Scoped uniqueness.
create unique index if not exists strategies_builtin_name_uniq
    on public.strategies (name)
    where analyst_id is null and user_id is null;

create unique index if not exists strategies_tenant_analyst_name_uniq
    on public.strategies (user_id, analyst_id, name)
    where analyst_id is not null and user_id is not null;

-- 3. Immutability + ownership-pinning trigger.
create or replace function public.strategies_guard() returns trigger
language plpgsql as $func$
begin
    if tg_op = 'DELETE' then
        if old.analyst_id is null and old.user_id is null then
            raise exception 'strategies: built-in rows are immutable (delete denied)'
                using errcode = '42501';
        end if;
        return old;
    end if;

    if tg_op = 'UPDATE' then
        if old.analyst_id is null and old.user_id is null then
            raise exception 'strategies: built-in rows are immutable (update denied)'
                using errcode = '42501';
        end if;
        if new.user_id is distinct from old.user_id then
            raise exception 'strategies: user_id cannot be reassigned on update'
                using errcode = '42501';
        end if;
        if new.analyst_id is distinct from old.analyst_id then
            raise exception 'strategies: analyst_id cannot be reassigned on update'
                using errcode = '42501';
        end if;
        return new;
    end if;

    return new;
end;
$func$;

drop trigger if exists strategies_guard_trg on public.strategies;
create trigger strategies_guard_trg
    before update or delete on public.strategies
    for each row execute function public.strategies_guard();

commit;
