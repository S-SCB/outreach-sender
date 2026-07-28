from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config import get_settings
from app.db.connection import get_connection
from app.db import settings_repo
from app.jobs import scheduler_job, imap_poll_job
from app.web.routers import accounts as accounts_router
from app.web.routers import settings as settings_router
from app.web.routers import compose as compose_router
from app.web.routers import thread_create as thread_create_router
from app.web.routers import dashboard as dashboard_router
from app.web.routers import sends as sends_router
from app.web.routers import threads as threads_router
from app.web.routers import inbox as inbox_router
from app.web.routers import export as export_router

def _run_scheduler_tick():
    settings = get_settings()
    conn = get_connection(settings.db_path)
    try:
        scheduler_job.run_once(conn, settings.attachments_dir)
    finally:
        conn.close()

def _run_imap_poll():
    settings = get_settings()
    conn = get_connection(settings.db_path)
    try:
        imap_poll_job.run_once(conn, settings.attachments_dir)
    finally:
        conn.close()

@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    conn = get_connection(settings.db_path)
    scheduler_minutes = int(settings_repo.get(conn, "scheduler_interval_minutes", "2"))
    imap_minutes = int(settings_repo.get(conn, "imap_poll_interval_minutes", "5"))
    conn.close()

    scheduler = AsyncIOScheduler()
    scheduler.add_job(_run_scheduler_tick, "interval", minutes=scheduler_minutes)
    scheduler.add_job(_run_imap_poll, "interval", minutes=imap_minutes)
    scheduler.start()
    yield
    scheduler.shutdown()

app = FastAPI(lifespan=lifespan)
app.include_router(accounts_router.router)
app.include_router(settings_router.router)
app.include_router(compose_router.router)
app.include_router(thread_create_router.router)
app.include_router(dashboard_router.router)
app.include_router(sends_router.router)
app.include_router(threads_router.router)
app.include_router(inbox_router.router)
app.include_router(export_router.router)
app.mount("/static", StaticFiles(directory="app/web/static"), name="static")
