-- Strategy Library — Phase 1: candlestick patterns
-- Shared knowledge table (not per-user). Seeded with 25 well-known patterns.
-- Future: expand with market-trend + VIX context columns for richer permutations.

create table if not exists public.strategies (
    id             uuid primary key default gen_random_uuid(),
    name           text not null unique,
    category       text not null check (category in ('single', 'double', 'triple')),
    candle_count   int  not null,               -- how many candles the pattern spans
    signal         text not null check (signal in ('bullish', 'bearish', 'neutral')),
    pattern_type   text not null check (pattern_type in ('reversal', 'continuation', 'indecision')),
    description    text not null,               -- what the shape looks like
    interpretation text not null,               -- what traders read into it
    stance_hint    text not null check (stance_hint in ('consider_buy', 'consider_sell', 'hold', 'watch')),
    reliability    text not null check (reliability in ('low', 'medium', 'high')),
    -- Future columns for permutation context:
    -- bullish_in_downtrend  bool, bearish_in_uptrend bool,
    -- vix_above_20_modifier text, market_trend_modifier text
    created_at     timestamptz default now()
);

-- NOTE: this table originally held only shared read-only pattern knowledge,
-- but migration 004_fact_ledger.sql adds analyst_id/source_url/user_id and
-- the backend now writes per-user analyst-sourced strategy rows here
-- (see app/store.py: save_analyst_strategy). Row Level Security and the
-- explicit grant lockdown for this table are therefore installed in
-- migration 009_strategies_rls.sql — built-in rows (analyst_id is null)
-- are world-readable to authenticated users; analyst-sourced rows are
-- scoped to their owner; all writes go through the service_role client.
-- Do not rely on the ordering of 003/004 to leave this table unprotected.

-- ============================================================
-- Seed: 25 well-known candlestick patterns
-- ============================================================

insert into public.strategies (name, category, candle_count, signal, pattern_type, description, interpretation, stance_hint, reliability) values

-- ── SINGLE CANDLE ──────────────────────────────────────────

('Doji',
 'single', 1, 'neutral', 'indecision',
 'Open and close are nearly equal, leaving a cross or plus shape. Wicks can be short or long.',
 'Market indecision — neither buyers nor sellers won the session. In isolation it means little; weight it against the surrounding trend. A doji after a long trend is a stronger warning of reversal.',
 'watch', 'low'),

('Dragonfly Doji',
 'single', 1, 'bullish', 'reversal',
 'Open, high, and close are all at or near the session high; a long lower wick extends below.',
 'Buyers rejected lower prices and pushed back to the open. Bullish reversal signal when it appears after a downtrend. The longer the lower wick relative to the range, the stronger the signal.',
 'watch', 'medium'),

('Gravestone Doji',
 'single', 1, 'bearish', 'reversal',
 'Open, low, and close are at or near the session low; a long upper wick extends above.',
 'Sellers rejected higher prices and pushed back to the open. Bearish reversal signal when it appears after an uptrend. Mirror image of the Dragonfly Doji.',
 'watch', 'medium'),

('Hammer',
 'single', 1, 'bullish', 'reversal',
 'Small real body near the top of the range, lower wick at least 2x the body, little or no upper wick. Appears after a downtrend.',
 'Sellers drove price down during the session but buyers stepped in and pushed it back up near the open. Strong reversal signal in a downtrend. Confirmation from the next candle strengthens the signal.',
 'consider_buy', 'high'),

('Hanging Man',
 'single', 1, 'bearish', 'reversal',
 'Same shape as a Hammer (small body at top, long lower wick) but appears after an uptrend.',
 'Although buyers recovered intraday, the fact that sellers could push price down sharply warns that buying momentum is fading. Bearish warning — wait for next-candle confirmation before acting.',
 'watch', 'medium'),

('Inverted Hammer',
 'single', 1, 'bullish', 'reversal',
 'Small real body near the bottom of the range, long upper wick at least 2x the body, little or no lower wick. Appears after a downtrend.',
 'Buyers attempted a rally during the session but were partly rejected. Still, the attempt signals potential reversal — buyers are showing up. Needs confirmation from the following candle.',
 'watch', 'medium'),

