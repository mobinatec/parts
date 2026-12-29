import asyncio
import hashlib
import hmac
import json
import os
import time
from datetime import datetime, timedelta

import httpx
from sqlalchemy import and_, or_, select

from .db import SessionLocal
from .models import FinanceOutboxEvent, Order, OrderTrackingEvent

BATCH_SIZE = 10
MAX_ATTEMPTS = 12


def _configuration():
    return (
        os.getenv("ERP_INVENTORY_INTEGRATION_URL", "").strip(),
        os.getenv("STATOUR_FINANCE_INTEGRATION_SECRET", "").strip(),
    )


async def _claim_batch():
    now = datetime.utcnow()
    stale = now - timedelta(minutes=5)
    async with SessionLocal() as db:
        query = (
            select(FinanceOutboxEvent)
            .where(
                FinanceOutboxEvent.event_type.like("inventory.%"),
                FinanceOutboxEvent.available_at <= now,
                or_(
                    FinanceOutboxEvent.status == "PENDING",
                    and_(FinanceOutboxEvent.status == "PROCESSING", FinanceOutboxEvent.locked_at < stale),
                ),
            )
            .order_by(FinanceOutboxEvent.id)
            .limit(BATCH_SIZE)
            .with_for_update(skip_locked=True)
        )
        rows = list((await db.scalars(query)).all())
        for row in rows:
            row.status = "PROCESSING"
            row.locked_at = now
        await db.commit()
        return [(row.id, row.event_id, dict(row.payload)) for row in rows]


async def _finish(event_pk: int, *, success: bool, error: str = ""):
    now = datetime.utcnow()
    async with SessionLocal() as db:
        row = await db.get(FinanceOutboxEvent, event_pk)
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
                try:
                    order_id = int(row.payload.get("order_id"))
                    order = await db.get(Order, order_id)
                    if order and order.status not in {"CANCELLED", "FULFILLED"}:
                        order.status = "STOCK_REVIEW"
                        db.add(OrderTrackingEvent(
                            order_id=order.id,
                            status="STOCK_REVIEW",
                            title="نیازمند بررسی موجودی ERP",
                            description="رزرو موجودی در ERP پس از تلاش‌های مجدد ناموفق بود؛ پرداخت سفارش تا رفع مغایرت مسدود است.",
                        ))
                except (TypeError, ValueError):
                    pass
            else:
                row.status = "PENDING"
                row.available_at = now + timedelta(seconds=min(3600, 2 ** min(row.attempts, 11)))
        await db.commit()


async def _deliver(client: httpx.AsyncClient, item, url: str, secret: str):
    event_pk, event_id, payload = item
    payload["event_id"] = event_id
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    timestamp = str(int(time.time()))
    signature = hmac.new(secret.encode("utf-8"), timestamp.encode("ascii") + b"." + raw, hashlib.sha256).hexdigest()
    try:
        response = await client.post(url, content=raw, headers={
            "Content-Type": "application/json",
            "X-Statour-Timestamp": timestamp,
            "X-Statour-Signature": signature,
        })
        response.raise_for_status()
        await _finish(event_pk, success=True)
    except Exception as exc:
        await _finish(event_pk, success=False, error=f"{type(exc).__name__}: {exc}")


async def inventory_outbox_worker():
    while True:
        url, secret = _configuration()
        if not url or not secret:
            await asyncio.sleep(30)
            continue
        try:
            batch = await _claim_batch()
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
