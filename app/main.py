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
    """Catch-all handler.

    IMPORTANT: never serialize the exception into the HTTP body. Upstream
    libraries embed secrets in their exception strings — e.g.
    `googleapiclient.errors.HttpError` renders the full request URI, which
    includes `key=<YOUTUBE_API_KEY>`, and `postgrest.APIError` renders the
    raw Postgres message/details/hint/code (internal schema detail from the
    service-role, RLS-bypassing client). We return a fixed generic body
    plus a correlation id, and keep the full traceback server-side.
    """
    import logging
    import uuid
    logger = logging.getLogger("app.main")
    request_id = str(uuid.uuid4())
    logger.error(
        "Unhandled error on %s %s (request_id=%s)",
        request.method, request.url.path, request_id,
        exc_info=exc,
    )
    return JSONResponse(
        status_code=500,
        content={"error": "internal_error", "request_id": request_id},
    )


@app.get("/health")
def health():
    return {"status": "ok"}
