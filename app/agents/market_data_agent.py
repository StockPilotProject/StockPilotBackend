import logging
import yfinance as yf
from app.graph.state import AgentState
from app.models.market_data import MarketData, NewsHeadline

logger = logging.getLogger(__name__)


def market_data_agent_node(state: AgentState) -> dict:
    tickers = state.get("tickers_of_interest", [])
    logger.info("MarketData start | fetching=%s", tickers)

    market_data = []
    invalid_tickers = []
    valid_tickers = []

    for ticker in tickers:
        try:
            info = yf.Ticker(ticker).info

            if not info.get("regularMarketPrice") and not info.get("currentPrice"):
                logger.warning("MarketData | %s — no price data (invalid ticker)", ticker)
                invalid_tickers.append(ticker)
                continue

            headlines = []
            try:
                news = yf.Ticker(ticker).news[:3]
                for item in news:
                    title = item.get("content", {}).get("title") or item.get("title", "")
                    publisher = item.get("content", {}).get("provider", {}).get("displayName") or item.get("publisher", "")
                    if title:
                        headlines.append(NewsHeadline(title=title, publisher=publisher))
            except Exception:
                pass

            md = MarketData(
                ticker=ticker,
                name=info.get("shortName") or info.get("longName"),
                current_price=info.get("currentPrice") or info.get("regularMarketPrice"),
                pe_ratio=info.get("trailingPE"),
                week_52_high=info.get("fiftyTwoWeekHigh"),
                week_52_low=info.get("fiftyTwoWeekLow"),
                market_cap=info.get("marketCap"),
                recent_headlines=headlines,
                valid=True,
            )
            logger.info("MarketData | %s — price=$%.2f pe=%.1f",
                        ticker, md.current_price or 0, md.pe_ratio or 0)
            market_data.append(md)
            valid_tickers.append(ticker)

        except Exception as e:
            logger.error("MarketData | %s — fetch failed: %s", ticker, e)
            invalid_tickers.append(ticker)

    logger.info("MarketData done | valid=%s invalid=%s", valid_tickers, invalid_tickers)
    return {
        "market_data": market_data,
        "tickers_of_interest": valid_tickers,
        "invalid_tickers": invalid_tickers,
    }
