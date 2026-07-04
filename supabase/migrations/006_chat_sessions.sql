-- Chat session history — persists chat messages across navigation/reload so
-- the frontend no longer loses history when ChatPage unmounts (React Router).

create table if not exists public.chat_sessions (
    id                 uuid primary key default gen_random_uuid(),
    user_id            uuid not null references auth.users(id) on delete cascade,
    title              text,
    conversation_state jsonb not null default '{}'::jsonb,
    created_at         timestamptz default now(),
    updated_at         timestamptz default now()
);

create index if not exists idx_chat_sessions_user
    on public.chat_sessions (user_id, updated_at desc);

-- seq (not created_at) is the sort key — timestamp resolution isn't a safe
-- ordering guarantee for rapid-fire inserts within the same request/turn.
create table if not exists public.chat_messages (
    id         uuid primary key default gen_random_uuid(),
    session_id uuid not null references public.chat_sessions(id) on delete cascade,
    user_id    uuid not null references auth.users(id) on delete cascade,
    seq        bigserial,
    type       text not null,
    content    jsonb not null default '{}'::jsonb,
    created_at timestamptz default now()
);

create index if not exists idx_chat_messages_session
    on public.chat_messages (session_id, seq);

alter table public.chat_sessions enable row level security;
alter table public.chat_messages enable row level security;

create policy "own chat sessions - all" on public.chat_sessions
    for all using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own chat messages - all" on public.chat_messages
    for all using (auth.uid() = user_id) with check (auth.uid() = user_id);
