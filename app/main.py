import os
from fastapi import FastAPI
from fastapi import Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.logger import setup_logging
from app.api.chat import router as chat_router
from app.api.broker import router as broker_router
from app.api.data import router as data_router
from app.api.market import router as market_router
from app.api.intent import router as intent_router
from app.api.sync import router as sync_router
from app.api.portfolio import router as portfolio_router
from app.api.sessions import router as sessions_router

setup_logging(level=os.getenv("LOG_LEVEL", "INFO"))

app = FastAPI(title="StockPilot", version="0.1.0")

# Frontend and backend are separate origins on GCP (e.g. Firebase Hosting +
# Cloud Run), so the browser needs an explicit CORS allow-list. Comma-separate
# multiple origins in CORS_ORIGINS for prod (custom domain, Cloud Run default
# URL, etc); defaults to the local Vite dev server.
_cors_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in _cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat_router, prefix="/api")
app.include_router(broker_router, prefix="/api")
app.include_router(data_router, prefix="/api")
app.include_router(market_router, prefix="/api")
app.include_router(intent_router, prefix="/api")
app.include_router(sync_router, prefix="/api")
app.include_router(portfolio_router, prefix="/api")
app.include_router(sessions_router, prefix="/api")


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    import logging
    import re
    import uuid
    logger = logging.getLogger("app.main")
    # Scrub `key=<secret>` query params (e.g. the server-side YouTube Data API
    # developer key embedded in googleapiclient.errors.HttpError messages)
    # before writing anything to the server log.
    scrubbed = re.sub(r"([?&])key=[^&\s\"'>]+", r"\1key=REDACTED", str(exc))
    error_id = uuid.uuid4().hex[:12]
    logger.exception(
        "Unhandled error on %s %s [error_id=%s]: %s",
        request.method, request.url.path, error_id, scrubbed,
    )
    # Never return raw upstream exception text to the client — it may embed
    # internal URLs or credentials. Return a stable generic message plus an
    # error id so operators can correlate the response with the log line.
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error", "error_id": error_id},
    )


@app.get("/health")
def health():
    return {"status": "ok"}
