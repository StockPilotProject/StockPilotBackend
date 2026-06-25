-- Isolate manual vs broker holdings so broker sync can NEVER destroy manual data.
--
-- Problem: the original unique(user_id, ticker) forced manual and broker holdings
-- for the same ticker to share one row. Connecting a broker converted a manual
-- holding to broker source; disconnecting then deleted it. Data loss.
--
-- Fix: unique(user_id, ticker, source). Manual and broker holdings coexist as
-- independent rows; broker ops only ever touch broker-sourced rows.

alter table public.holdings
    drop constraint if exists holdings_user_id_ticker_key;

alter table public.holdings
    add constraint holdings_user_ticker_source_key unique (user_id, ticker, source);
