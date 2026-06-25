-- Broker portfolio sync — run in Supabase SQL Editor
--
-- Adds:
--   - holdings.source        : 'manual' or 'broker:<name>'
--   - connected_accounts      : which brokers a user has connected

-- ============================================================
-- Tag where each holding came from
-- ============================================================
alter table public.holdings
    add column if not exists source text not null default 'manual';

-- ============================================================
-- connected_accounts — one row per (user, broker)
-- ============================================================
create table if not exists public.connected_accounts (
    id          uuid primary key default gen_random_uuid(),
    user_id     uuid not null references auth.users(id) on delete cascade,
    broker      text not null,
    status      text not null default 'connected'
                check (status in ('connected', 'error', 'disconnected')),
    last_synced timestamptz,
    created_at  timestamptz default now(),
    unique (user_id, broker)
);

alter table public.connected_accounts enable row level security;

drop policy if exists "own accounts - all" on public.connected_accounts;
create policy "own accounts - all" on public.connected_accounts
    for all using (auth.uid() = user_id) with check (auth.uid() = user_id);
