import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import anyio.to_thread
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.auth import consume_rate_limit
from app.auth import router as auth_router
from app.catalog_routes import router as catalog_router
from app.community import CommunityCors
from app.community import router as community_router
from app.config import Settings
from app.db import make_engine, make_session_factory
from app.errors import DomainError
from app.experience import router as experience_router
from app.k12_routes import router as k12_router
from app.mentor_routes import router as mentor_router
from app.pathway_routes import router as pathway_router
from app.routes import router
from app.socratic_routes import router as socratic_router

logger = logging.getLogger("yog_universe.requests")


class RequestBoundary:
    """Bound bytes before parsing; do not trust content-length or proxy headers."""
    def __init__(self, app, max_body_bytes: int):
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_id = str(uuid.uuid4())
        scope.setdefault("state", {})["request_id"] = request_id
        started = time.monotonic()
        status = 500
        response_started = False

        async def safe_send(message):
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                message["headers"] = list(message.get("headers", [])) + [
                    (b"x-request-id", request_id.encode()), (b"cache-control", b"no-store"),
                    (b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"no-referrer"),
                ]
            await send(message)

        chunks = []
        total = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body = message.get("body", b"")
            total += len(body)
            if total > self.max_body_bytes:
                return await JSONResponse({"error": {"code": "body_too_large", "message": "Request exceeds 512 KiB"}, "request_id": request_id}, status_code=413)(scope, receive, safe_send)
            chunks.append(body)
            if not message.get("more_body", False):
                break
        delivered = False

        async def bounded_receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": b"".join(chunks), "more_body": False}
            return await receive()

        try:
            if scope["method"] in {"POST", "PATCH", "PUT", "DELETE"}:
                request = Request(scope)
                host = request.client.host if request.client else "unknown"
                try:
                    await run_in_threadpool(consume_rate_limit, request, f"mutation:ip:{host}", limit=request.app.state.settings.mutation_rate_limit, window_seconds=60)
                except HTTPException as exc:
                    return await JSONResponse({"error": {"code": "rate_limited", "message": exc.detail}, "request_id": request_id}, status_code=exc.status_code, headers=exc.headers)(scope, receive, safe_send)
                except OperationalError:
                    return await JSONResponse({"error": {"code": "database_unavailable", "message": "Storage is unavailable"}, "request_id": request_id}, status_code=503)(scope, receive, safe_send)
            await self.app(scope, bounded_receive, safe_send)
        except Exception as exc:
            logger.error(json.dumps({"request_id": request_id, "error_type": type(exc).__name__}))
            if response_started:
                raise
            await JSONResponse({"error": {"code": "internal_error", "message": "An unexpected error occurred"}, "request_id": request_id}, status_code=500)(scope, receive, safe_send)
        finally:
            # No query strings, credentials, request bodies or user content in logs.
            logger.info(json.dumps({"request_id": request_id, "method": scope["method"], "status": status, "duration_ms": round((time.monotonic() - started) * 1000, 2)}))


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    settings.validate()
    engine = make_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(app):
        anyio.to_thread.current_default_thread_limiter().total_tokens = settings.worker_threads
        yield
        engine.dispose()

    app = FastAPI(title="YOG Universe Education API", version="0.1.0",
                  description="CEG evidence references, independently reviewed learning and contribution rewards. In-app credits are nonredeemable.", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.include_router(auth_router)
    app.include_router(router)
    app.include_router(catalog_router)
    app.include_router(community_router)
    app.include_router(experience_router)
    app.include_router(mentor_router)
    app.include_router(k12_router)
    app.include_router(socratic_router)
    app.include_router(pathway_router)
    interfaces = Path(settings.learning_app_directory).parent / "interfaces"
    if not interfaces.is_dir():
        interfaces = Path(__file__).parent  # Wheel installations bundle the interfaces.
    app.mount("/shared", StaticFiles(directory=interfaces / "learning_shared", check_dir=False), name="shared-learning")
    app.mount("/k12", StaticFiles(directory=interfaces / "k12_app", html=True, check_dir=False), name="school-app")
    app.mount("/quant", StaticFiles(directory=interfaces / "quant_app", html=True, check_dir=False), name="quant-app")
    app.mount("/welcome", StaticFiles(directory=interfaces / "launcher", check_dir=False), name="learning-launcher")
    app.mount("/mentor", StaticFiles(directory=interfaces / "static", html=True, check_dir=False), name="quant-mentor")
    app.mount("/catalog", StaticFiles(directory=interfaces / "catalog_static", html=True, check_dir=False), name="public-catalog")
    app.mount("/tutor", StaticFiles(directory=interfaces / "tutor_static", html=True, check_dir=False), name="socratic-tutor")

    @app.get("/privacy", include_in_schema=False)
    def privacy_notice():
        return FileResponse(interfaces / "learning_shared" / "privacy.html")

    @app.get("/", include_in_schema=False)
    def public_home():
        return FileResponse(interfaces / "launcher" / "index.html")

    learning_app = Path(settings.learning_app_directory)
    if (learning_app / "index.html").is_file():
        @app.get("/learn", include_in_schema=False)
        def learning_app_redirect():
            return RedirectResponse("/learn/", status_code=307)

        app.mount("/learn", StaticFiles(directory=learning_app, html=True), name="learning-app")

    def error(request: Request, status: int, code: str, message: str):
        return JSONResponse({"error": {"code": code, "message": message}, "request_id": getattr(request.state, "request_id", None)}, status_code=status)

    @app.exception_handler(DomainError)
    async def domain_error(request, exc):
        return error(request, exc.status_code, exc.code, exc.message)

    @app.exception_handler(IntegrityError)
    async def integrity_error(request, exc):
        return error(request, 409, "conflict", "Record already exists or conflicts with a protected relationship")

    @app.exception_handler(OperationalError)
    async def operational_error(request, exc):
        return error(request, 503, "database_unavailable", "Storage is unavailable; retry with the same idempotency key")

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # FastAPI's default echoes input (including passwords) in errors.
        details = [{"loc": list(item["loc"]), "type": item["type"], "message": item["msg"]} for item in exc.errors()]
        return JSONResponse({"error": {"code": "validation_error", "message": "Invalid request", "fields": details}, "request_id": getattr(request.state, "request_id", None)}, status_code=422)

    @app.get("/health/live", tags=["Operations"])
    def live():
        return {"status": "ok"}

    @app.get("/health/ready", tags=["Operations"])
    def ready(request: Request):
        try:
            with engine.connect() as connection:
                revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
                policy = connection.execute(text("SELECT id FROM reward_policies WHERE id='education-v1'")).scalar()
                if revision != "0005_community_grants" or policy is None:
                    raise ValueError("Schema does not match application")
        except Exception:
            return error(request, 503, "not_ready", "Database migrations or connectivity require attention")
        return {"status": "ready", "schema": revision}

    app.add_middleware(CommunityCors, allow_origins=settings.origins, allow_credentials=False,
                       allow_methods=["GET", "POST", "PATCH"], allow_headers=["Authorization", "Content-Type", "Idempotency-Key"], expose_headers=["X-Request-ID"])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.hosts)
    app.add_middleware(RequestBoundary, max_body_bytes=settings.max_body_bytes)
    return app
