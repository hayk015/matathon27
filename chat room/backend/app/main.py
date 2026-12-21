import time
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .database import db
from .metrics import metrics
from .qr_service import qr_service
from .recon_connector import recon_connector
from .routes import admin as admin_routes
from .routes import chat as chat_routes
from .routes import recon as recon_routes
from .routes import ws as ws_routes


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.connect()
    lan_url = qr_service.get_lan_url()
    pub_url = qr_service.get_public_url()
    share_url = qr_service.get_share_url()

    print("\n" + "=" * 60)
    print(f"  {settings.APP_NAME} - Central Server Started")
    print("=" * 60)
    print(f"  Local Admin URL : http://127.0.0.1:{settings.PORT}/admin")
    print(f"  LAN Join URL    : {lan_url}")
    if pub_url:
        print(f"  Public Join URL : {pub_url}")
    print(f"  Active QR URL   : {share_url}")
    print("-" * 60)
    try:
        print(qr_service.generate_ascii_qr(share_url))
    except Exception:
        pass
    print("=" * 60 + "\n")

    recon_connector.start()
    yield
    await recon_connector.stop()
    await db.close()


app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)

# CORS configuration
origins = (
    ["*"]
    if settings.ALLOWED_ORIGINS_RAW.strip() == "*"
    else [o.strip() for o in settings.ALLOWED_ORIGINS_RAW.split(",") if o.strip()]
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    t0 = time.perf_counter()
    response = await call_next(request)
    metrics.record_http_latency((time.perf_counter() - t0) * 1000.0)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


app.include_router(chat_routes.router)
app.include_router(admin_routes.router)
app.include_router(recon_routes.router)
app.include_router(ws_routes.router)

# Serve built React frontend if available
dist_dir = settings.FRONTEND_DIST_DIR
if dist_dir.is_dir():
    assets_dir = dist_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("ws/"):
            return {"detail": "Not found"}
        candidate = (dist_dir / full_path).resolve()
        if full_path and str(candidate).startswith(str(dist_dir.resolve())) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(dist_dir / "index.html")
