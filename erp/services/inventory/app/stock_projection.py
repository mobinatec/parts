import asyncio
import hashlib
import hmac
import json
import os
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import sessionmaker

from .database import engine
from .models import StockProjectionOutbox

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
BATCH_SIZE = 50
MAX_ATTEMPTS = 12


def _configuration():
    enabled = os.getenv("ERP_STOCK_PROJECTION_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
    tenant_value = os.getenv("ERP_INVENTORY_TENANT_ID", "").strip()
    try:
        tenant_id = uuid.UUID(tenant_value)
    except (ValueError, TypeError):
        tenant_id = None
    return (
        enabled,
        os.getenv("PARTS_STOCK_PROJECTION_URL", "").strip(),
        os.getenv("STATOUR_FINANCE_INTEGRATION_SECRET", "").strip(),
        tenant_id,
    )


def _claim_batch(tenant_id):
    now = datetime.now(timezone.utc)
    stale = now - timedelta(minutes=5)
    with SessionLocal.begin() as db:
        rows = list(db.scalars(
            select(StockProjectionOutbox)
            .where(
                StockProjectionOutbox.tenant_id == tenant_id,
                StockProjectionOutbox.available_at <= now,
                or_(
                    StockProjectionOutbox.status == "PENDING",
                    and_(StockProjectionOutbox.status == "PROCESSING", StockProjectionOutbox.locked_at < stale),
                ),
            )
            .order_by(StockProjectionOutbox.id)
            .limit(BATCH_SIZE)
            .with_for_update(skip_locked=True)
        ).all())
        for row in rows:
            row.status = "PROCESSING"
            row.locked_at = now
        db.flush()
        return [(row.id, row.event_id, row.sku, row.available_quantity, row.source_version) for row in rows]


def _finish(event_pk: int, *, success: bool, error: str = ""):
    now = datetime.now(timezone.utc)
    with SessionLocal.begin() as db:
        row = db.get(StockProjectionOutbox, event_pk)
        if not row:
            return
        row.locked_at = None
        if success:
            row.status = "SENT"
            row.delivered_at = now
            row.last_error = ""
        else:
            row.attempts += 1
            row.last_error = error[:1000]
            if row.attempts >= MAX_ATTEMPTS:
                row.status = "FAILED"
            else:
                row.status = "PENDING"
                row.available_at = now + timedelta(seconds=min(3600, 2 ** min(row.attempts, 11)))


async def _deliver(client: httpx.AsyncClient, item, url: str, secret: str):
    event_pk, event_id, sku, available_quantity, source_version = item
    payload = {
        "event_id": event_id,
        "sku": sku,
        "available_quantity": int(available_quantity),
        "source_version": int(source_version),
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    timestamp = str(int(time.time()))
    signature = hmac.new(secret.encode("utf-8"), timestamp.encode("ascii") + b"." + raw, hashlib.sha256).hexdigest()
    try:
        response = await client.post(url, content=raw, headers={
            "Content-Type": "application/json",
            "X-Statour-Timestamp": timestamp,
            "X-Statour-Signature": signature,
        })
        if response.status_code == 409 and "Stale stock projection version" in response.text:
            await asyncio.to_thread(_finish, event_pk, success=True)
            return
        response.raise_for_status()
        await asyncio.to_thread(_finish, event_pk, success=True)
    except Exception as exc:
        await asyncio.to_thread(_finish, event_pk, success=False, error=f"{type(exc).__name__}: {exc}")


async def stock_projection_worker():
    while True:
        enabled, url, secret, tenant_id = _configuration()
        if not enabled or not url or not secret or not tenant_id:
            await asyncio.sleep(30)
            continue
        try:
            batch = await asyncio.to_thread(_claim_batch, tenant_id)
            if not batch:
                await asyncio.sleep(3)
                continue
            async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=5.0), follow_redirects=False) as client:
                for item in batch:
                    await _deliver(client, item, url, secret)
        except asyncio.CancelledError:
            raise
        except Exception:
            await asyncio.sleep(5)
