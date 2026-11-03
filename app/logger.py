import logging
import sys
from datetime import datetime, timezone

from app.log_redaction import SecretRedactionFilter


class StockPilotFormatter(logging.Formatter):
    LEVEL_COLORS = {
        "DEBUG":    "\033[36m",   # cyan
        "INFO":     "\033[32m",   # green
        "WARNING":  "\033[33m",   # yellow
        "ERROR":    "\033[31m",   # red
        "CRITICAL": "\033[35m",   # magenta
    }
    RESET = "\033[0m"
    DIM   = "\033[2m"

    def format(self, record: logging.LogRecord) -> str:
        color = self.LEVEL_COLORS.get(record.levelname, "")
        ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
        level = f"{color}{record.levelname:<8}{self.RESET}"
        name  = f"{self.DIM}[{record.name}]{self.RESET}"
        msg   = record.getMessage()

        line = f"{self.DIM}{ts}{self.RESET} {level} {name} {msg}"

        if record.exc_info:
            # Only show the last line of the traceback (the actual error)
            import traceback
            tb_lines = traceback.format_exception(*record.exc_info)
            last_line = tb_lines[-1].strip()
            line += f"\n          {self.DIM}{last_line}{self.RESET}"

        return line


def setup_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(StockPilotFormatter())
    # Redact `key=` and token-shaped query parameters from every log record
    # before any handler sees it (defence-in-depth: upstream library exceptions
    # like googleapiclient HttpError embed the full request URI, which carries
    # the developer key as `key=...`).
    handler.addFilter(SecretRedactionFilter())

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    root.handlers.clear()
    root.addHandler(handler)
    root.addFilter(SecretRedactionFilter())

    # Quiet noisy third-party loggers
    for noisy in ("httpx", "httpcore", "urllib3", "yfinance", "peewee",
                  "uvicorn.access", "langchain", "langchain_core"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    # Keep uvicorn server events (startup/shutdown)
    logging.getLogger("uvicorn").setLevel(logging.INFO)
    logging.getLogger("uvicorn.error").setLevel(logging.INFO)
