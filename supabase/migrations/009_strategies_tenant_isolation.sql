-- Fix cross-tenant write on public.strategies.
--
-- Before this migration, the only uniqueness on public.strategies was
-- unique (name), which allowed save_analyst_strategy to overwrite:
--   (a) seeded built-in candlestick-pattern rows (analyst_id IS NULL), or
--   (b) another tenant's analyst-ingested row with the same name.
--
-- Changes:
--   1. Drop the global unique (name) constraint.
--   2. Partial unique index on (name) WHERE analyst_id IS NULL so built-in
--      rows stay globally unique and still upsertable by the seed script.
--   3. Partial unique index on (user_id, analyst_id, name) for
--      analyst-ingested rows so save_analyst_strategy can target
--      on_conflict = user_id,analyst_id,name safely per tenant.
--   4. Trigger that forbids UPDATE and DELETE on built-in rows
--      (OLD.analyst_id IS NULL) regardless of the client role. Seeding uses
--      INSERT ... ON CONFLICT DO NOTHING against the built-in partial index,
--      so DO UPDATE never fires for built-ins.

alter table public.strategies
    drop constraint if exists strategies_name_key;

create unique index if not exists strategies_builtin_name_key
    on public.strategies (name)
    where analyst_id is null;

create unique index if not exists strategies_tenant_name_key
    on public.strategies (user_id, analyst_id, name)
    where analyst_id is not null;

create or replace function public.strategies_block_builtin_mutation()
returns trigger
language plpgsql
as $$
begin
    if tg_op = 'DELETE' then
        if old.analyst_id is null then
            raise exception 'built-in strategies are immutable'
                using errcode = 'insufficient_privilege';
        end if;
        return old;
    elsif tg_op = 'UPDATE' then
        if old.analyst_id is null then
            raise exception 'built-in strategies are immutable'
                using errcode = 'insufficient_privilege';
        end if;
        return new;
    end if;
    return new;
end;
$$;

drop trigger if exists strategies_builtin_immutable on public.strategies;
create trigger strategies_builtin_immutable
    before update or delete on public.strategies
    for each row execute function public.strategies_block_builtin_mutation();
