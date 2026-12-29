"""Main FastAPI application entry point."""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import (
    agent,
    analysis,
    backtest,
    digest,
    health,
    monitoring,
    quant,
    quant_automation,
    report_comparison,
    report_questions,
)
from app.api.routes import history as history_router
from app.api.routes import monitor as monitor_router
from app.api.routes import websocket as ws_router
from app.config import settings
from app.services.research.report_access import ReportAccessMiddleware
from app.utils.logging import get_logger, setup_logging

# Setup logging
setup_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager.

    Handles startup and shutdown events.
    """
    logger.info(f"Starting {settings.app_name} v{settings.app_version}")

    # Initialize components
    from app.monitoring import get_monitor
    from app.resilience import get_circuit_breaker_registry, get_retry_manager, get_time_limiter

    # Initialize global instances
    get_monitor()
    get_retry_manager()
    get_time_limiter()
    get_circuit_breaker_registry()

    logger.info("Application components initialized")

    # Opt-in daily watchlist scheduler (app/services/daily_run.py) — default
    # off, so lifespan behavior is unchanged until DAILY_RUN_ENABLED=true.
    scheduler_tasks: list[tuple[asyncio.Task, asyncio.Event | None]] = []
    if settings.daily_run_enabled:
        from app.services.daily_run import _next_run_at, daily_run_loop

        # Fail fast on a malformed DAILY_RUN_TIME: abandon the scheduler with
        # a clear error instead of a task that dies on its first scheduling.
        try:
            next_at = _next_run_at(datetime.now(), settings.daily_run_time)
        except ValueError as exc:
            logger.error(
                f"Invalid DAILY_RUN_TIME={settings.daily_run_time!r} ({exc}); "
                "daily watchlist run disabled"
            )
        else:
            scheduler_tasks.append(
                (asyncio.create_task(daily_run_loop(), name="daily-watchlist-run"), None)
            )
            logger.info(f"Daily watchlist run enabled: next at {next_at.isoformat()}")

    # Opt-in paper-trading daily cycle scheduler
    # (app/quant/execution/daily_loop.py) — also off by default.
    if settings.quant_paper_daily_enabled:
        from app.quant.execution.daily_loop import next_paper_cycle_at, paper_daily_loop

        try:
            next_at = next_paper_cycle_at(datetime.now())
        except ValueError as exc:
            logger.error(
                f"Invalid QUANT_PAPER_DAILY_TIME={settings.quant_paper_daily_time!r} "
                f"({exc}); paper-trading daily cycle disabled"
            )
        else:
            paper_stop_event = asyncio.Event()
            scheduler_tasks.append(
                (
                    asyncio.create_task(
                        paper_daily_loop(
                            ledger=quant.get_quant_ledger(),
                            stop_event=paper_stop_event,
                        ),
                        name="quant-paper-daily-cycle",
                    ),
                    paper_stop_event,
                )
            )
            logger.info(f"Paper-trading daily cycle enabled: next at {next_at.isoformat()}")

    if settings.research_check_enabled:
        from app.services.research.scheduler import scheduler_loop

        research_stop_event = asyncio.Event()
        scheduler_tasks.append(
            (asyncio.create_task(scheduler_loop(stop_event=research_stop_event),
                                 name="research-checks"), research_stop_event)
        )

    yield

    for _task, stop_event in scheduler_tasks:
        if stop_event is not None:
            stop_event.set()

    drain_timeout = max(0.01, float(settings.quant_paper_shutdown_timeout))
    for task, stop_event in scheduler_tasks:
        if stop_event is not None:
            done, _pending = await asyncio.wait({task}, timeout=drain_timeout)
            if task in done:
                try:
                    await task
                    logger.info(f"Background scheduler drained cleanly: {task.get_name()}")
                except asyncio.CancelledError:
                    logger.info(f"Background scheduler stopped: {task.get_name()}")
                except Exception as exc:
                    logger.error(f"Background scheduler {task.get_name()} exited early: {exc}")
                continue
            logger.warning(
                f"Background scheduler {task.get_name()} did not drain within "
                f"{drain_timeout:.2f}s; cancelling"
            )

        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            logger.info(f"Background scheduler stopped: {task.get_name()}")
        except Exception as exc:
            logger.error(f"Background scheduler {task.get_name()} exited early: {exc}")

    logger.info("Shutting down application")

    # Release the orchestrator's resources (e.g., close the checkpoint DB).
    from app.api.dependencies import close_orchestrator

    await close_orchestrator()


# Create FastAPI application
app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Multi-agent stock analysis system with LangGraph orchestration",
    lifespan=lifespan,
)

app.add_middleware(ReportAccessMiddleware)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Exception handlers
@app.exception_handler(ValueError)
async def value_error_handler(request, exc):
    """Handle ValueError exceptions."""
    return JSONResponse(
        status_code=400,
        content={"detail": str(exc)},
    )


@app.exception_handler(Exception)
async def general_exception_handler(request, exc):
    """Handle general exceptions."""
    logger.error(f"Unhandled exception: {exc}")
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )


# Include routers
app.include_router(agent.router, prefix="/api", tags=["Agent"])
app.include_router(health.router, prefix="/api", tags=["Health"])
app.include_router(analysis.router, prefix="/api/analysis", tags=["Analysis"])
app.include_router(backtest.router, prefix="/api/backtest", tags=["Backtest"])
app.include_router(history_router.router, prefix="/api/history", tags=["History"])
app.include_router(monitor_router.router, prefix="/api/monitor", tags=["Monitor"])
app.include_router(monitoring.router, prefix="/api/monitoring", tags=["Monitoring"])
app.include_router(quant.router, prefix="/api/quant", tags=["Quant"])
app.include_router(quant_automation.router, prefix="/api/quant", tags=["Quant"])
app.include_router(ws_router.router, prefix="/api", tags=["WebSocket"])
app.include_router(digest.router, prefix="/api/research", tags=["Research"])
app.include_router(report_comparison.router, prefix="/api/research", tags=["Research"])
app.include_router(report_questions.router, prefix="/api/research", tags=["Research"])
# Domain routers of the personal research records register here, one include_router line each.
app.include_router(__import__("app.api.routes.quant_trace", fromlist=["router"]).router, prefix="/api/quant", tags=["Quant Trace"])
app.include_router(__import__("app.api.routes.research_risk", fromlist=["router"]).router, prefix="/api/research", tags=["Research Risk"])
app.include_router(__import__("app.api.routes.research_reviews", fromlist=["router"]).router, prefix="/api/research", tags=["Research Reviews"])
app.include_router(__import__("app.api.routes.quant_binding", fromlist=["router"]).router, prefix="/api/quant", tags=["Quant Binding"])
app.include_router(__import__("app.api.routes.automation", fromlist=["router"]).router, prefix="/api/research", tags=["Research Automation"])
app.include_router(__import__("app.api.routes.research_scheduler", fromlist=["router"]).router, prefix="/api/research", tags=["Research"])
app.include_router(__import__("app.api.routes.portfolio", fromlist=["router"]).router, prefix="/api/portfolio", tags=["Portfolio"])
app.include_router(__import__("app.api.routes.research", fromlist=["router"]).router, prefix="/api/research", tags=["Research"])
app.include_router(__import__("app.api.routes.quant_plans", fromlist=["router"]).router, prefix="/api/quant", tags=["Quant Plans"])


# Root endpoint
@app.get("/")
async def root():
    """Root endpoint with API information."""
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "description": "Multi-agent stock analysis system",
        "docs_url": "/docs",
        "endpoints": {
            "health": "/api/health",
            "analyze": "/api/analysis/analyze",
            "workflow_status": "/api/analysis/workflow/{thread_id}",
            "monitoring": "/api/monitoring/*",
            "backtest": "/api/backtest/*",
            "quant": "/api/quant/*",
            "websocket": "/api/ws/monitoring",
        },
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.debug,
        log_level=settings.log_level.lower(),
    )
