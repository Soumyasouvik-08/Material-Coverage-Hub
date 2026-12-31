from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware

from .config import get_settings
from .db import get_db
from .routers import admin, auth, mrp, shipments
from .services import access, shipments as shipment_svc, sso, users as users_svc
from .services.excel_io import IngestError
from .services.ingest import EmptyFeed
from .services.realtime import hub

log = logging.getLogger("mathub")


@asynccontextmanager
async def lifespan(app: FastAPI):
    hub.bind(asyncio.get_running_loop())
    s = get_settings()
    get_db()
    if s.bootstrap_admin_email and s.bootstrap_admin_password and users_svc.count_users() == 0:
        users_svc.create_user(s.bootstrap_admin_email, "Administrator", "admin", s.bootstrap_admin_password)
        log.info("Bootstrap admin %s created from environment.", s.bootstrap_admin_email)
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="Material Coverage & Demand Automation Hub", version="1.0.0", lifespan=lifespan,
                  docs_url="/api/docs" if s.env != "production" else None, openapi_url="/api/openapi.json")
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"], expose_headers=["Content-Disposition"])

    @app.exception_handler(users_svc.AuthError)
    async def _auth(_: Request, e: users_svc.AuthError):
        return JSONResponse({"detail": str(e)}, status_code=e.status)

    @app.exception_handler(sso.SSOError)
    async def _sso(_: Request, e: sso.SSOError):
        return JSONResponse({"detail": str(e)}, status_code=e.status)

    @app.exception_handler(shipment_svc.ShipmentError)
    async def _ship(_: Request, e):
        return JSONResponse({"detail": str(e)}, status_code=422)

    @app.exception_handler(access.AccessError)
    async def _access(_: Request, e):
        return JSONResponse({"detail": str(e)}, status_code=422)

    @app.exception_handler(IngestError)
    @app.exception_handler(EmptyFeed)
    async def _ingest(_: Request, e):
        return JSONResponse({"detail": str(e)}, status_code=422)

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/health/ready")
    def ready():
        from .db import get_db
        try:
            get_db().users.find_one({}, {"_id": 1})        # one round-trip to MongoDB
        except Exception:  # noqa: BLE001
            return JSONResponse({"status": "db_unavailable"}, status_code=503)
        return {"status": "ready"}

    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(mrp.router)
    app.include_router(shipments.router)

    dist = os.environ.get("FRONTEND_DIST")
    if dist and os.path.isdir(dist):
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app


app = create_app()
