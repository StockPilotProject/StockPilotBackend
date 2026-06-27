import { apiGet } from "./client";

export async function fetchCandles(ticker, { period = "6mo", interval = "1d" } = {}) {
  return apiGet(`/stock/${encodeURIComponent(ticker)}/candles?period=${period}&interval=${interval}`);
}
