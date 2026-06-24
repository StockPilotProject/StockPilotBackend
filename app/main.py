import os
from fastapi import FastAPI
from fastapi import Request
from fastapi.responses import JSONResponse
from app.logger import setup_logging
from app.api.chat import router as chat_router

setup_logging(level=os.getenv("LOG_LEVEL", "INFO"))

app = FastAPI(title="StockChat", version="0.1.0")
app.include_router(chat_router, prefix="/api")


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
