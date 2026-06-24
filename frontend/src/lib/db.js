import { supabase } from "./supabase";

// ============================================================
// Holdings (portfolio)
// ============================================================
export async function fetchHoldings() {
  const { data, error } = await supabase
    .from("holdings")
    .select("ticker, shares, avg_cost")
    .order("created_at", { ascending: true });
  if (error) throw error;
  return data;
}

export async function addHolding({ ticker, shares, avg_cost }, userId) {
  const { data, error } = await supabase
    .from("holdings")
    .upsert(
      { user_id: userId, ticker, shares, avg_cost },
      { onConflict: "user_id,ticker" }
    )
    .select("ticker, shares, avg_cost")
    .single();
  if (error) throw error;
  return data;
}

export async function removeHolding(ticker) {
  const { error } = await supabase.from("holdings").delete().eq("ticker", ticker);
  if (error) throw error;
}

// ============================================================
// Analyst sources
// ============================================================
export async function fetchAnalysts() {
  const { data, error } = await supabase
    .from("analyst_sources")
    .select("id, platform, handle, url, created_at")
    .order("created_at", { ascending: true });
  if (error) throw error;
  return data;
}

export async function addAnalyst({ platform, handle, url }, userId) {
  const { data, error } = await supabase
    .from("analyst_sources")
    .insert({ user_id: userId, platform, handle, url })
    .select("id, platform, handle, url, created_at")
    .single();
  if (error) throw error;
  return data;
}

export async function removeAnalyst(id) {
  const { error } = await supabase.from("analyst_sources").delete().eq("id", id);
  if (error) throw error;
}

// ============================================================
// Evaluations (append-only history)
// ============================================================
export async function saveEvaluations(evaluations, { userId, context, youtubeSource }) {
  if (!evaluations?.length) return;
  const rows = evaluations.map((ev) => ({
    user_id: userId,
    ticker: ev.ticker,
    stance: ev.stance,
    signal: ev.signal,
    reasoning: ev.reasoning,
    confidence: ev.confidence,
    source: ev.source,
    context,
    youtube_source: youtubeSource || null,
    generated_at: ev.generated_at,
  }));
  const { error } = await supabase.from("evaluations").insert(rows);
  if (error) throw error;
}

export async function fetchRecentEvaluations(limit = 20) {
  const { data, error } = await supabase
    .from("evaluations")
    .select("ticker, stance, signal, reasoning, confidence, source, youtube_source, generated_at")
    .order("generated_at", { ascending: false })
    .limit(limit);
  if (error) throw error;
  return data;
}
