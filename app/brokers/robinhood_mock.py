"""
Development mock for the Robinhood MCP — avoids re-running OAuth every time.

Seeded with real holdings captured from a live, validated connection. It produces
the exact raw MCP positions shape Robinhood returns and runs it through the SAME
parser (`_normalize_holdings`), so the mock faithfully exercises the real code path.

Enable with ROBINHOOD_MOCK=true (see app/api/broker.py).
"""
import json
from app.brokers.robinhood import _normalize_holdings

# (symbol, quantity, average_buy_price) — captured from a real Robinhood account.
_SEED = [
    ("MSFT", "25.000000", "401.70"),
    ("NAK", "150.000000", "0.75"),
    ("MVIS", "137.953321", "3.66"),
    ("AMZN", "8.000000", "195.50"),
    ("SNDL", "118.374670", "6.76"),
    ("COMS", "1.000000", "30.96"),
    ("NVDA", "36.771539", "113.99"),
    ("P", "20.000000", "58.40"),
    ("PYPL", "35.000000", "76.39"),
    ("GOOG", "5.000000", "149.02"),
    ("DOCS", "2.000000", "51.00"),
    ("QUBT", "357.000000", "12.23"),
    ("KD", "15.000000", "29.33"),
    ("STRL", "6.000000", "290.71"),
    ("TTAN", "42.000000", "96.95"),
    ("KLAR", "165.000000", "33.63"),
    ("LYFT", "50.000000", "19.52"),
    ("STN", "5.000000", "98.14"),
    ("U", "10.000000", "44.10"),
    ("USAR", "125.000000", "28.81"),
    ("SHOP", "25.000000", "115.03"),
    ("EMBJ", "35.000000", "59.23"),
    ("MOG.A", "10.000000", "315.00"),
    ("FPS", "19.000000", "61.33"),
    ("GLW", "9.000000", "180.44"),
    ("Q", "5.000000", "174.76"),
]


def _raw_positions() -> dict:
    """Mimic the raw MCP get_equity_positions result (content[0].text JSON)."""
    positions = [
        {"symbol": s, "quantity": q, "average_buy_price": a} for s, q, a in _SEED
    ]
    text = json.dumps({"data": {"positions": positions}})
    return {"content": [{"type": "text", "text": text}]}


def fetch_holdings_mock():
    """Return seeded holdings via the real parser path."""
    return _normalize_holdings(_raw_positions())
