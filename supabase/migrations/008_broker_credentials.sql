-- Encrypted broker credentials — run in Supabase SQL Editor
--
-- Backs the personal, account-gated options-insights feature (see
-- docs/trades-execution-design.md §5): a Robinhood OAuth refresh token,
-- encrypted app-side (app/broker_crypto.py) before it ever reaches this
-- table. This is a deliberate, scoped exception to the ephemeral-token
-- principle used everywhere else (holdings sync stays ephemeral).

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