('Shooting Star',
 'single', 1, 'bearish', 'reversal',
 'Same shape as Inverted Hammer (small body at bottom, long upper wick) but appears after an uptrend.',
 'Buyers pushed price up sharply during the session but sellers drove it back down near the open. Classic bearish reversal signal in an uptrend. The larger the upper wick, the stronger the warning.',
 'consider_sell', 'high'),

('Bullish Marubozu',
 'single', 1, 'bullish', 'continuation',
 'Large bullish body with no upper or lower wick. Open equals the low, close equals the high.',
 'Buyers controlled the entire session with no pushback. Strong continuation signal in an uptrend; in a downtrend it may signal a trend change. Shows conviction and momentum.',
 'consider_buy', 'high'),

('Bearish Marubozu',
 'single', 1, 'bearish', 'continuation',
 'Large bearish body with no upper or lower wick. Open equals the high, close equals the low.',
 'Sellers controlled the entire session with no pushback. Strong continuation signal in a downtrend; in an uptrend it may signal a trend change. Shows conviction and momentum to the downside.',
 'consider_sell', 'high'),

('Spinning Top',
 'single', 1, 'neutral', 'indecision',
 'Small real body (bullish or bearish) with upper and lower wicks of roughly equal length.',
 'Neither buyers nor sellers dominated the session. Signals uncertainty and potential trend pause. More meaningful after a strong move — may precede consolidation or reversal.',
 'watch', 'low'),

-- ── DOUBLE CANDLE ──────────────────────────────────────────

('Bullish Engulfing',
 'double', 2, 'bullish', 'reversal',
 'Candle 1 is bearish. Candle 2 is bullish and its body fully contains candle 1''s body — opens at or below candle 1''s close, closes at or above candle 1''s open.',
 'Buyers overwhelmed sellers decisively. The second candle erases all of the prior session''s losses and more. One of the most reliable two-candle reversal signals. Stronger when the engulfing candle has high volume.',
 'consider_buy', 'high'),

('Bearish Engulfing',
 'double', 2, 'bearish', 'reversal',
 'Candle 1 is bullish. Candle 2 is bearish and its body fully contains candle 1''s body — opens at or above candle 1''s close, closes at or below candle 1''s open.',
 'Sellers overwhelmed buyers decisively. The second candle erases all of the prior session''s gains and more. Strong bearish reversal signal. More reliable with high volume on the bearish candle.',
 'consider_sell', 'high'),

('Bullish Harami',
 'double', 2, 'bullish', 'reversal',
 'Candle 1 is a large bearish candle. Candle 2 is a small bullish candle whose body is fully inside candle 1''s body.',
 'Selling pressure is losing force — the smaller second candle shows the bears couldn''t sustain momentum. Weaker than Bullish Engulfing; needs confirmation. Often signals consolidation before a reversal.',
 'watch', 'medium'),

('Bearish Harami',
 'double', 2, 'bearish', 'reversal',
 'Candle 1 is a large bullish candle. Candle 2 is a small bearish candle whose body is fully inside candle 1''s body.',
 'Buying pressure is losing force. The smaller second candle shows buyers couldn''t follow through. Weaker signal than Bearish Engulfing; look for confirmation in subsequent sessions.',
 'watch', 'medium'),

('Piercing Pattern',
 'double', 2, 'bullish', 'reversal',
 'Candle 1 is a large bearish candle. Candle 2 is bullish, opens below candle 1''s low, then closes above the midpoint (50%) of candle 1''s body.',
 'Buyers stepped in strongly after an initial gap down, recovering more than half of the prior session''s loss. Stronger signal as the second candle closes higher into candle 1''s body. Appears in downtrends.',
 'consider_buy', 'medium'),

('Dark Cloud Cover',
 'double', 2, 'bearish', 'reversal',
 'Candle 1 is a large bullish candle. Candle 2 is bearish, opens above candle 1''s high, then closes below the midpoint (50%) of candle 1''s body.',
 'Sellers rejected the gap-up open and drove price down through the prior session''s midpoint. Warning that the uptrend may be stalling. Deeper the close into candle 1''s body, stronger the signal.',
 'consider_sell', 'medium'),

