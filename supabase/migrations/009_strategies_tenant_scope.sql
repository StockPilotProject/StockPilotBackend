-- Tenant-scope the strategies table so analyst-sourced rows cannot overwrite
-- the shared built-in pattern rows or another tenant's rows via a globally
-- unique name upsert key.
--
-- Before this migration:
--   003_strategies.sql declared "name text not null unique" and seeded 25
--     built-in rows.
--   004_fact_ledger.sql bolted user_id/analyst_id/source_url onto that same
--     shared table, so per-tenant rows still shared the global name key.
--   save_analyst_strategy upserted with on_conflict=name, letting any
--     authenticated tenant replace a built-in row interpretation,
--     stance_hint, user_id via an attacker-authored YouTube transcript.
--
-- After this migration:
--   Built-in rows (user_id is null) remain globally unique by name via a
--     partial unique index; user rows live in a (user_id, name) namespace.
--   User writes can never collide with a built-in row (null is not equal to
--     null in a unique index) or with another tenants row.
--   RLS is enabled so a bug in server code cannot leak another tenants
--     analyst-sourced strategies.

-- 1) Drop the old global uniqueness on name (per-tenant rows now share names
--    legitimately -- two analysts can each teach a Momentum Breakout).
alter table public.strategies drop constraint if exists strategies_name_key;

-- 2) Preserve built-in uniqueness: at most one row per name among the seeded
--    (user_id is null) rows.
create unique index if not exists strategies_builtin_name_uniq
    on public.strategies (name)
    where user_id is null;

-- 3) Per-tenant uniqueness: one strategy per (user_id, name) pair for
--    analyst-sourced rows. This is the new upsert conflict key used by
--    store.save_analyst_strategy.
create unique index if not exists strategies_user_name_uniq
    on public.strategies (user_id, name)
    where user_id is not null;

-- 4) Belt-and-suspenders trigger: refuse any update that would re-point a
--    built-in row at a user, and refuse any write that tries to insert a
--    user row whose name collides with a built-in name.
create or replace function public.strategies_guard_builtins()
    returns trigger
    language plpgsql
as $fn$
begin
    if tg_op = 'UPDATE' then
        if old.user_id is null and (new.user_id is not null or new.name is distinct from old.name) then
            raise exception 'strategies: built-in rows (user_id is null) are read-only';
        end if;
    end if;
    if new.user_id is not null then
        if exists (
            select 1 from public.strategies b
            where b.user_id is null and b.name = new.name
        ) then
            raise exception 'strategies: name "%" is reserved for the built-in pattern library', new.name;
        end if;
    end if;
    return new;
end;
$fn$;

drop trigger if exists strategies_guard_builtins_trg on public.strategies;
create trigger strategies_guard_builtins_trg
    before insert or update on public.strategies
    for each row execute function public.strategies_guard_builtins();

-- 5) Enable RLS. The backend uses the service_role client (which bypasses RLS)
--    for all writes, so this is defence-in-depth. Users may read built-in rows
--    and their own rows.
alter table public.strategies enable row level security;

drop policy if exists "strategies read built-ins and own" on public.strategies;
create policy "strategies read built-ins and own" on public.strategies
    for select using (user_id is null or auth.uid() = user_id);

-- No insert/update/delete policies: all writes go through the service_role
-- client in store.save_analyst_strategy, which already scopes to a verified
-- user_id.
