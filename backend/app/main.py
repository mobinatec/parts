from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from pathlib import Path
import asyncio
import os
from sqlalchemy import text
from .db import engine
from .models import Base
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from .api import api_router
from .api.market import market_search_scheduler, market_store_scheduler
from .api.voice_search import cleanup_voice_audio
from .config import settings

market_search_task = None
market_store_task = None
voice_cleanup_task = None

app = FastAPI(
    title="Auto Parts Platform API",
    version="4.1.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None
)

origins = [x.strip() for x in settings.cors_origins.split(",") if x.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

if not settings.debug:
    allowed_hosts = [x.strip() for x in settings.allowed_hosts.split(",") if x.strip()]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)

@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.update({
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "camera=(), microphone=(self), geolocation=()",
        "X-XSS-Protection": "0",
        "Cache-Control": "no-store" if request.url.path.startswith("/api/") else "public, max-age=300"
    })
    return response

app.include_router(api_router)
UPLOAD_DIR = Path(os.getenv('UPLOAD_DIR', str(Path(__file__).resolve().parents[1] / 'uploads')))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
app.mount('/uploads', StaticFiles(directory=str(UPLOAD_DIR)), name='uploads')
@app.on_event('startup')
async def ensure_content_tables():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Backfill cart controls safely for databases created before per-product cart settings.
        await conn.execute(text("ALTER TABLE parts ADD COLUMN IF NOT EXISTS cart_enabled BOOLEAN NOT NULL DEFAULT TRUE"))
        await conn.execute(text("ALTER TABLE parts ADD COLUMN IF NOT EXISTS cart_disabled_reason TEXT NOT NULL DEFAULT ''"))
        # A disabled cart always requires an explicit admin reason; legacy false/blank rows
        # came from the column's old default and should remain purchasable.
        await conn.execute(text("UPDATE parts SET cart_enabled = TRUE WHERE cart_enabled = FALSE AND BTRIM(COALESCE(cart_disabled_reason, '')) = ''"))
        await conn.execute(text('ALTER TABLE categories ADD COLUMN IF NOT EXISTS image_url VARCHAR(500) NOT NULL DEFAULT \'\''))
        await conn.execute(text('ALTER TABLE parts ADD COLUMN IF NOT EXISTS image_url VARCHAR(500) NOT NULL DEFAULT \'\''))
        await conn.execute(text('ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS image_url VARCHAR(500) NOT NULL DEFAULT \'\''))
        await conn.execute(text('ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE'))
        await conn.execute(text('ALTER TABLE rfqs ADD COLUMN IF NOT EXISTS vehicle_id INTEGER REFERENCES vehicles(id)'))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS email VARCHAR(254)"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS company_name VARCHAR(180) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS city VARCHAR(100) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS address TEXT NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS postal_code VARCHAR(20) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS notes TEXT NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE missing_part_requests ADD COLUMN IF NOT EXISTS tracking_code VARCHAR(24)"))
        await conn.execute(text("ALTER TABLE missing_part_requests ADD COLUMN IF NOT EXISTS guest_id VARCHAR(36) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE missing_part_requests ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id)"))
        await conn.execute(text("ALTER TABLE missing_part_requests ADD COLUMN IF NOT EXISTS quantity INTEGER NOT NULL DEFAULT 1"))
        await conn.execute(text("ALTER TABLE missing_part_requests ADD COLUMN IF NOT EXISTS image_url VARCHAR(700) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE missing_part_requests ADD COLUMN IF NOT EXISTS response_note TEXT NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE missing_part_requests ADD COLUMN IF NOT EXISTS assigned_to VARCHAR(120) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE missing_part_requests ADD COLUMN IF NOT EXISTS quoted_price NUMERIC(14,2)"))
        await conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_missing_part_requests_tracking_code ON missing_part_requests (tracking_code)"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_missing_part_requests_user_id ON missing_part_requests (user_id)"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_missing_part_requests_guest_id ON missing_part_requests (guest_id)"))
        await conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS payment_status VARCHAR(30) NOT NULL DEFAULT 'UNPAID'"))
        await conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS subtotal NUMERIC(14,2) NOT NULL DEFAULT 0"))
        await conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS discount NUMERIC(14,2) NOT NULL DEFAULT 0"))
        await conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS shipping_cost NUMERIC(14,2) NOT NULL DEFAULT 0"))
        await conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS shipping_name VARCHAR(120) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS shipping_phone VARCHAR(24) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS shipping_city VARCHAR(100) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS shipping_address TEXT NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS shipping_postal_code VARCHAR(20) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS shipping_method VARCHAR(40) NOT NULL DEFAULT 'STANDARD'"))
        await conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS shipping_carrier VARCHAR(100) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS tracking_code VARCHAR(120) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS customer_note TEXT NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS coupon_code VARCHAR(40) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE order_items ADD COLUMN IF NOT EXISTS product_name VARCHAR(180) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE order_items ADD COLUMN IF NOT EXISTS product_oem VARCHAR(80) NOT NULL DEFAULT ''"))

    # Idempotent showcase data makes every major section explorable on fresh installs.
    from .seed_showcase import seed_showcase_data
    await seed_showcase_data()
    global market_search_task, market_store_task, voice_cleanup_task
    market_search_task = asyncio.create_task(market_search_scheduler())
    market_store_task = asyncio.create_task(market_store_scheduler())
    async def voice_retention_scheduler():
        while True:
            try:
                await cleanup_voice_audio()
            except Exception:
                pass
            await asyncio.sleep(6 * 60 * 60)
    voice_cleanup_task = asyncio.create_task(voice_retention_scheduler())

@app.on_event('shutdown')
async def stop_market_search_scheduler():
    for task in (market_search_task, market_store_task, voice_cleanup_task):
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


@app.get("/")
async def root():
    return {"name": "Auto Parts Platform", "version": "4.1.0"}
