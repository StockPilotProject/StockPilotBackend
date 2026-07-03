import { apiSend } from "./lib/client";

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
