import { apiGet, apiSend } from "./lib/client";

export async function searchStocks(query) {
  const data = await apiGet(`/stock/search?q=${encodeURIComponent(query)}`);
  return data.results;
}

export async function getAnalystDigest(analystName) {
  const qs = analystName ? `?analyst=${encodeURIComponent(analystName)}` : "";
  const data = await apiGet(`/analyst-digest${qs}`);
  return data.analysts;
}

export async function routeMessage({ message, state }) {
  return apiSend("/route", "POST", { message, state: state || {} });
}

export async function answerMessage({ message, history, state }) {
  const data = await apiSend("/answer", "POST", {
    message,
    history: history || [],
    state: state || {},
  });
  return data.answer;
}

export async function researchStock({ message, tickers, state }) {
  const data = await apiSend("/research", "POST", {
    message,
    state: { ...(state || {}), tickers },
  });
  return data.answer;
}

export async function getPortfolioSummary() {
  return apiGet("/portfolio-summary");
}

export async function evaluatePortfolio({ context, tickers }) {
  const data = await apiSend("/chat", "POST", { context, tickers });
  return {
    report: data.report,
    invalidTickers: data.invalid_tickers || [],
    youtubeSource: data.youtube_source || null,
  };
}
