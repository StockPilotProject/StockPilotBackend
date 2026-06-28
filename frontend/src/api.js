import { apiSend } from "./lib/client";

export async function routeMessage({ message, history }) {
  return apiSend("/route", "POST", { message, history });
}

export async function answerMessage({ message, history }) {
  const data = await apiSend("/answer", "POST", { message, history });
  return data.answer;
}

export async function evaluatePortfolio({ context, tickers }) {
  const data = await apiSend("/chat", "POST", { context, tickers });
  return {
    report: data.report,
    invalidTickers: data.invalid_tickers || [],
    youtubeSource: data.youtube_source || null,
  };
}
