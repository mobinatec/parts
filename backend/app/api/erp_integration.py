import hashlib
import hmac
import json
import os
import time
from typing import Literal
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, String, DateTime, BigInteger, func, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..models import Base, User, Part, Order, OrderItem, PaymentTransaction, MarketplaceStore, Supplier

router = APIRouter(prefix="/integrations/erp", tags=["ERP integration"])


class ERPIntegrationInbox(Base):
    __tablename__ = "erp_integration_inbox"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(String(120), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="APPLIED")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    __table_args__ = (UniqueConstraint("event_id", name="uq_erp_integration_event_id"),)


class ERPStockProjectionState(Base):
    __tablename__ = "erp_stock_projection_state"
    sku: Mapped[str] = mapped_column(String(80), primary_key=True)
    source_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    event_id: Mapped[str] = mapped_column(String(120), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


def _verify(raw: bytes, timestamp: str, signature: str):
    secret = os.getenv("STATOUR_FINANCE_INTEGRATION_SECRET", "").strip()
    if not secret:
        raise HTTPException(503, "ERP integration secret is not configured")
    try:
        sent_at = int(timestamp)
    except (TypeError, ValueError):
        raise HTTPException(401, "Invalid integration timestamp")
    if abs(int(time.time()) - sent_at) > 300:
        raise HTTPException(401, "Integration request expired")
    expected = hmac.new(secret.encode(), timestamp.encode("ascii") + b"." + raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature or ""):
        raise HTTPException(401, "Invalid integration signature")


async def _signed_body(request: Request, x_statour_timestamp: str = Header(default=""), x_statour_signature: str = Header(default="")):
    raw = await request.body()
    if len(raw) > 1_000_000:
        raise HTTPException(413, "Integration payload too large")
    _verify(raw, x_statour_timestamp, x_statour_signature)
    try:
        return json.loads(raw or b"{}")
    except (ValueError, TypeError):
        raise HTTPException(400, "Invalid JSON payload")


class SnapshotRequest(BaseModel):
    resource: Literal["customers", "sellers", "products", "orders", "payments"]
    after_id: int = Field(default=0, ge=0)
    limit: int = Field(default=100, ge=1, le=250)


class StockProjection(BaseModel):
    event_id: str = Field(min_length=8, max_length=120)
    sku: str = Field(min_length=1, max_length=80)
    available_quantity: int = Field(ge=0)
    source_version: int = Field(ge=1)


_SNAPSHOT_ALLOWED_FIELDS = {
    "customers": {"external_id", "company_name", "city", "is_active", "created_at"},
    "sellers": {"external_id", "entity_type", "name", "slug", "city", "activity_type",
                "status", "plan_code", "commission_rate", "created_at"},
    "products": {"external_id", "sku", "name", "category", "brand", "unit", "price",
                 "legacy_site_quantity", "is_active", "price_on_request", "image_url"},
    "orders": {"external_id", "customer_external_id", "total", "subtotal", "discount", "shipping_cost", "status",
               "payment_status", "shipping_city", "created_at", "items"},
    "payments": {"external_id", "order_external_id", "gateway", "amount", "status",
                 "created_at", "verified_at"},
}
_ORDER_ITEM_ALLOWED_FIELDS = {
    "external_id", "product_external_id", "sku", "name", "quantity", "unit_price",
    "seller_external_id", "platform_commission", "seller_net",
}
_SUPPLIER_ALLOWED_FIELDS = {
    "external_id", "entity_type", "name", "city", "verified", "rating", "delivery_days",
}


def sanitize_snapshot_item(resource: str, row: dict) -> dict:
    """Allowlist operational snapshot fields; customer_external_id is an opaque join key only."""
    allowed = _SNAPSHOT_ALLOWED_FIELDS[resource]
    clean = {key: value for key, value in row.items() if key in allowed}
    if resource == "customers":
        # Do not export full names or contact details. Use a business name or a stable opaque label.
        clean["name"] = str(row.get("company_name") or f"مشتری {row.get('external_id', '')}")
    elif resource == "orders":
        clean["items"] = [
            {key: value for key, value in item.items() if key in _ORDER_ITEM_ALLOWED_FIELDS}
            for item in row.get("items", []) if isinstance(item, dict)
        ]
    return clean


def sanitize_supplier_item(row: dict) -> dict:
    """Keep supplier business metadata while removing personal contact and owner identifiers."""
    return {key: value for key, value in row.items() if key in _SUPPLIER_ALLOWED_FIELDS}


@router.post("/snapshot")
async def export_snapshot(
    request: Request,
    x_statour_timestamp: str = Header(default=""),
    x_statour_signature: str = Header(default=""),
    db: AsyncSession = Depends(get_db),
):
    payload = await _signed_body(request, x_statour_timestamp, x_statour_signature)
    query = SnapshotRequest.model_validate(payload)
    if query.resource == "customers":
        rows = (await db.scalars(select(User).where(User.id > query.after_id, User.role == "CUSTOMER").order_by(User.id).limit(query.limit))).all()
        data = [{
            "external_id": str(x.id), "name": x.full_name, "phone": x.phone, "email": x.email,
            "company_name": x.company_name, "city": x.city, "address": x.address,
            "postal_code": x.postal_code, "is_active": x.is_active,
            "created_at": x.created_at.isoformat() if x.created_at else None,
        } for x in rows]
    elif query.resource == "sellers":
        stores = (await db.scalars(select(MarketplaceStore).where(MarketplaceStore.id > query.after_id).order_by(MarketplaceStore.id).limit(query.limit))).all()
        supplier_rows = (await db.scalars(select(Supplier).where(Supplier.id > query.after_id).order_by(Supplier.id).limit(query.limit))).all()
        data = [{
            "external_id": str(x.id), "entity_type": "marketplace_store", "owner_user_external_id": str(x.owner_user_id),
            "name": x.name, "slug": x.slug, "phone": x.phone, "city": x.city, "address": x.address,
            "activity_type": x.activity_type, "status": x.status, "plan_code": x.plan_code,
            "commission_rate": str(x.commission_rate or 0), "payout_iban": x.payout_iban,
            "payout_name": x.payout_name, "created_at": x.created_at.isoformat() if x.created_at else None,
        } for x in stores]
        supplier_entities = [{
            "external_id": str(x.id), "entity_type": "supplier", "name": x.name, "city": x.city,
            "phone": x.phone, "verified": x.verified, "rating": str(x.rating or 0),
            "delivery_days": x.delivery_days, "owner_user_external_id": str(x.owner_user_id) if x.owner_user_id else None,
        } for x in supplier_rows]
    elif query.resource == "products":
        rows = (await db.scalars(select(Part).where(Part.id > query.after_id).order_by(Part.id).limit(query.limit))).all()
        data = [{
            "external_id": str(x.id), "sku": x.oem, "name": x.name, "category": x.category,
            "brand": x.brand, "unit": "piece", "price": str(x.price or 0),
            "legacy_site_quantity": int(x.stock or 0), "is_active": bool(x.active),
            "price_on_request": bool(x.price_on_request), "image_url": x.image_url,
        } for x in rows]
    elif query.resource == "orders":
        rows = (await db.scalars(select(Order).where(Order.id > query.after_id).order_by(Order.id).limit(query.limit))).all()
        data = []
        for x in rows:
            lines = (await db.scalars(select(OrderItem).where(OrderItem.order_id == x.id).order_by(OrderItem.id))).all()
            data.append({
                "external_id": str(x.id), "customer_external_id": str(x.user_id),
                "total": str(x.total or 0), "subtotal": str(x.subtotal or 0),
                "discount": str(x.discount or 0), "shipping_cost": str(x.shipping_cost or 0),
                "status": x.status, "payment_status": x.payment_status,
                "shipping_name": x.shipping_name, "shipping_phone": x.shipping_phone,
                "shipping_city": x.shipping_city, "shipping_address": x.shipping_address,
                "created_at": x.created_at.isoformat() if x.created_at else None,
                "items": [{
                    "external_id": str(line.id), "product_external_id": str(line.part_id),
                    "sku": line.product_oem, "name": line.product_name,
                    "quantity": line.quantity, "unit_price": str(line.unit_price or 0),
                    "seller_external_id": str(line.seller_store_id) if line.seller_store_id else None,
                    "platform_commission": str(line.platform_commission or 0),
                    "seller_net": str(line.seller_net or 0),
                } for line in lines],
            })
    else:
        rows = (await db.scalars(select(PaymentTransaction).where(PaymentTransaction.id > query.after_id).order_by(PaymentTransaction.id).limit(query.limit))).all()
        data = [{
            "external_id": str(x.id), "order_external_id": str(x.order_id),
            "customer_external_id": str(x.user_id), "gateway": x.gateway,
            "provider_reference": x.ref_id, "amount": str(x.amount or 0),
            "status": x.status, "created_at": x.created_at.isoformat() if x.created_at else None,
            "verified_at": x.verified_at.isoformat() if x.verified_at else None,
        } for x in rows]
    data = [sanitize_snapshot_item(query.resource, row) for row in data]
    next_after_id = int(data[-1]["external_id"]) if data else query.after_id
    result = {"resource": query.resource, "items": data, "count": len(data), "next_after_id": next_after_id, "has_more": len(data) == query.limit}
    if query.resource == "sellers":
        result["supplier_entities"] = [sanitize_supplier_item(row) for row in supplier_entities]
        result["supplier_next_after_id"] = int(supplier_entities[-1]["external_id"]) if supplier_entities else query.after_id
        result["supplier_has_more"] = len(supplier_entities) == query.limit
    return result


@router.post("/stock-projection")
async def apply_stock_projection(
    request: Request,
    x_statour_timestamp: str = Header(default=""),
    x_statour_signature: str = Header(default=""),
    db: AsyncSession = Depends(get_db),
):
    payload = await _signed_body(request, x_statour_timestamp, x_statour_signature)
    event = StockProjection.model_validate(payload)
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    existing = await db.scalar(select(ERPIntegrationInbox).where(ERPIntegrationInbox.event_id == event.event_id))
    if existing:
        if existing.payload_hash != digest:
            raise HTTPException(409, "Event ID was already used with a different payload")
        return {"ok": True, "duplicate": True, "event_id": event.event_id, "status": existing.status}
    product = await db.scalar(select(Part).where(Part.oem == event.sku).with_for_update())
    if not product:
        raise HTTPException(404, "Product SKU is not mapped in Parts")
    state = await db.scalar(select(ERPStockProjectionState).where(ERPStockProjectionState.sku == event.sku).with_for_update())
    if state and event.source_version <= state.source_version:
        raise HTTPException(409, "Stale stock projection version")
    product.stock = event.available_quantity
    if state:
        state.source_version = event.source_version
        state.event_id = event.event_id
    else:
        db.add(ERPStockProjectionState(sku=event.sku, source_version=event.source_version, event_id=event.event_id))
    db.add(ERPIntegrationInbox(event_id=event.event_id, event_type="inventory.stock.projected", payload_hash=digest, status="APPLIED"))
    await db.commit()
    return {"ok": True, "duplicate": False, "event_id": event.event_id, "sku": event.sku, "available_quantity": product.stock, "source_version": event.source_version}
