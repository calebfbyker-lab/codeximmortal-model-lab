"""SAM local control plane application factory."""
import sam
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .routes import capabilities, health
from .settings import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="SAM local control plane",
        version=sam.__version__,
        description=(
            "Local FastAPI control plane for the Sovereign Agent Model. Development shell: "
            "health and capabilities routes only. Run loopback-only; no workflows, inference, "
            "or network broker are wired yet."
        ),
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins),
        allow_credentials=True,
        allow_methods=["GET", "PUT", "POST", "DELETE"],
        allow_headers=["Content-Type", "X-Request-ID", "X-SAM-Session"],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(capabilities.router, prefix="/api/v1")
    return app


app = create_app()
