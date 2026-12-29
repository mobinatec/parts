from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from pathlib import Path
import asyncio
import os
from sqlalchemy import text
from .db import engine, SessionLocal
from .models import Base, AuditLog, User
from .core.security import decode_access
import time
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from .api import api_router
from .api.market import market_search_scheduler, market_store_scheduler
from .api.voice_search import cleanup_voice_audio
from .config import settings
from .finance_outbox import finance_outbox_worker
from .inventory_outbox import inventory_outbox_worker

market_search_task = None
market_store_task = None
voice_cleanup_task = None
finance_outbox_task = None
inventory_outbox_task = None

app = FastAPI(
    title="Auto Parts Platform API",
    version="4.1.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None
)

origins = list(dict.fromkeys([x.strip() for x in settings.cors_origins.split(",") if x.strip()] + ["https://localhost", "http://localhost", "capacitor://localhost"]))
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
async def monitoring_audit(request: Request, call_next):
    started = time.perf_counter()
    response = None
    failure = None
    try:
        response = await call_next(request)
        return response
    except Exception as exc:
        failure = exc
        raise
    finally:
        path = request.url.path
        method = request.method.upper()
        status = response.status_code if response is not None else 500
        if path.startswith("/api/") and (method in {"POST", "PUT", "PATCH", "DELETE"} or status >= 400 or failure is not None):
            try:
                actor = None
                auth = request.headers.get("authorization", "")
                if auth.lower().startswith("bearer "):
                    try:
                        payload = decode_access(auth.split(" ", 1)[1])
                        subject = payload.get("sub")
                        if subject:
                            async with SessionLocal() as lookup:
                                actor = await lookup.get(User, int(subject))
                    except Exception:
                        actor = None
                forwarded = request.headers.get("x-forwarded-for", "")
                client_ip = (forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else ""))[:64]
                severity = "ERROR" if status >= 500 else "WARNING" if status >= 400 else "INFO"
                async with SessionLocal() as session:
                    session.add(AuditLog(user_id=actor.id if actor else None,
                        actor_name=(actor.full_name if actor else ("کاربر ناشناس" if not auth else "نشست نامعتبر"))[:120],
                        actor_role=(actor.role if actor else "ANONYMOUS")[:30],
                        action=f"{method} {status}", resource=path[:100], path=path[:500],
                        method=method[:10], status_code=status,
                        duration_ms=round((time.perf_counter() - started) * 1000, 2),
                        severity=severity, ip=client_ip,
                        user_agent=request.headers.get("user-agent", "")[:500]))
                    await session.commit()
            except Exception:
                pass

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
        await conn.execute(text("ALTER TABLE messages ADD COLUMN IF NOT EXISTS delivered_at TIMESTAMP"))
        await conn.execute(text("ALTER TABLE messages ADD COLUMN IF NOT EXISTS read_at TIMESTAMP"))
        await conn.execute(text("CREATE TABLE IF NOT EXISTS admin_menu_config (id INTEGER PRIMARY KEY CHECK (id=1), config JSONB NOT NULL DEFAULT '[]'::jsonb, updated_by INTEGER REFERENCES users(id), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"))
        await conn.execute(text("CREATE TABLE IF NOT EXISTS site_menu_config (id INTEGER PRIMARY KEY CHECK (id=1), config JSONB NOT NULL DEFAULT '[]'::jsonb, updated_by INTEGER REFERENCES users(id), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"))
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS marketing_preferences (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                marketing_opt_in BOOLEAN NOT NULL DEFAULT FALSE,
                push_opt_in BOOLEAN NOT NULL DEFAULT FALSE,
                sms_opt_in BOOLEAN NOT NULL DEFAULT FALSE,
                quiet_start VARCHAR(5) NOT NULL DEFAULT '21:00',
                quiet_end VARCHAR(5) NOT NULL DEFAULT '09:00',
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """))
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS marketing_devices (
                id BIGSERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                token VARCHAR(4096) NOT NULL UNIQUE,
                platform VARCHAR(12) NOT NULL,
                active BOOLEAN NOT NULL DEFAULT TRUE,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_marketing_devices_user ON marketing_devices(user_id, active)"))
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS marketing_campaigns (
                id BIGSERIAL PRIMARY KEY,
                title VARCHAR(160) NOT NULL,
                body TEXT NOT NULL,
                channel VARCHAR(12) NOT NULL DEFAULT 'IN_APP',
                segment VARCHAR(24) NOT NULL DEFAULT 'ALL',
                target_url VARCHAR(500) NOT NULL DEFAULT '',
                status VARCHAR(16) NOT NULL DEFAULT 'DRAFT',
                created_by INTEGER REFERENCES users(id),
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                sent_at TIMESTAMPTZ
            )
        """))
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS marketing_deliveries (
                id BIGSERIAL PRIMARY KEY,
                campaign_id BIGINT NOT NULL REFERENCES marketing_campaigns(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                status VARCHAR(16) NOT NULL DEFAULT 'QUEUED',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                UNIQUE(campaign_id, user_id)
            )
        """))
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS customer_events (
                id BIGSERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                event VARCHAR(32) NOT NULL,
                entity_id VARCHAR(100) NOT NULL DEFAULT '',
                metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_customer_events_user_date ON customer_events(user_id, created_at DESC)"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_customer_events_type_date ON customer_events(event, created_at DESC)"))
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS stock_watches (
                id BIGSERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                part_id INTEGER NOT NULL REFERENCES parts(id) ON DELETE CASCADE,
                active BOOLEAN NOT NULL DEFAULT TRUE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                UNIQUE(user_id, part_id)
            )
        """))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_stock_watches_part_active ON stock_watches(part_id, active)"))
        await conn.execute(text("ALTER TABLE marketing_campaigns ADD COLUMN IF NOT EXISTS coupon_code VARCHAR(40) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE marketing_campaigns ADD COLUMN IF NOT EXISTS channels JSONB NOT NULL DEFAULT '[\"IN_APP\"]'::jsonb"))
        await conn.execute(text("ALTER TABLE marketing_campaigns ADD COLUMN IF NOT EXISTS delivery_mode VARCHAR(12) NOT NULL DEFAULT 'FALLBACK'"))


        await conn.execute(text("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS actor_name VARCHAR(120) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS actor_role VARCHAR(30) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS method VARCHAR(10) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS path VARCHAR(500) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS status_code INTEGER NOT NULL DEFAULT 0"))
        await conn.execute(text("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS duration_ms FLOAT NOT NULL DEFAULT 0"))
        await conn.execute(text("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS severity VARCHAR(12) NOT NULL DEFAULT 'INFO'"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_audit_logs_severity ON audit_logs (severity)"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_audit_logs_created_at ON audit_logs (created_at)"))
        await conn.execute(text('ALTER TABLE categories ADD COLUMN IF NOT EXISTS image_url VARCHAR(500) NOT NULL DEFAULT \'\''))
        await conn.execute(text('ALTER TABLE parts ADD COLUMN IF NOT EXISTS image_url VARCHAR(500) NOT NULL DEFAULT \'\''))
        await conn.execute(text('ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS image_url VARCHAR(500) NOT NULL DEFAULT \'\''))
        await conn.execute(text('ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE'))
        await conn.execute(text('ALTER TABLE rfqs ADD COLUMN IF NOT EXISTS vehicle_id INTEGER REFERENCES vehicles(id)'))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS email VARCHAR(254)"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS username VARCHAR(40)"))
        await conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_username ON users (username) WHERE username IS NOT NULL"))
        await conn.execute(text("CREATE TABLE IF NOT EXISTS auth_otp_codes (phone VARCHAR(20) PRIMARY KEY, code_hash VARCHAR(64) NOT NULL, expires_at TIMESTAMPTZ NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS company_name VARCHAR(180) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS city VARCHAR(100) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS address TEXT NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS postal_code VARCHAR(20) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS notes TEXT NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE marketplace_stores ADD COLUMN IF NOT EXISTS activity_type VARCHAR(100) NOT NULL DEFAULT ''"))
        await conn.execute(text("ALTER TABLE marketplace_stores ALTER COLUMN activity_type TYPE TEXT"))
        await conn.execute(text("ALTER TABLE marketplace_stores ALTER COLUMN city TYPE TEXT"))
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
    global market_search_task, market_store_task, voice_cleanup_task, finance_outbox_task, inventory_outbox_task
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
    finance_outbox_task = asyncio.create_task(finance_outbox_worker())
    inventory_outbox_task = asyncio.create_task(inventory_outbox_worker())

@app.on_event('shutdown')
async def stop_market_search_scheduler():
    for task in (market_search_task, market_store_task, voice_cleanup_task, finance_outbox_task, inventory_outbox_task):
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


@app.get("/")
async def root():
    return {"name": "Auto Parts Platform", "version": "4.1.0"}
