"""FastAPI 应用入口：注册中间件与全部路由。"""

import asyncio
from contextlib import asynccontextmanager, suppress
import logging
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    admin,
    dormitory,
    case_tasks,
    classes,
    class_transfers,
    lesson_observations,
    monthly_reports,
    period_times,
    points_reports,
    storage_files,
    student_cases,
    timetables,
    users,
    weekly_scores,
)
from app.auth.router import router as auth_router
from app.core.config import settings
from app.core.database import engine
from app.core.logging_config import configure_logging
from app.core.rate_limit import rate_limit_middleware
from app.tasks.monthly_sms import run_scheduler

configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(run_scheduler()) if settings.monthly_sms_enabled else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(title=settings.app_name, lifespan=lifespan)


@app.middleware("http")
async def request_log(request: Request, call_next):
    """请求日志中间件：记录耗时与结果，异常时记录堆栈。"""
    started = time.perf_counter()
    try:
        response = await rate_limit_middleware(request, call_next)
    except Exception:
        logger.exception(
            "request_failed method=%s path=%s", request.method, request.url.path
        )
        raise
    logger.info(
        "request_completed method=%s path=%s status=%s duration_ms=%s",
        request.method,
        request.url.path,
        response.status_code,
        round((time.perf_counter() - started) * 1000),
    )
    return response

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
)

# 挂载全部业务路由（统一 /api 前缀）
app.include_router(dormitory.router, prefix=settings.api_prefix)
app.include_router(auth_router, prefix=settings.api_prefix)
app.include_router(users.router, prefix=settings.api_prefix)
app.include_router(classes.router, prefix=settings.api_prefix)
app.include_router(class_transfers.router, prefix=settings.api_prefix)
app.include_router(admin.router, prefix=settings.api_prefix)
app.include_router(case_tasks.router, prefix=settings.api_prefix)
app.include_router(case_tasks.stage_router, prefix=settings.api_prefix)
app.include_router(student_cases.router, prefix=settings.api_prefix)
app.include_router(weekly_scores.router, prefix=f"{settings.api_prefix}/monthly-exam-scores")
# 旧客户端保持可用，共用月考逻辑及权限边界。
app.include_router(weekly_scores.router, prefix=f"{settings.api_prefix}/weekly-test-scores", include_in_schema=False)
app.include_router(points_reports.router, prefix=settings.api_prefix)
app.include_router(monthly_reports.router, prefix=settings.api_prefix)
app.include_router(storage_files.router, prefix=settings.api_prefix)
app.include_router(timetables.router, prefix=settings.api_prefix)
app.include_router(lesson_observations.router, prefix=settings.api_prefix)
app.include_router(period_times.router, prefix=settings.api_prefix)


@app.get("/api/health")
def health():
    """存活探针：进程存在即返回 ok。"""
    return {"status": "ok"}


@app.get("/api/ready")
def ready():
    """就绪探针：校验数据库可连接，失败返回 503（供 K8s/Compose 健康检查）。"""
    from fastapi.responses import JSONResponse
    from sqlalchemy import text
    from sqlalchemy.exc import SQLAlchemyError

    try:
        with engine.connect() as connection:
            connection.execution_options(timeout=3).execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.warning("readiness_failed error=%s", type(exc).__name__)
        return JSONResponse(status_code=503, content={"status": "not_ready"})
    except Exception:
        logger.exception("readiness_failed")
        return JSONResponse(status_code=503, content={"status": "not_ready"})
    return {"status": "ready"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=settings.backend_port,
        reload=True,
        reload_dirs=["app"],
    )
