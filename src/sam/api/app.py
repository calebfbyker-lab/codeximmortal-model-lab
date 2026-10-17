"""SAM local control plane application factory."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import sam
from .routes import artifacts, capabilities, health, inference, tasks, uploads
from .services import BackendServices
from .settings import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    # No automatic public exposure: non-local profiles must configure a token.
    if settings.profile != "local" and not settings.auth_token:
        raise RuntimeError(
            f"Profile {settings.profile!r} requires SAM_AUTH_TOKEN; refusing to start.")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        services = BackendServices(settings.data_dir)
        app.state.services = services
        services.start()
        from sam.inference.adapter import InferenceAdapter
        app.state.inference = InferenceAdapter(settings.inference_checkpoint,
                                               settings.inference_tokenizer)
        try:
            yield
        finally:
            stopped = services.stop()
            if not stopped:
                # Executor did not stop within the join window; do not pretend it did.
                import logging
                logging.getLogger("sam.api").error(
                    "Executor thread did not stop within timeout; investigate before restart.")

    app = FastAPI(
        title="SAM local control plane",
        version=sam.__version__,
        description=(
            "Local FastAPI control plane for the Sovereign Agent Model. Runs trusted local "
            "workflows (csv_report) under a supervised coordinator with independent verification. "
            "Bearer-token authentication when SAM_AUTH_TOKEN is set. Loopback-only by default."
        ),
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins),
        allow_credentials=True,
        allow_methods=["GET", "PUT", "POST", "DELETE"],
        allow_headers=["Content-Type", "X-Request-ID", "X-SAM-Session", "Authorization"],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(capabilities.router, prefix="/api/v1")
    app.include_router(tasks.router, prefix="/api/v1")
    app.include_router(uploads.router, prefix="/api/v1")
    app.include_router(artifacts.router, prefix="/api/v1")
    app.include_router(inference.router, prefix="/api/v1")
    return app


app = create_app()
