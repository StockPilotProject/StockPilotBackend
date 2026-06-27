import { apiSend } from "./lib/client";

export async function routeMessage({ message, history }) {
  return apiSend("/route", "POST", { message, history });
}

export async function evaluatePortfolio({ context }) {
  const data = await apiSend("/chat", "POST", { context });
  return {
    report: data.report,
    invalidTickers: data.invalid_tickers || [],
    youtubeSource: data.youtube_source || null,
  };
}
