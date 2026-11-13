-- Add expiry/last-used tracking to broker_credentials so dormant Robinhood
-- grants can be aged out and best-effort revoked upstream (see
-- app/store.py::purge_and_revoke_expired_broker_credentials and
-- docs/trades-execution-design.md). Previously the row had `created_at`
-- only, which meant a refresh token stored once was retained for the
-- lifetime of the account even if the user never used the options
-- feature again.

alter table public.broker_credentials
    add column if not exists last_used_at timestamptz,
    add column if not exists expires_at   timestamptz;

-- Backfill: for existing rows, treat creation time as last_used_at and set
-- expires_at = created_at + 90 days so the purge job has a well-defined
-- deadline for every row from day one.
update public.broker_credentials
    set last_used_at = coalesce(last_used_at, created_at),
        expires_at   = coalesce(expires_at, created_at + interval '90 days');

-- Index to make the purge-and-revoke scan cheap.
create index if not exists broker_credentials_expires_at_idx
    on public.broker_credentials (expires_at);
