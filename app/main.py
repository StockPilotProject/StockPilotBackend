import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi import Request
from fastapi.responses import JSONResponse
from app.logger import setup_logging
from app.api.chat import router as chat_router
from app.api.broker import router as broker_router
from app.api.data import router as data_router
from app.api.market import router as market_router
from app.api.intent import router as intent_router
from app.api.sync import router as sync_router
from app.api.portfolio import router as portfolio_router
from app.services import scheduler

setup_logging(level=os.getenv("LOG_LEVEL", "INFO"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler.start()
    yield
    scheduler.stop()


app = FastAPI(title="StockPilot", version="0.1.0", lifespan=lifespan)
app.include_router(chat_router, prefix="/api")
app.include_router(broker_router, prefix="/api")
app.include_router(data_router, prefix="/api")
app.include_router(market_router, prefix="/api")
app.include_router(intent_router, prefix="/api")
app.include_router(sync_router, prefix="/api")
app.include_router(portfolio_router, prefix="/api")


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
