import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.answers.router import router as answers_router
from app.applications.router import router as applications_router
from app.auth.router import router as auth_router
from app.automation.router import router as automation_router
from app.core.config import get_settings
from app.core.rate_limit import limiter
from app.job_sources.router import router as sources_router
from app.jobs.router import router as jobs_router
from app.notifications.router import router as notifications_router
from app.profiles.router import router as profile_router
from app.resumes.router import router as resumes_router
from app.settings.router import preferences_router, settings_router
from app.tracking.router import router as tracking_router
from app.users.router import router as users_router


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=logging.DEBUG if settings.DEBUG else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        description="AI-powered job discovery, matching and permitted auto-apply.",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition", "X-Content-SHA256"],
    )

    prefix = settings.API_V1_PREFIX
    for router in (auth_router, users_router, profile_router, preferences_router, automation_router, settings_router,
                   resumes_router, answers_router, sources_router, tracking_router, applications_router,
                   notifications_router, jobs_router):
        app.include_router(router, prefix=prefix)

    @app.get("/health", tags=["Health"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
