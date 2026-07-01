import { apiGet, apiSend } from "./client";

// All data operations go through the backend. No direct Supabase data access.

// ---------------- Holdings ----------------
export async function fetchHoldings() {
  const { holdings } = await apiGet("/holdings");
  return holdings;
}

export async function addHolding({ ticker, shares, avg_cost }) {
  const { holding } = await apiSend("/holdings", "POST", { ticker, shares, avg_cost });
  return holding;
}

export async function removeHolding(ticker) {
  await apiSend(`/holdings/${encodeURIComponent(ticker)}`, "DELETE");
}

// ---------------- Analysts ----------------
export async function fetchAnalysts() {
  const { analysts } = await apiGet("/analysts");
  return analysts;
}

export async function addAnalyst({ platform, handle, url }) {
  const { analyst } = await apiSend("/analysts", "POST", { platform, handle, url });
  return analyst;
}

export async function removeAnalyst(id) {
  await apiSend(`/analysts/${encodeURIComponent(id)}`, "DELETE");
}

// ---------------- Sync ----------------
export async function syncAllAnalysts() {
  return apiSend("/sync/analysts", "POST");
}

export async function syncAnalyst(analystId) {
  return apiSend(`/sync/analysts/${encodeURIComponent(analystId)}`, "POST");
}

export async function getSyncStatus(analystId) {
  return apiGet(`/sync/analysts/${encodeURIComponent(analystId)}`);
}

// ---------------- Evaluations ----------------
export async function fetchRecentEvaluations(limit = 20) {
  const { evaluations } = await apiGet(`/evaluations?limit=${limit}`);
  return evaluations;
}