('Tweezer Bottom',
 'double', 2, 'bullish', 'reversal',
 'Two consecutive candles with matching or very similar lows. Usually the first is bearish and the second bullish. Appears at the end of a downtrend.',
 'Price found the same support level on two consecutive sessions and rejected it both times. The matching lows show a floor is forming. Stronger at key support levels or after an extended downtrend.',
 'watch', 'medium'),

('Tweezer Top',
 'double', 2, 'bearish', 'reversal',
 'Two consecutive candles with matching or very similar highs. Usually the first is bullish and the second bearish. Appears at the end of an uptrend.',
 'Price hit the same resistance level on two consecutive sessions and was rejected both times. The matching highs show a ceiling is forming. Stronger at key resistance levels or after an extended uptrend.',
 'watch', 'medium'),

-- ── TRIPLE CANDLE ──────────────────────────────────────────

('Morning Star',
 'triple', 3, 'bullish', 'reversal',
 'Three candles: (1) large bearish candle, (2) small-bodied candle (bullish or bearish) that gaps down, (3) large bullish candle that closes above the midpoint of candle 1. Appears in a downtrend.',
 'The small middle candle shows sellers losing momentum; the strong third candle confirms buyers taking control. One of the most reliable bullish reversal patterns. The third candle''s close depth into candle 1 determines strength.',
 'consider_buy', 'high'),

('Evening Star',
 'triple', 3, 'bearish', 'reversal',
 'Three candles: (1) large bullish candle, (2) small-bodied candle that gaps up, (3) large bearish candle that closes below the midpoint of candle 1. Appears in an uptrend.',
 'The small middle candle shows buyers losing momentum at the top; the strong third candle confirms sellers taking control. Mirror image of the Morning Star. Reliable topping pattern.',
 'consider_sell', 'high'),

('Morning Doji Star',
 'triple', 3, 'bullish', 'reversal',
 'Like a Morning Star but the middle candle is specifically a Doji, showing complete indecision at the low.',
 'Stronger than the regular Morning Star because the Doji precisely captures the moment buyer and seller forces balanced — then the bullish third candle breaks the standoff decisively to the upside.',
 'consider_buy', 'high'),

('Evening Doji Star',
 'triple', 3, 'bearish', 'reversal',
 'Like an Evening Star but the middle candle is specifically a Doji, showing complete indecision at the high.',
 'Stronger than the regular Evening Star. The Doji at the top marks the precise balance point before sellers take over. High reliability as a topping signal in an established uptrend.',
 'consider_sell', 'high'),

('Three White Soldiers',
 'triple', 3, 'bullish', 'continuation',
 'Three consecutive large bullish candles, each opening within the prior candle''s body and closing higher than the prior close. Little or no upper wicks.',
 'Strong, sustained buying across three sessions — buyers are in control. Powerful continuation signal in an uptrend, or strong reversal signal after a downtrend. Watch for exhaustion if candles get progressively smaller.',
 'consider_buy', 'high'),

('Three Black Crows',
 'triple', 3, 'bearish', 'continuation',
 'Three consecutive large bearish candles, each opening within the prior candle''s body and closing lower than the prior close. Little or no lower wicks.',
 'Sustained selling across three sessions — sellers are in control. Powerful continuation signal in a downtrend, or strong reversal signal after an uptrend. One of the most reliable bearish patterns.',
 'consider_sell', 'high'),

('Three Inside Up',
 'triple', 3, 'bullish', 'reversal',
 'Candle 1: large bearish. Candle 2: small bullish inside candle 1 (Bullish Harami). Candle 3: bullish, closing above candle 1''s open — confirming the reversal.',
 'The Bullish Harami gets confirmed by the third candle. More reliable than the Harami alone because the third candle proves buyers followed through. Good entry signal for a trend reversal.',
 'consider_buy', 'high'),

('Three Inside Down',
 'triple', 3, 'bearish', 'reversal',
 'Candle 1: large bullish. Candle 2: small bearish inside candle 1 (Bearish Harami). Candle 3: bearish, closing below candle 1''s open — confirming the reversal.',
 'The Bearish Harami gets confirmed by the third candle. More reliable than the Harami alone. The third candle proves sellers followed through, making this a solid entry signal for a downside reversal.',
 'consider_sell', 'high');
