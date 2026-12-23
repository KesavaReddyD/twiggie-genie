"""FastAPI application entrypoint."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.api.auth import router as auth_router
from app.api.cart import router as cart_router
from app.api.catalog import router as catalog_router
from app.api.eval_token import router as eval_token_router
from app.api.genie import router as genie_router
from app.api.orders import router as orders_router
from app.api.profile import router as profile_router
from app.db import dispose_engine, get_session_factory
from app.domain.errors import DomainError, ErrorCode
from app.mcp_server import McpAuthMiddleware, mcp, mcp_app

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    async with mcp.session_manager.run():
        yield
    await dispose_engine()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Twiggy Genie",
        version="0.1.0",
        description="Twiggy Commerce API, remote MCP server (/mcp), and Genie AI agent.",
        lifespan=lifespan,
    )

    @app.exception_handler(DomainError)
    async def domain_error_handler(_request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(status_code=exc.http_status, content=exc.to_dict())

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": ErrorCode.VALIDATION_ERROR.value,
                    "message": str(exc.errors()),
                }
            },
        )

    @app.get("/", tags=["meta"], include_in_schema=False)
    async def root() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/health", tags=["meta"])
    async def health(db: int = Query(default=0)) -> JSONResponse:
        payload: dict[str, str] = {"status": "ok"}
        if db:
            try:
                factory = get_session_factory()
                async with factory() as session:
                    await session.execute(text("SELECT 1"))
                payload["db"] = "ok"
            except Exception as exc:
                return JSONResponse(
                    status_code=503,
                    content={"status": "error", "db": str(exc)},
                )
        return JSONResponse(content=payload)

    app.include_router(auth_router)
    app.include_router(profile_router)
    app.include_router(eval_token_router)
    app.include_router(catalog_router)
    app.include_router(cart_router)
    app.include_router(orders_router)
    app.include_router(genie_router)

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    # Catch-all mount at "/" exposes MCP at exactly /mcp with no trailing-slash redirect.
    app.mount("/", McpAuthMiddleware(mcp_app))

    return app


app = create_app()
