-- Stance (buy/hold/sell) removed — StockChat presents evaluation context,
-- not trading recommendations. Users decide for themselves.
alter table evaluations drop column if exists stance;
