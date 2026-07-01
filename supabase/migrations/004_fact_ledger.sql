-- Fact Ledger — analyst claims about specific stocks, ingested from YouTube
-- Append-only. Future: add outcome_at + was_correct to close the loop.

create table if not exists public.fact_ledger (
    id            uuid primary key default gen_random_uuid(),
    user_id       uuid not null references auth.users(id) on delete cascade,
    analyst_id    uuid not null references public.analyst_sources(id) on delete cascade,
    ticker        text not null,
    claim         text not null,           -- what the analyst said about this stock
    claim_type    text not null check (claim_type in ('bullish', 'bearish', 'neutral')),
    source_url    text not null,           -- YouTube video URL
    video_title   text,
    published_at  timestamptz,             -- when the video was published
    ingested_at   timestamptz default now(),
    -- Future outcome tracking:
    -- outcome_at   timestamptz,
    -- was_correct  bool,
    -- outcome_note text
    unique (analyst_id, source_url, ticker) -- prevent duplicate ingestion
);

alter table public.fact_ledger enable row level security;
create policy "Users see own facts" on public.fact_ledger
    for all using (auth.uid() = user_id);

-- Track which videos have already been ingested per analyst
create table if not exists public.ingested_videos (
    id           uuid primary key default gen_random_uuid(),
    analyst_id   uuid not null references public.analyst_sources(id) on delete cascade,
    video_id     text not null,            -- YouTube video ID
    video_url    text not null,
    video_title  text,
    published_at timestamptz,
    ingested_at  timestamptz default now(),
    unique (analyst_id, video_id)
);

alter table public.ingested_videos enable row level security;
-- ingested_videos is system-managed; restrict to service_role only (no user policy needed)

-- Add analyst attribution columns to strategies (for analyst-sourced strategies)
alter table public.strategies
    add column if not exists analyst_id  uuid references public.analyst_sources(id),
    add column if not exists source_url  text,
    add column if not exists user_id     uuid references auth.users(id);
-- analyst_id null = built-in pattern; non-null = sourced from a specific analyst video
