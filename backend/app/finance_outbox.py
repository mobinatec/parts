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
from .models import FinanceOutboxEvent

BATCH_SIZE = 10
MAX_ATTEMPTS = 12


def _configuration():
    return (
        os.getenv("ERP_FINANCE_INTEGRATION_URL", "").strip(),
        os.getenv("STATOUR_FINANCE_INTEGRATION_SECRET", "").strip(),
        os.getenv("ERP_FINANCE_TENANT_ID", "").strip(),
    )


async def _claim_batch():
    now = datetime.utcnow()
    stale = now - timedelta(minutes=5)
    async with SessionLocal() as db:
        query = (
            select(FinanceOutboxEvent)
            .where(
                FinanceOutboxEvent.event_type.like("commerce.%"),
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
        return [(row.id, row.event_id, dict(row.payload), row.tenant_id) for row in rows]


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
            else:
                row.status = "PENDING"
                row.available_at = now + timedelta(seconds=min(3600, 2 ** min(row.attempts, 11)))
        await db.commit()


async def _deliver(client: httpx.AsyncClient, item, url: str, secret: str, tenant_id: str):
    event_pk, event_id, payload, stored_tenant = item
    effective_tenant = stored_tenant or tenant_id
    if not effective_tenant:
        await _finish(event_pk, success=False, error="ERP_FINANCE_TENANT_ID is not configured")
        return
    payload["tenant_id"] = effective_tenant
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


async def finance_outbox_worker():
    while True:
        url, secret, tenant_id = _configuration()
        if not url or not secret or not tenant_id:
            await asyncio.sleep(30)
            continue
        try:
            batch = await _claim_batch()
            if not batch:
                await asyncio.sleep(3)
                continue
            async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=5.0), follow_redirects=False) as client:
                for item in batch:
                    await _deliver(client, item, url, secret, tenant_id)
        except asyncio.CancelledError:
            raise
        except Exception:
            await asyncio.sleep(5)
