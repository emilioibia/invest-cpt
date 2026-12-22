import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.admin.router import router as admin_router
from app.ai.router import router as ai_router
from app.auth.router import router as auth_router
from app.billing.router import router as billing_router
from app.config import get_settings
from app.core.bootstrap import bootstrap_all
from app.database import SessionLocal, init_db
from app.trading.router import router as trading_router
from app.trading.sync import oco_background_worker

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        bootstrap_all(db)
    finally:
        db.close()

    worker_task: asyncio.Task | None = None
    if settings.app_env != "test":
        worker_task = asyncio.create_task(oco_background_worker(interval_seconds=60))
    try:
        yield
    finally:
        if worker_task is not None:
            worker_task.cancel()
            with suppress(asyncio.CancelledError):
                await worker_task


def create_app() -> FastAPI:
    app = FastAPI(
        title="B Clean Invest API",
        version="1.0.0",
        description="Plataforma conversacional de análise e execução assistida em criptomoedas com IA.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth_router)
    app.include_router(trading_router)
    app.include_router(ai_router)
    app.include_router(billing_router)
    app.include_router(admin_router)

    @app.get("/api/health", tags=["system"])
    def health():
        return {"status": "ok", "service": "clean-b-invest", "order_authorized_default": False}

    return app


app = create_app()
