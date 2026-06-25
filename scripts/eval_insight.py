import asyncio
from dotenv import load_dotenv
load_dotenv("/Users/mahesh/StockChat/.env")

from app.config import LLM
from app.graph.graph import build_graph
from app.models.portfolio import Portfolio, Holding

graph = build_graph(LLM)


async def run(context, tickers):
    pf = Portfolio(user_id="insight", holdings=[Holding(ticker=t, shares=10) for t in tickers])
    res = await graph.ainvoke({
        "user_id": "insight", "portfolio": pf, "context": context, "youtube_source": None,
        "tickers_of_interest": [], "market_data": [], "evaluations": [],
        "invalid_tickers": [], "messages": [],
    })
    print("\nCONTEXT:", context)
    print("relevant tickers:", res["tickers_of_interest"])
    for ev in res["evaluations"]:
        print(f"\n--- {ev.ticker} | {ev.stance} | confidence={ev.confidence}")
        print("signal:", ev.signal)
        print("reasoning:", ev.reasoning)
    print("=" * 70)


async def main():
    import sys
    scenario = sys.argv[1] if len(sys.argv) > 1 else "1"
    if scenario == "1":
        await run(
            "The Fed signaled rates will stay higher for longer. Growth and high-multiple "
            "tech are under pressure, while profitable mega-caps look more defensive.",
            ["NVDA", "PYPL", "MSFT"],
        )
    elif scenario == "2":
        await run(
            "NVIDIA reported blowout earnings, beating on data-center revenue with raised "
            "guidance on continued AI demand.",
            ["NVDA", "MSFT", "GOOG"],
        )
    elif scenario == "3":
        await run(
            "Crypto and high-beta speculative names are rallying hard on risk-on sentiment "
            "and falling yields.",
            ["SNDL", "QUBT", "SHOP"],
        )


if __name__ == "__main__":
    asyncio.run(main())
