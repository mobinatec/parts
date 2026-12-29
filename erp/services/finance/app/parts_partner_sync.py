import asyncio
import hashlib
import hmac
import json
import os
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

import httpx
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from .database import engine
from .models import BusinessPartner, PartnerContract, PartsPartnerSyncState, ExternalCommerceOrder, ExternalCommercePayment

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
PAGE_SIZE = 200
RESOURCES = ("customers", "sellers", "orders", "payments")


def _configuration():
    enabled = os.getenv("ERP_PARTS_PARTNER_SYNC_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
    tenant_text = os.getenv("ERP_INVENTORY_TENANT_ID", "").strip()
    try:
        tenant_id = uuid.UUID(tenant_text)
    except (ValueError, TypeError):
        tenant_id = None
    return enabled, tenant_id, os.getenv("PARTS_SNAPSHOT_URL", "").strip(), os.getenv("STATOUR_FINANCE_INTEGRATION_SECRET", "").strip()


def _signed_snapshot(client: httpx.Client, url: str, secret: str, payload: dict):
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


def _source_datetime(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def upsert_business_partner(db, tenant_id: uuid.UUID, partner_type: str, payload: dict, attributes: dict | None = None):
    external_id = str(payload.get("external_id") or "").strip()
    name = str(payload.get("name") or "").strip()
    if not external_id or not name:
        raise ValueError(f"{partner_type} snapshot record is missing external_id or name")
    partner = db.scalar(select(BusinessPartner).where(
        BusinessPartner.tenant_id == tenant_id,
        BusinessPartner.partner_type == partner_type,
        BusinessPartner.external_id == external_id,
    ).with_for_update())
    if partner is None:
        partner = BusinessPartner(
            tenant_id=tenant_id,
            partner_type=partner_type,
            external_id=external_id,
            name=name[:180],
        )
        db.add(partner)
    partner.name = name[:180]
    partner.phone = str(payload.get("phone") or "")[:40]
    partner.email = str(payload.get("email") or "")[:180]
    partner.company_name = str(payload.get("company_name") or "")[:180]
    partner.city = str(payload.get("city") or "")[:100]
    partner.address = str(payload.get("address") or "")
    partner.postal_code = str(payload.get("postal_code") or "")[:20]
    partner.active = bool(payload.get("is_active", payload.get("active", True)))
    partner.attributes = attributes or {}
    partner.source_created_at = _source_datetime(payload.get("created_at"))
    partner.synced_at = datetime.now(timezone.utc)
    db.flush()
    return partner


def _decimal_value(value):
    try:
        return Decimal(str(value or "0"))
    except Exception as exc:
        raise ValueError(f"Invalid numeric value in Parts snapshot: {value!r}") from exc


def upsert_external_order(db, tenant_id: uuid.UUID, payload: dict):
    external_id = str(payload.get("external_id") or "").strip()
    if not external_id:
        raise ValueError("Parts order snapshot is missing external_id")
    row = db.scalar(select(ExternalCommerceOrder).where(
        ExternalCommerceOrder.tenant_id == tenant_id,
        ExternalCommerceOrder.external_id == external_id,
    ).with_for_update())
    if row is None:
        row = ExternalCommerceOrder(tenant_id=tenant_id, external_id=external_id)
        db.add(row)
    row.customer_external_id = str(payload.get("customer_external_id") or "")
    row.status = str(payload.get("status") or "")[:32]
    row.payment_status = str(payload.get("payment_status") or "")[:32]
    row.total = _decimal_value(payload.get("total"))
    row.subtotal = _decimal_value(payload.get("subtotal"))
    row.discount = _decimal_value(payload.get("discount"))
    row.shipping_cost = _decimal_value(payload.get("shipping_cost"))
    row.shipping_name = str(payload.get("shipping_name") or "")[:180]
    row.shipping_phone = str(payload.get("shipping_phone") or "")[:40]
    row.shipping_city = str(payload.get("shipping_city") or "")[:100]
    row.shipping_address = str(payload.get("shipping_address") or "")
    row.items = payload.get("items") if isinstance(payload.get("items"), list) else []
    row.source_created_at = _source_datetime(payload.get("created_at"))
    row.synced_at = datetime.now(timezone.utc)
    db.flush()
    return row


def upsert_external_payment(db, tenant_id: uuid.UUID, payload: dict):
    external_id = str(payload.get("external_id") or "").strip()
    if not external_id:
        raise ValueError("Parts payment snapshot is missing external_id")
    row = db.scalar(select(ExternalCommercePayment).where(
        ExternalCommercePayment.tenant_id == tenant_id,
        ExternalCommercePayment.external_id == external_id,
    ).with_for_update())
    if row is None:
        row = ExternalCommercePayment(tenant_id=tenant_id, external_id=external_id)
        db.add(row)
    row.order_external_id = str(payload.get("order_external_id") or "")
    row.customer_external_id = str(payload.get("customer_external_id") or "")
    row.gateway = str(payload.get("gateway") or "")[:80]
    row.provider_reference = str(payload.get("provider_reference") or "")[:180]
    row.amount = _decimal_value(payload.get("amount"))
    row.status = str(payload.get("status") or "")[:32]
    row.source_created_at = _source_datetime(payload.get("created_at"))
    row.verified_at = _source_datetime(payload.get("verified_at"))
    row.synced_at = datetime.now(timezone.utc)
    db.flush()
    return row


def upsert_marketplace_contract(db, tenant_id: uuid.UUID, store: dict):
    partner_id = str(store.get("external_id") or "").strip()
    if not partner_id:
        raise ValueError("Marketplace store snapshot is missing external_id")
    try:
        rate_percent = Decimal(str(store.get("commission_rate") or "0"))
    except Exception as exc:
        raise ValueError(f"Invalid commission rate for marketplace store {partner_id}") from exc
    if rate_percent < 0 or rate_percent > 100:
        raise ValueError(f"Commission rate outside 0-100 percent for marketplace store {partner_id}")
    commission_bps = int((rate_percent * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    contracts = list(db.scalars(select(PartnerContract).where(
        PartnerContract.tenant_id == tenant_id,
        PartnerContract.partner_id == partner_id,
    ).order_by(PartnerContract.id).with_for_update()).all())
    if len(contracts) > 1:
        raise ValueError(f"Multiple ERP partner contracts exist for Parts store {partner_id}; reconcile before sync")
    contract = contracts[0] if contracts else PartnerContract(
        tenant_id=tenant_id,
        partner_id=partner_id,
        name=str(store.get("name") or partner_id)[:180],
        model="marketplace",
    )
    contract.name = str(store.get("name") or partner_id)[:180]
    contract.commission_bps = commission_bps
    contract.active = str(store.get("status") or "").upper() in {"ACTIVE", "APPROVED"}
    if not contracts:
        db.add(contract)
    db.flush()


def sync_resource_once(tenant_id: uuid.UUID, resource: str, url: str, secret: str):
    if resource not in RESOURCES:
        raise ValueError("Unsupported Parts master-data resource")
    with SessionLocal.begin() as db:
        state = db.scalar(select(PartsPartnerSyncState).where(
            PartsPartnerSyncState.tenant_id == tenant_id,
            PartsPartnerSyncState.resource == resource,
        ).with_for_update())
        if state is None:
            state = PartsPartnerSyncState(tenant_id=tenant_id, resource=resource, after_id=0, supplier_after_id=0, status="SYNCING")
            db.add(state)
            db.flush()
        elif state.status == "SYNCED":
            state.after_id = 0
            state.supplier_after_id = 0
            state.status = "SYNCING"
            state.last_error = ""
        after_id = state.after_id
        supplier_after_id = state.supplier_after_id

    with httpx.Client(timeout=httpx.Timeout(30.0, connect=5.0), follow_redirects=False) as client:
        while True:
            result = _signed_snapshot(client, url, secret, {
                "resource": resource,
                "after_id": after_id,
                "supplier_after_id": supplier_after_id,
                "limit": PAGE_SIZE,
            })
            if result.get("resource") != resource or not isinstance(result.get("items"), list):
                raise ValueError(f"Parts returned invalid {resource} snapshot page")
            items = result["items"]
            has_more = bool(result.get("has_more"))
            next_after_id = int(result.get("next_after_id", after_id))
            supplier_entities = result.get("supplier_entities", []) if resource == "sellers" else []
            supplier_has_more = bool(result.get("supplier_has_more")) if resource == "sellers" else False
            next_supplier_after_id = int(result.get("supplier_next_after_id", supplier_after_id))
            if has_more and next_after_id <= after_id:
                raise ValueError(f"Parts {resource} cursor did not advance")
            if supplier_has_more and next_supplier_after_id <= supplier_after_id:
                raise ValueError("Parts supplier cursor did not advance")

            with SessionLocal.begin() as db:
                for record in items:
                    if resource == "customers":
                        upsert_business_partner(db, tenant_id, "customer", record, {"user_external_id": record.get("user_external_id")})
                    elif resource == "sellers":
                        attrs = {
                            "slug": record.get("slug"),
                            "activity_type": record.get("activity_type"),
                            "status": record.get("status"),
                            "plan_code": record.get("plan_code"),
                            "owner_user_external_id": record.get("owner_user_external_id"),
                        }
                        store_payload = {
                            **record,
                            "is_active": str(record.get("status") or "").upper() in {"ACTIVE", "APPROVED"},
                        }
                        upsert_business_partner(db, tenant_id, "marketplace_store", store_payload, attrs)
                        upsert_marketplace_contract(db, tenant_id, record)
                    elif resource == "orders":
                        upsert_external_order(db, tenant_id, record)
                    elif resource == "payments":
                        upsert_external_payment(db, tenant_id, record)
                for supplier in supplier_entities:
                    attrs = {
                        "verified": supplier.get("verified"),
                        "rating": supplier.get("rating"),
                        "delivery_days": supplier.get("delivery_days"),
                        "owner_user_external_id": supplier.get("owner_user_external_id"),
                    }
                    supplier_payload = {**supplier, "is_active": bool(supplier.get("verified"))}
                    upsert_business_partner(db, tenant_id, "supplier", supplier_payload, attrs)
                state = db.scalar(select(PartsPartnerSyncState).where(
                    PartsPartnerSyncState.tenant_id == tenant_id,
                    PartsPartnerSyncState.resource == resource,
                ).with_for_update())
                state.after_id = next_after_id
                state.supplier_after_id = next_supplier_after_id
                state.status = "SYNCING" if (has_more or supplier_has_more) else "SYNCED"
                state.last_error = ""
                state.updated_at = datetime.now(timezone.utc)
                if state.status == "SYNCED":
                    state.after_id = 0
                    state.supplier_after_id = 0
                    state.last_synced_at = datetime.now(timezone.utc)

            after_id = next_after_id
            supplier_after_id = next_supplier_after_id
            if not has_more and not supplier_has_more:
                break


def _mark_failed(tenant_id: uuid.UUID, resource: str, error: str):
    with SessionLocal.begin() as db:
        state = db.scalar(select(PartsPartnerSyncState).where(
            PartsPartnerSyncState.tenant_id == tenant_id,
            PartsPartnerSyncState.resource == resource,
        ).with_for_update())
        if state is None:
            state = PartsPartnerSyncState(tenant_id=tenant_id, resource=resource, status="FAILED")
            db.add(state)
        state.status = "FAILED"
        state.last_error = error[:1000]
        state.updated_at = datetime.now(timezone.utc)


async def parts_partner_sync_worker():
    while True:
        enabled, tenant_id, url, secret = _configuration()
        if not enabled or tenant_id is None or not url or not secret:
            await asyncio.sleep(30)
            continue
        for resource in RESOURCES:
            try:
                await asyncio.to_thread(sync_resource_once, tenant_id, resource, url, secret)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                await asyncio.to_thread(_mark_failed, tenant_id, resource, f"{type(exc).__name__}: {exc}")
        await asyncio.sleep(300)
