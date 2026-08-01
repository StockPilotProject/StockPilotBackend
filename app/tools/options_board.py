"""
Live options-insights board: high open-interest / high-volume contracts for
one underlying, expiring the nearest monthly (3rd-Friday) date.

Personal, account-gated feature (docs/trades-execution-design.md, TC-21 in
docs/research-test-log.md). Sourced live from Robinhood on every call via the
stored encrypted refresh token (app/broker_crypto.py) -- no snapshot/cache.
No order tools are imported anywhere in this module.
"""
import datetime
import logging
import re

from langchain_core.tools import tool

from app import store, broker_crypto
from app.brokers import robinhood
from app.models.options_board import OptionsBoard, OptionContractSummary

logger = logging.getLogger(__name__)

MIN_OPEN_INTEREST = 1000
MIN_VOLUME = 1000
TOP_N = 5

_OPTIONS_RE = re.compile(r"\boptions?\b", re.IGNORECASE)


def wants_options_board(message: str) -> bool:
    """True if the message is asking about options for a stock. Used to
    short-circuit straight to the template-rendered board (no LLM prose) for
    the gated user -- see app/api/intent.py."""
    return bool(_OPTIONS_RE.search(message or ""))


def _third_friday(year: int, month: int) -> datetime.date:
    d = datetime.date(year, month, 1)
    fridays = 0
    while True:
        if d.weekday() == 4:  # Monday=0 .. Friday=4
            fridays += 1
            if fridays == 3:
                return d
        d += datetime.timedelta(days=1)


def _nearest_third_friday(today: datetime.date | None = None) -> datetime.date:
    today = today or datetime.date.today()
    candidate = _third_friday(today.year, today.month)
    if candidate < today:
        year, month = (today.year, today.month + 1) if today.month < 12 else (today.year + 1, 1)
        candidate = _third_friday(year, month)
    return candidate


def _closest_listed_expiration(target: datetime.date, listed: list[str]) -> str | None:
    """Prefer an exact match; fall back to the closest listed date (e.g. a
    holiday shift) rather than failing outright."""
    if not listed:
        return None
    target_iso = target.isoformat()
    if target_iso in listed:
        return target_iso
    dates = [datetime.date.fromisoformat(d) for d in listed]
    return min(dates, key=lambda d: abs((d - target).days)).isoformat()


def fetch_options_board(user_id: str, ticker: str, requested_expiration: str | None = None) -> OptionsBoard:
    """requested_expiration: an ISO YYYY-MM-DD the user asked for (e.g. "options for
    AAPL expiring August 31st"); falls back to the nearest monthly 3rd Friday when
    omitted. Either way, resolved against the actually-listed expirations -- an
    exact match if one exists, else the closest listed date."""
    ticker = ticker.upper().strip()
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()

    cred = store.get_broker_credential(user_id, "robinhood")
    if not cred:
        logger.info("Options board | user=%s ticker=%s: no stored Robinhood credential",
                    user_id[:8] if user_id else "anon", ticker)
        return OptionsBoard(
            ticker=ticker, valid=False,
            message="Robinhood isn't connected -- connect it from Settings first.",
            fetched_at=now,
        )

    try:
        refresh_token = broker_crypto.decrypt(cred["encrypted_refresh_token"])
        token = robinhood.refresh_access_token(refresh_token)
        access_token = token["access_token"]
        new_refresh = token.get("refresh_token")
        if new_refresh and new_refresh != refresh_token:
            store.save_broker_credential(
                user_id, "robinhood", broker_crypto.encrypt(new_refresh), token.get("scope"),
            )

        chains = robinhood.get_option_chains(access_token, ticker)
        if not chains:
            return OptionsBoard(ticker=ticker, valid=False,
                                 message=f"No options chain found for {ticker}.", fetched_at=now)
        listed_expirations = chains[0].get("expiration_dates", [])

        target = None
        if requested_expiration:
            try:
                target = datetime.date.fromisoformat(requested_expiration)
            except ValueError:
                logger.warning("Options board | ticker=%s: unparseable requested_expiration=%r, "
                                "falling back to nearest 3rd Friday", ticker, requested_expiration)
        if target is None:
            target = _nearest_third_friday()
        expiration = _closest_listed_expiration(target, listed_expirations)
        if not expiration:
            return OptionsBoard(ticker=ticker, valid=False,
                                 message=f"No listed expirations found for {ticker}.", fetched_at=now)

        instruments = robinhood.get_option_instruments(access_token, ticker, expiration)
        if not instruments:
            return OptionsBoard(ticker=ticker, valid=False, expiration=expiration,
                                 requested_expiration=requested_expiration,
                                 message=f"No contracts found for {ticker} expiring {expiration}.",
                                 fetched_at=now)

        by_id = {i["id"]: i for i in instruments if i.get("id")}
        quotes = robinhood.get_option_quotes(access_token, list(by_id.keys()))

        contracts: list[OptionContractSummary] = []
        for r in quotes:
            q = r.get("quote") or {}
            inst = by_id.get(q.get("instrument_id"))
            if not inst:
                continue
            open_interest = q.get("open_interest")
            volume = q.get("volume")
            if open_interest is None or volume is None:
                continue
            if open_interest <= MIN_OPEN_INTEREST or volume <= MIN_VOLUME:
                continue
            contracts.append(OptionContractSummary(
                contract_type=inst["type"],
                strike=float(inst["strike_price"]),
                expiration=inst["expiration_date"],
                open_interest=int(open_interest),
                volume=int(volume),
                bid=float(q["bid_price"]) if q.get("bid_price") is not None else None,
                ask=float(q["ask_price"]) if q.get("ask_price") is not None else None,
                last=float(q["mark_price"]) if q.get("mark_price") is not None else None,
            ))

        contracts.sort(key=lambda c: (c.volume, c.open_interest), reverse=True)
        top = contracts[:TOP_N]

        message = None
        if not top:
            message = (
                f"No {ticker} contracts expiring {expiration} have both open interest "
                f"and volume above {MIN_OPEN_INTEREST}."
            )

        logger.info(
            "Options board | user=%s ticker=%s expiration=%s contracts_seen=%d top=%d",
            user_id[:8] if user_id else "anon", ticker, expiration, len(contracts), len(top),
        )
        return OptionsBoard(
            ticker=ticker, expiration=expiration, requested_expiration=requested_expiration,
            contracts=top, message=message, fetched_at=now,
        )
    except robinhood.RobinhoodToolError as e:
        logger.error("Options board fetch failed | user=%s ticker=%s err=%s", user_id, ticker, e)
        return OptionsBoard(ticker=ticker, valid=False,
                             message=f"Robinhood options lookup failed: {e}", fetched_at=now)


