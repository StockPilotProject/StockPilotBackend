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

# Only expose the interactive docs and OpenAPI schema when explicitly running
# in a development environment. In production (e.g. the public, --allow-
# unauthenticated Cloud Run deployment) we disable /docs, /redoc and
# /openapi.json so anonymous callers cannot enumerate the full API surface,
# including the shared-secret cron endpoint and the OAuth callback shape.
_docs_enabled = os.getenv("ENV", "").lower() in ("dev", "development", "local")
app = FastAPI(
    title="StockPilot",
    version="0.1.0",
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
)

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
    logger = logging.getLogger("app.main")
    logger.error("Unhandled error on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=500,
        content={"error": str(exc)},
    )


@app.get("/health")
def health():
    return {"status": "ok"}
