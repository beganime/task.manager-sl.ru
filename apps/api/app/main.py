import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.db import SessionLocal, create_schema
from app.routers import (
    admin,
    auth,
    calendar,
    dashboard,
    devices,
    integrations,
    notifications,
    organizations,
    projects,
    public,
    recurring,
    routines,
    search,
    task_folders,
    tasks,
    team,
    users,
)
from app.seed import seed_database
from app.routers import finance, manager_bridge, sales, wallets

settings = get_settings()
ADMIN_PANEL_DIR = Path(__file__).parent / "admin_panel"

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Production schema is managed explicitly by Alembic during deployment.
    if not settings.is_production:
        await create_schema()
    if settings.auto_seed:
        async with SessionLocal() as session:
            await seed_database(session)
    # Фоновый цикл повторяющихся задач (ежедневные/еженедельные шаблоны).
    recurring_task = asyncio.create_task(recurring.recurring_loop())
    yield
    recurring_task.cancel()


app = FastAPI(
    title=settings.app_name,
    version="0.2.0",
    lifespan=lifespan,
    # Swagger выключаем на проде, чтобы не светить схему API.
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    openapi_url=None if settings.is_production else "/openapi.json",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=settings.cors_origin_list != ["*"],
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.mount(
    "/admin-assets",
    StaticFiles(directory=ADMIN_PANEL_DIR),
    name="admin-assets",
)


@app.middleware("http")
async def security_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    for header, value in SECURITY_HEADERS.items():
        response.headers.setdefault(header, value)
    if settings.is_production:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response


@app.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    return {"status": "ok", "service": settings.app_name}


@app.get("/admin-panel", include_in_schema=False)
async def admin_panel() -> FileResponse:
    return FileResponse(
        ADMIN_PANEL_DIR / "index.html",
        media_type="text/html",
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": (
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; connect-src 'self'"
            ),
        },
    )


app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(users.router)
app.include_router(projects.router)
app.include_router(public.router)
app.include_router(task_folders.router)
app.include_router(tasks.router)
app.include_router(dashboard.router)
app.include_router(devices.router)
app.include_router(integrations.router)
app.include_router(manager_bridge.router)
app.include_router(sales.router)
app.include_router(finance.router)
app.include_router(wallets.router)
app.include_router(team.router)
app.include_router(notifications.router)
app.include_router(search.router)
app.include_router(routines.router)
app.include_router(calendar.router)
app.include_router(organizations.router)
app.include_router(recurring.router)
