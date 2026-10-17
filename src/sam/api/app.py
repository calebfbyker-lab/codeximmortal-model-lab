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
            services.stop()

    app = FastAPI(
        title="SAM local control plane",
        version=sam.__version__,
        description=(
            "Local FastAPI control plane for the Sovereign Agent Model. Runs trusted local "
            "workflows (csv_report) under a supervised coordinator with independent verification. "
            "Generation is served by SAM's own checkpoint when configured. Loopback-only; "
            "no network broker yet."
        ),
        lifespan=lifespan,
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
    app.include_router(tasks.router, prefix="/api/v1")
    app.include_router(uploads.router, prefix="/api/v1")
    app.include_router(artifacts.router, prefix="/api/v1")
    app.include_router(inference.router, prefix="/api/v1")
    return app


app = create_app()
