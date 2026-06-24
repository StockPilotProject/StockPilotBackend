import axios from "axios";

const client = axios.create({ baseURL: "/api" });

export async function evaluatePortfolio({ userId, context, portfolio }) {
  const { data } = await client.post("/chat", {
    user_id: userId,
    context,
    portfolio: {
      user_id: userId,
      holdings: portfolio,
    },
  });
  return {
    report: data.report,
    invalidTickers: data.invalid_tickers || [],
    youtubeSource: data.youtube_source || null,
  };
}
