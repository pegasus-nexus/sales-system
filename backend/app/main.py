from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from app.infrastructure.core.config import (
    KNOWN_INSECURE_JWT_SECRETS,
    settings,
    validate_jwt_secret_for_deployment,
)
from app.infrastructure.db import init_db
from app.api.v1.router import api_router
from app.infrastructure.core.rate_limit import limiter
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from app.api.v1.endpoints import etiquetas

# Inicialización segura de Sentry para observabilidad en producción
if getattr(settings, "SENTRY_DSN", None):
    try:
        import sentry_sdk
        sentry_sdk.init(
            dsn=settings.SENTRY_DSN,
            environment=settings.ENVIRONMENT,
            traces_sample_rate=0.2 if settings.ENVIRONMENT == "production" else 1.0,
            profiles_sample_rate=0.1 if settings.ENVIRONMENT == "production" else 1.0,
            send_default_pii=False,
        )
        print("[Sentry] Monitoreo de producción inicializado correctamente.", flush=True)
    except Exception as e:
        print(f"[Sentry] Advertencia al inicializar Sentry: {e}", flush=True)

@asynccontextmanager
async def lifespan(app: FastAPI):
    import os
    import sys
    env_keys = list(os.environ.keys())
    
    if settings.ENVIRONMENT == "production" and ("localhost" in settings.MONGODB_URL or "127.0.0.1" in settings.MONGODB_URL):
        print(f"FATAL: MONGODB_URL IS LOCALHOST. ENV VARS IN VERCEL: {env_keys}", file=sys.stderr, flush=True)
        raise ValueError(f"Missing MONGODB_URL in Vercel Environment Variables! Re-check your Vercel Project Settings. Env keys found: {env_keys}")

    # Validación estricta de seguridad: en un entorno desplegado (production o Render)
    # la app no arranca con una llave JWT pública, de ejemplo o débil.
    validate_jwt_secret_for_deployment(settings)
    if settings.JWT_SECRET_KEY in KNOWN_INSECURE_JWT_SECRETS:
        print("[ADVERTENCIA DE SEGURIDAD] Usando la llave JWT de desarrollo. Configura JWT_SECRET_KEY en tu archivo .env", file=sys.stderr, flush=True)
        
    # No capturar excepciones aquÃ­ para que la app se detenga inmediatamente si no hay conexiÃ³n a base de datos.
    # Esto evita el estado zombi "CollectionWasNotInitialized".
    import logging
    logging.getLogger("uvicorn.access").disabled = True
    
    await init_db()
    print("Database initialized successfully.", flush=True)
    
    # Iniciar worker en segundo plano para monitorizar servicios cada minuto
    import asyncio
    from app.application.services.system_monitor_service import SystemMonitorService

    async def periodic_monitor_worker():
        monitor = SystemMonitorService()
        while True:
            try:
                await asyncio.sleep(settings.STATUS_PAGE_PROBE_INTERVAL_SECONDS)
                await monitor.probe_all_services()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                print(f"[SystemMonitorWorker] Advertencia en ciclo de sondeo: {exc}")

    worker_task = asyncio.create_task(periodic_monitor_worker())
    
    yield
    
    worker_task.cancel()

app = FastAPI(
    lifespan=lifespan,
    title=settings.PROJECT_NAME,
    docs_url="/docs" if settings.ENVIRONMENT != "production" else None,
    redoc_url="/redoc" if settings.ENVIRONMENT != "production" else None,
    openapi_url="/openapi.json" if settings.ENVIRONMENT != "production" else None,
)

from app.infrastructure.middleware.tenant_context import TenantContextMiddleware
from app.middleware.request_logging import ObservabilityRequestLoggingMiddleware

from app.infrastructure.middleware.security_headers import SecurityHeadersMiddleware

app.add_middleware(ObservabilityRequestLoggingMiddleware)
app.add_middleware(TenantContextMiddleware)
app.add_middleware(SecurityHeadersMiddleware)

from slowapi.middleware import SlowAPIMiddleware
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

import traceback
import uuid

from app.utils.errors import ConflictoTransitorio


@app.exception_handler(ConflictoTransitorio)
async def conflicto_transitorio_handler(request: Request, exc: ConflictoTransitorio):
    # Choque de concurrencia que agotó los reintentos (o un flujo sin reintento): reintentable, no un 500.
    return JSONResponse(status_code=503, content={"detail": "Operación concurrente en curso. Intenta de nuevo."})


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    error_id = f"ERR-{uuid.uuid4().hex[:8].upper()}"
    print(f"[{error_id}] Unhandled Exception on {request.method} {request.url.path}")
    traceback.print_exc()
    response = JSONResponse(
        status_code=500,
        content={"detail": "Tuvimos un problema procesando tu solicitud. Por favor intenta de nuevo más tarde.", "error_id": error_id}
    )
    return response


@app.api_route("/", methods=["GET", "HEAD"])
def index():
    return {"message": "Welcome to Choco-Sys API", "docs": "/docs"}

@app.api_route("/health", methods=["GET", "HEAD"])
async def health():
    """Real-time health check — verifies API status and MongoDB connection."""
    try:
        from app.infrastructure.db import get_client
        client = get_client()
        # Ping a MongoDB
        await client.admin.command('ping')
        return {"status": "ok", "database": "connected", "environment": settings.ENVIRONMENT}
    except Exception as e:
        return JSONResponse(
            status_code=503,
            content={"status": "error", "database": "disconnected", "detail": str(e)}
        )

# Parse allowed origins from comma-separated env var
origins = [origin.strip() for origin in settings.ALLOWED_ORIGINS.split(",") if origin.strip() and origin.strip() != "*"]
if not origins or settings.ENVIRONMENT != "production":
    for local_origin in [
        "http://localhost:5173", "http://127.0.0.1:5173",
        "http://localhost:5174", "http://127.0.0.1:5174",
        "http://localhost:5175", "http://127.0.0.1:5175"
    ]:
        if local_origin not in origins:
            origins.append(local_origin)

# Permitir siempre dominios de producción Pegasus y landing pages
for extra_origin in [
    "https://app.pegasus-nexus.com",
    "https://chocolatestaboada.pro",
    "https://www.chocolatestaboada.pro",
    "https://taboada-fexco.vercel.app"
]:
    if extra_origin not in origins:
        origins.append(extra_origin)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
    allow_headers=["*"],
)

from fastapi.staticfiles import StaticFiles
import os

STATIC_DIR = "/tmp/static" if settings.ENVIRONMENT == "production" else "static"
os.makedirs(os.path.join(STATIC_DIR, "images"), exist_ok=True)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

app.include_router(api_router, prefix="/api/v1")
app.include_router(etiquetas.router, prefix="/api/v1", tags=["etiquetas"])
# Trigger Render deploy

