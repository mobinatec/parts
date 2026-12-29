import asyncio
import hashlib
import hmac
import json
import os
import time
import uuid
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from .database import engine
from .models import Item, PartsCatalogSyncState

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
PAGE_SIZE = 250


def _configuration():
    enabled = os.getenv("ERP_PARTS_PRODUCT_SYNC_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
    tenant_text = os.getenv("ERP_INVENTORY_TENANT_ID", "").strip()
    try:
        tenant_id = uuid.UUID(tenant_text)
    except (ValueError, TypeError):
        tenant_id = None
    return (
        enabled,
        tenant_id,
        os.getenv("PARTS_SNAPSHOT_URL", "").strip(),
        os.getenv("STATOUR_FINANCE_INTEGRATION_SECRET", "").strip(),
    )


def upsert_parts_product(db, tenant_id: uuid.UUID, product: dict) -> str:
    external_id = str(product.get("external_id") or "").strip()
    sku = str(product.get("sku") or "").strip()
    name = str(product.get("name") or "").strip()
    if not external_id or not name:
        raise ValueError("Parts product is missing external_id or name")
    if not sku:
        return "skipped_no_sku"

    item = db.scalar(select(Item).where(
        Item.tenant_id == tenant_id,
        Item.source_system == "parts",
        Item.source_external_id == external_id,
    ).with_for_update())
    if item is None:
        item = db.scalar(select(Item).where(
            Item.tenant_id == tenant_id,
            Item.sku == sku,
        ).with_for_update())
        if item is not None:
            if item.source_system != "manual" or item.source_external_id:
                raise ValueError(f"SKU {sku} is already mapped to a different ERP item")
            item.source_system = "parts"
            item.source_external_id = external_id
            action = "adopted"
        else:
            item = Item(
                tenant_id=tenant_id,
                sku=sku,
                name=name,
                unit=str(product.get("unit") or "piece")[:24],
                source_system="parts",
                source_external_id=external_id,
            )
            db.add(item)
            action = "created"
    else:
        conflicting = db.scalar(select(Item.id).where(
            Item.tenant_id == tenant_id,
            Item.sku == sku,
            Item.id != item.id,
        ))
        if conflicting:
            raise ValueError(f"SKU {sku} is already assigned to another ERP item")
        action = "updated"

    item.sku = sku
    item.name = name[:200]
    item.unit = str(product.get("unit") or "piece")[:24]
    item.category = (str(product.get("category") or "")[:120] or None)
    item.brand = (str(product.get("brand") or "")[:120] or None)
    item.is_active = bool(product.get("is_active", True))
    db.flush()
    return action


def _signed_request(client: httpx.Client, url: str, secret: str, payload: dict):
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    timestamp = str(int(time.time()))
    signature = hmac.new(secret.encode("utf-8"), timestamp.encode("ascii") + b"." + raw, hashlib.sha256).hexdigest()
    response = client.post(url, content=raw, headers={
        "Content-Type": "application/json",
        "X-Statour-Timestamp": timestamp,
        "X-Statour-Signature": signature,
    })
    response.raise_for_status()
    return response.json()


def sync_products_once(tenant_id: uuid.UUID, url: str, secret: str):
    with SessionLocal.begin() as db:
        state = db.get(PartsCatalogSyncState, (tenant_id, "products"))
        if state is None:
            state = PartsCatalogSyncState(tenant_id=tenant_id, resource="products", cursor=0, status="SYNCING")
            db.add(state)
            db.flush()
        elif state.status in {"SYNCED", "SYNCED_WITH_WARNINGS"}:
            state.cursor = 0
            state.skipped_count = 0
            state.status = "SYNCING"
            state.last_error = ""
        cursor = state.cursor

    created = updated = adopted = skipped = 0
    with httpx.Client(timeout=httpx.Timeout(30.0, connect=5.0), follow_redirects=False) as client:
        while True:
            result = _signed_request(client, url, secret, {
                "resource": "products",
                "after_id": cursor,
                "limit": PAGE_SIZE,
            })
            if result.get("resource") != "products" or not isinstance(result.get("items"), list):
                raise ValueError("Parts returned an invalid products snapshot page")
            items = result["items"]
            next_cursor = int(result.get("next_after_id", cursor))
            has_more = bool(result.get("has_more"))
            if has_more and next_cursor <= cursor:
                raise ValueError("Parts product snapshot cursor did not advance")
            page_skipped = 0
            with SessionLocal.begin() as db:
                for product in items:
                    action = upsert_parts_product(db, tenant_id, product)
                    if action == "created":
                        created += 1
                    elif action == "updated":
                        updated += 1
                    elif action == "adopted":
                        adopted += 1
                    elif action == "skipped_no_sku":
                        skipped += 1
                        page_skipped += 1
                state = db.get(PartsCatalogSyncState, (tenant_id, "products"))
                state.cursor = next_cursor if has_more else 0
                state.skipped_count += page_skipped
                state.status = "SYNCING" if has_more else ("SYNCED_WITH_WARNINGS" if state.skipped_count else "SYNCED")
                state.last_error = (f"{state.skipped_count} products skipped because SKU/OEM is missing" if state.skipped_count else "")
                state.updated_at = datetime.now(timezone.utc)
                if not has_more:
                    state.last_synced_at = datetime.now(timezone.utc)
            cursor = next_cursor
            if not has_more:
                break
    return {"created": created, "updated": updated, "adopted": adopted, "skipped_no_sku": skipped}


def _mark_sync_failed(tenant_id: uuid.UUID, error: str):
    with SessionLocal.begin() as db:
        state = db.get(PartsCatalogSyncState, (tenant_id, "products"))
        if state is None:
            state = PartsCatalogSyncState(tenant_id=tenant_id, resource="products", cursor=0)
            db.add(state)
        state.status = "FAILED"
        state.last_error = error[:1000]
        state.updated_at = datetime.now(timezone.utc)


async def parts_product_sync_worker():
    while True:
        enabled, tenant_id, url, secret = _configuration()
        if not enabled or tenant_id is None or not url or not secret:
            await asyncio.sleep(30)
            continue
        try:
            await asyncio.to_thread(sync_products_once, tenant_id, url, secret)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await asyncio.to_thread(_mark_sync_failed, tenant_id, f"{type(exc).__name__}: {exc}")
        await asyncio.sleep(300)