def _fmt_price(v: float | None) -> str:
    return f"{v:.2f}" if v is not None else "—"


def format_options_board(board: OptionsBoard) -> str:
    # Note when the resolved expiration differs from what the user actually asked
    # for (e.g. they named a weekend/holiday date with no listed contracts) --
    # without this, silently substituting a nearby date reads as a wrong answer.
    substitution_note = ""
    if board.requested_expiration and board.expiration and board.requested_expiration != board.expiration:
        substitution_note = (
            f" (you asked about {board.requested_expiration}, which isn't a listed "
            f"expiration -- showing the closest one, {board.expiration}, instead)"
        )

    # Always ticker-prefixed, and the ticker itself stays outside any markdown
    # markup, so downstream per-ticker matching
    # (app/agents/detail_extraction.py::extract_options_board) can find this
    # output the same way it finds every other per-ticker tool.
    if not board.contracts:
        return f"{board.ticker}: " + (board.message or "no options data available.") + substitution_note

    lines = [
        f"{board.ticker} options expiring **{board.expiration}**{substitution_note} — top "
        f"{len(board.contracts)} by volume & open interest "
        f"(filtered to OI > {MIN_OPEN_INTEREST:,} and volume > {MIN_VOLUME:,}):",
        "",
        "| Type | Strike | Volume | Open Interest | Bid | Ask | Mark |",
        "|---|---|---|---|---|---|---|",
    ]
    for c in board.contracts:
        lines.append(
            f"| {c.contract_type.upper()} | ${c.strike:g} | {c.volume:,} | {c.open_interest:,} "
            f"| {_fmt_price(c.bid)} | {_fmt_price(c.ask)} | {_fmt_price(c.last)} |"
        )
    return "\n".join(lines)


def make_options_board_tool(user_id: str):
    """Per-user options-board tool. Only ever added to a tool list when
    app.config.is_trades_user(user_id) is true -- for every other user this
    tool simply does not exist, same pattern as make_analyst_facts_tool."""

    @tool
    def get_options_board(ticker: str, expiration_date: str | None = None) -> str:
        """Live Robinhood options data for a ticker: the top 5 contracts (both
        calls and puts) filtered to open interest > 1000 and volume > 1000, sorted
        highest to lowest by volume then open interest. expiration_date is an
        optional ISO YYYY-MM-DD if the user named a specific date/expiration
        (resolve "August 31st", "08/31", bare "31", etc. against today's date
        yourself before calling) -- omit it to default to the nearest monthly
        3rd-Friday date. Call this when the user asks about options, open
        interest, or volume for a specific stock. This is a data listing, not a
        trade recommendation."""
        try:
            return format_options_board(fetch_options_board(user_id, ticker, requested_expiration=expiration_date))
        except Exception as e:
            logger.error("get_options_board tool error | ticker=%s err=%s", ticker, e)
            return f"{ticker}: options board error: {e}"

    return get_options_board
