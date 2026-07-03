-- Stance (buy/hold/sell) removed — StockPilot presents evaluation context,
-- not trading recommendations. Users decide for themselves.
alter table evaluations drop column if exists stance;
