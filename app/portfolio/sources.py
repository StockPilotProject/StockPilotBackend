from abc import ABC, abstractmethod
from app.models.portfolio import Holding


class PortfolioSource(ABC):
    """
    Pluggable source of a user's holdings.

    Every source normalizes to the same Holding shape so the rest of the
    app is source-agnostic. Implementations:
      - ManualSource        — user-entered (the existing default)
      - MockBrokerSource    — sample data for building/testing the sync flow
      - (future) SnapTradeSource, RobinhoodMCPSource — real brokers

    Read-only by design: holdings only, never trading.
    """

    name: str

    @abstractmethod
    def get_holdings(self) -> list[Holding]:
        ...


class ManualSource(PortfolioSource):
    """Holdings the user typed in. Not used for sync — here for completeness."""
    name = "manual"

    def get_holdings(self) -> list[Holding]:
        return []


class MockBrokerSource(PortfolioSource):
    """
    Returns a fixed sample portfolio, standing in for a real broker.
    Lets us build and test the entire connect → sync → display flow
    with zero vendor dependency. Swap for SnapTrade / Robinhood MCP later.
    """
    name = "mock"

    def get_holdings(self) -> list[Holding]:
        return [
            Holding(ticker="AAPL", shares=15, avg_cost=172.30),
            Holding(ticker="NVDA", shares=8, avg_cost=118.50),
            Holding(ticker="MSFT", shares=12, avg_cost=410.00),
            Holding(ticker="TSLA", shares=20, avg_cost=242.75),
        ]


# Registry of available broker sources (manual is handled separately)
_BROKER_SOURCES: dict[str, PortfolioSource] = {
    "mock": MockBrokerSource(),
}


def get_broker_source(broker: str) -> PortfolioSource:
    source = _BROKER_SOURCES.get(broker)
    if not source:
        raise ValueError(f"Unknown broker: {broker}")
    return source


def available_brokers() -> list[str]:
    return list(_BROKER_SOURCES.keys())
