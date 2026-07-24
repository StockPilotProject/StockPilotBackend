-- StockPilot database schema
-- Run this in Supabase Studio → SQL Editor → New Query → Run
--
-- Supabase provides auth.users automatically (managed by Supabase Auth).
-- We add our own tables that reference auth.users(id).

-- ============================================================
-- profiles — public-facing user data, 1:1 with auth.users
-- ============================================================
create table if not exists public.profiles (
    id          uuid primary key references auth.users(id) on delete cascade,
    email       text,
    name        text,
    picture_url text,
    created_at  timestamptz default now(),
    last_login_at timestamptz default now()
);

-- ============================================================
-- portfolios — one row per holding, per user
-- ============================================================
create table if not exists public.holdings (
    id         uuid primary key default gen_random_uuid(),
    user_id    uuid not null references auth.users(id) on delete cascade,
    ticker     text not null,
    shares     numeric not null,
    avg_cost   numeric,
    created_at timestamptz default now(),
    unique (user_id, ticker)
);

-- ============================================================
-- analyst_sources — analysts the user follows per platform
-- ============================================================
create table if not exists public.analyst_sources (
    id           uuid primary key default gen_random_uuid(),
    user_id      uuid not null references auth.users(id) on delete cascade,
    platform     text not null check (platform in ('youtube', 'twitter', 'instagram')),
    handle       text not null,
    url          text,
    last_fetched timestamptz,
    created_at   timestamptz default now(),
    unique (user_id, platform, handle)
);

-- ============================================================
-- evaluations — append-only log of every evaluation generated
-- This is the high-value history table (powers credibility scoring later)
-- ============================================================
create table if not exists public.evaluations (
    id           uuid primary key default gen_random_uuid(),
    user_id      uuid not null references auth.users(id) on delete cascade,
    ticker       text not null,
    stance       text not null check (stance in ('Hold', 'Sell', 'Buy More')),
    signal       text,
    reasoning    text,
    confidence   text check (confidence in ('low', 'medium', 'high')),
    source       text,
    context      text,            -- the input context (or YouTube summary)
    youtube_source text,          -- original URL if from a video
    generated_at timestamptz default now()
);

create index if not exists idx_evaluations_user_ticker
    on public.evaluations (user_id, ticker, generated_at desc);

-- ============================================================
-- Row Level Security — users can only see/modify their own data
-- ============================================================
alter table public.profiles        enable row level security;
alter table public.holdings        enable row level security;
alter table public.analyst_sources enable row level security;
alter table public.evaluations     enable row level security;

-- Profiles
create policy "own profile - select" on public.profiles
    for select using (auth.uid() = id);
create policy "own profile - update" on public.profiles
    for update using (auth.uid() = id);
create policy "own profile - insert" on public.profiles
    for insert with check (auth.uid() = id);

-- Holdings
create policy "own holdings - all" on public.holdings
    for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

-- Analyst sources
create policy "own analysts - all" on public.analyst_sources
    for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

-- Evaluations
create policy "own evaluations - all" on public.evaluations
    for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

-- ============================================================
-- Auto-create a profile row when a new auth user signs up
-- ============================================================
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer set search_path = public
as $$
begin
    insert into public.profiles (id, email, name, picture_url)
    values (
        new.id,
        new.email,
        coalesce(new.raw_user_meta_data->>'full_name', new.raw_user_meta_data->>'name'),
        new.raw_user_meta_data->>'avatar_url'
    )
    on conflict (id) do nothing;
    return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
    after insert on auth.users
    for each row execute function public.handle_new_user();

-- ============================================================
-- broker_credentials — encrypted OAuth refresh tokens (see
-- supabase/migrations/008_broker_credentials.sql for the full comment on
-- why this is a deliberate exception to the ephemeral-token principle)
-- ============================================================
create table if not exists public.broker_credentials (
    id                      uuid primary key default gen_random_uuid(),
    user_id                 uuid not null references auth.users(id) on delete cascade,
    broker                  text not null,
    encrypted_refresh_token text not null,
    scope                   text,
    created_at              timestamptz default now(),
    unique (user_id, broker)
);

alter table public.broker_credentials enable row level security;

drop policy if exists "own credentials - all" on public.broker_credentials;
create policy "own credentials - all" on public.broker_credentials
    for all using (auth.uid() = user_id) with check (auth.uid() = user_id);
