import os
import uuid
import asyncio
import hmac
import hashlib
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.orm import sessionmaker

from .database import engine
from .models import Base, Item, StockBalance, StockMovement, Warehouse, WarehouseLocation, StockReservation, StockCount, Supplier, PurchaseOrder, PurchaseOrderLine, PurchaseReceipt, PurchaseReceiptLine, StockProjectionOutbox, PartsCatalogSyncState

from .stock_projection import stock_projection_worker
from .parts_catalog_sync import parts_product_sync_worker

SERVICE = os.getenv("SERVICE_NAME", "erp-inventory")
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
app = FastAPI(title="ERP Inventory", version="0.2.0", docs_url="/docs")


def enqueue_stock_projection(db, tenant_id: uuid.UUID, item_id: uuid.UUID):
    enabled = os.getenv("ERP_STOCK_PROJECTION_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
    configured_tenant = os.getenv("ERP_INVENTORY_TENANT_ID", "").strip()
    try:
        configured_tenant_id = uuid.UUID(configured_tenant)
    except (ValueError, TypeError):
        return None
    if not enabled or tenant_id != configured_tenant_id:
        return None
    item = db.scalar(select(Item).where(Item.id == item_id, Item.tenant_id == tenant_id))
    if not item:
        return None
    on_hand = db.scalar(select(func.coalesce(func.sum(StockBalance.quantity), 0)).where(
        StockBalance.tenant_id == tenant_id, StockBalance.item_id == item_id,
    )) or Decimal("0")
    reserved = db.scalar(select(func.coalesce(func.sum(StockReservation.quantity), 0)).where(
        StockReservation.tenant_id == tenant_id, StockReservation.item_id == item_id,
        StockReservation.status == "reserved",
    )) or Decimal("0")
    available_quantity = max(0, int(on_hand - reserved))
    event = StockProjectionOutbox(
        tenant_id=tenant_id,
        sku=item.sku,
        available_quantity=available_quantity,
        source_version=0,
        event_id=f"erp-stock-{uuid.uuid4()}",
        status="PENDING",
    )
    db.add(event)
    db.flush()
    event.source_version = event.id
    return event


@app.on_event("startup")
async def start_stock_projection_worker():
    app.state.stock_projection_task = asyncio.create_task(stock_projection_worker())
    app.state.parts_product_sync_task = asyncio.create_task(parts_product_sync_worker())


@app.on_event("shutdown")
async def stop_stock_projection_worker():
    for task_name in ("stock_projection_task", "parts_product_sync_task"):
        task = getattr(app.state, task_name, None)
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass



class WarehouseInput(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=160)


class ItemInput(BaseModel):
    sku: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=200)
    unit: str = Field(default="piece", min_length=1, max_length=24)


class MovementInput(BaseModel):
    item_id: uuid.UUID
    quantity: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    movement_type: Literal["receipt", "issue"]
    warehouse_id: uuid.UUID
    reference: str | None = Field(default=None, max_length=120)


class TransferInput(BaseModel):
    item_id: uuid.UUID
    source_warehouse_id: uuid.UUID
    destination_warehouse_id: uuid.UUID
    quantity: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    reference: str | None = Field(default=None, max_length=120)


class ReservationInput(BaseModel):
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    quantity: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    reference: str | None = Field(default=None, max_length=120)


class LocationInput(BaseModel):
    warehouse_id: uuid.UUID
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=160)


class StockCountInput(BaseModel):
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    counted_quantity: Decimal = Field(ge=0, max_digits=20, decimal_places=6)
    note: str | None = Field(default=None, max_length=500)



class SupplierInput(BaseModel):
    code: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=200)
    contact_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=254)


class PurchaseOrderLineInput(BaseModel):
    item_id: uuid.UUID
    quantity: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    unit_cost_minor: int = Field(default=0, ge=0)


class PurchaseOrderInput(BaseModel):
    supplier_id: uuid.UUID
    reference: str = Field(min_length=1, max_length=100)
    currency: str = Field(default="IRR", min_length=3, max_length=3)
    lines: list[PurchaseOrderLineInput] = Field(min_length=1, max_length=250)


class PurchaseReceiptLineInput(BaseModel):
    purchase_order_line_id: uuid.UUID
    quantity: Decimal = Field(gt=0, max_digits=20, decimal_places=6)


class PurchaseReceiptInput(BaseModel):
    warehouse_id: uuid.UUID
    reference: str | None = Field(default=None, max_length=120)
    lines: list[PurchaseReceiptLineInput] = Field(min_length=1, max_length=250)


def tenant_uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="X-Tenant-ID must be a UUID")


@app.on_event("startup")
def initialize_schema():
    # Alembic runs before the production process; create_all remains a local-dev/test convenience.
    runtime = os.getenv("ERP_ENV", os.getenv("ENVIRONMENT", "development")).lower()
    if runtime != "production":
        Base.metadata.create_all(bind=engine)




class PartsReservationInput(BaseModel):
    tenant_id: str
    event_id: str = Field(min_length=8, max_length=120)
    order_id: str = Field(min_length=1, max_length=80)
    order_line_id: str = Field(min_length=1, max_length=80)
    sku: str = Field(min_length=1, max_length=80)
    quantity: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    warehouse_code: str = Field(min_length=1, max_length=40)


@app.post("/internal/v1/integrations/parts/reservations", status_code=201)
def reserve_parts_order(payload: PartsReservationInput, x_tenant_id: str = Header(...), x_erp_service_token: str = Header(default="")):
    expected_token = os.getenv("ERP_INTERNAL_SERVICE_TOKEN", "")
    if not expected_token or not hmac.compare_digest(x_erp_service_token, expected_token):
        raise HTTPException(401, "ERP service authentication required")
    tenant_id = tenant_uuid(x_tenant_id)
    if tenant_uuid(payload.tenant_id) != tenant_id:
        raise HTTPException(403, "Payload tenant does not match authenticated tenant")
    with SessionLocal.begin() as db:
        item = db.scalar(select(Item).where(Item.tenant_id == tenant_id, Item.sku == payload.sku, Item.is_active.is_(True)))
        warehouse = db.scalar(select(Warehouse).where(Warehouse.tenant_id == tenant_id, Warehouse.code == payload.warehouse_code, Warehouse.is_active.is_(True)))
        if not item or not warehouse:
            raise HTTPException(404, "ERP item SKU or warehouse mapping was not found")
        reference = f"parts-order:{payload.order_id}:line:{payload.order_line_id}"
        existing = db.scalar(select(StockReservation).where(StockReservation.tenant_id == tenant_id, StockReservation.idempotency_key == payload.event_id))
        if existing:
            same_request = existing.item_id == item.id and existing.warehouse_id == warehouse.id and existing.quantity == payload.quantity and existing.reference == reference
            if not same_request:
                raise HTTPException(409, "Event ID was already used for a different reservation")
            return {"reservation_id": str(existing.id), "status": existing.status, "replayed": True}
        balance = db.scalar(select(StockBalance).where(StockBalance.tenant_id == tenant_id, StockBalance.item_id == item.id, StockBalance.warehouse_id == warehouse.id).with_for_update())
        on_hand = balance.quantity if balance else Decimal("0")
        reserved = db.scalar(select(func.coalesce(func.sum(StockReservation.quantity), 0)).where(StockReservation.tenant_id == tenant_id, StockReservation.item_id == item.id, StockReservation.warehouse_id == warehouse.id, StockReservation.status == "reserved")) or Decimal("0")
        if on_hand - reserved < payload.quantity:
            raise HTTPException(409, "Insufficient available stock to reserve")
        row = StockReservation(tenant_id=tenant_id, item_id=item.id, warehouse_id=warehouse.id, quantity=payload.quantity, reference=reference, idempotency_key=payload.event_id)
        db.add(row)
        db.flush()
        enqueue_stock_projection(db, tenant_id, item.id)
        return {"reservation_id": str(row.id), "status": row.status, "available_after_reservation": str(on_hand - reserved - payload.quantity), "replayed": False}



class PartsReservationTransitionInput(BaseModel):
    tenant_id: str
    order_id: str
    order_line_id: str


@app.post("/internal/v1/integrations/parts/reservations/{event_id}/release")
def release_parts_reservation(event_id: str, payload: PartsReservationTransitionInput, x_tenant_id: str = Header(...), x_erp_service_token: str = Header(default="")):
    expected_token = os.getenv("ERP_INTERNAL_SERVICE_TOKEN", "")
    if not expected_token or not hmac.compare_digest(x_erp_service_token, expected_token):
        raise HTTPException(401, "ERP service authentication required")
    tenant_id = tenant_uuid(x_tenant_id)
    if tenant_uuid(payload.tenant_id) != tenant_id:
        raise HTTPException(403, "Payload tenant does not match authenticated tenant")
    reference = f"parts-order:{payload.order_id}:line:{payload.order_line_id}"
    if len(reference) > 120:
        raise HTTPException(422, "Order and line identifiers exceed the supported reference length")
    with SessionLocal.begin() as db:
        row = db.scalar(select(StockReservation).where(StockReservation.tenant_id == tenant_id, StockReservation.idempotency_key == event_id, StockReservation.reference == reference).with_for_update())
        if not row:
            raise HTTPException(404, "Parts reservation not found")
        if row.status == "released":
            return {"reservation_id": str(row.id), "status": row.status, "replayed": True}
        if row.status != "reserved":
            raise HTTPException(409, "Only active reservations can be released")
        row.status = "released"
        enqueue_stock_projection(db, tenant_id, row.item_id)
        return {"reservation_id": str(row.id), "status": row.status, "replayed": False}


@app.post("/internal/v1/integrations/parts/reservations/{event_id}/fulfill")
def fulfill_parts_reservation(event_id: str, payload: PartsReservationTransitionInput, x_tenant_id: str = Header(...), x_erp_service_token: str = Header(default="")):
    expected_token = os.getenv("ERP_INTERNAL_SERVICE_TOKEN", "")
    if not expected_token or not hmac.compare_digest(x_erp_service_token, expected_token):
        raise HTTPException(401, "ERP service authentication required")
    tenant_id = tenant_uuid(x_tenant_id)
    if tenant_uuid(payload.tenant_id) != tenant_id:
        raise HTTPException(403, "Payload tenant does not match authenticated tenant")
    reference = f"parts-order:{payload.order_id}:line:{payload.order_line_id}"
    fulfillment_key = hashlib.sha256(f"{event_id}:fulfill".encode("utf-8")).hexdigest()
    with SessionLocal.begin() as db:
        row = db.scalar(select(StockReservation).where(StockReservation.tenant_id == tenant_id, StockReservation.idempotency_key == event_id, StockReservation.reference == reference).with_for_update())
        if not row:
            raise HTTPException(404, "Parts reservation not found")
        movement = db.scalar(select(StockMovement).where(StockMovement.tenant_id == tenant_id, StockMovement.idempotency_key == fulfillment_key))
        if movement:
            return {"reservation_id": str(row.id), "status": row.status, "replayed": True}
        if row.status != "reserved":
            raise HTTPException(409, "Only active reservations can be fulfilled")
        balance = db.scalar(select(StockBalance).where(StockBalance.tenant_id == tenant_id, StockBalance.item_id == row.item_id, StockBalance.warehouse_id == row.warehouse_id).with_for_update())
        if not balance or balance.quantity < row.quantity:
            raise HTTPException(409, "Reserved quantity is no longer available")
        balance.quantity -= row.quantity
        row.status = "fulfilled"
        movement = StockMovement(tenant_id=tenant_id, movement_type="issue", item_id=row.item_id, source_warehouse_id=row.warehouse_id, destination_warehouse_id=None, quantity=row.quantity, reference=f"reservation:{row.id}", idempotency_key=fulfillment_key)
        db.add(movement)
        db.flush()
        enqueue_stock_projection(db, tenant_id, row.item_id)
        return {"reservation_id": str(row.id), "movement_id": str(movement.id), "status": row.status, "replayed": False}


@app.get("/health")
def health():
    with engine.connect() as connection:
        connection.exec_driver_sql("SELECT 1")
    return {"status": "ok", "service": SERVICE, "database": "ok"}


@app.get("/api/v1/meta")
def metadata():
    return {"service": SERVICE, "api_version": "v1", "module": "inventory", "status": "development"}


@app.post("/api/v1/warehouses", status_code=201)
def create_warehouse(payload: WarehouseInput, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        row = Warehouse(tenant_id=tenant_id, code=payload.code.strip(), name=payload.name.strip())
        db.add(row)
        try:
            db.flush()
        except Exception as exc:
            raise HTTPException(status_code=409, detail="Warehouse code already exists for this tenant") from exc
        return {"id": str(row.id), "code": row.code, "name": row.name}


@app.get("/api/v1/warehouses")
def list_warehouses(x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal() as db:
        rows = db.scalars(select(Warehouse).where(Warehouse.tenant_id == tenant_id).order_by(Warehouse.code)).all()
        return [{"id": str(x.id), "code": x.code, "name": x.name, "is_active": x.is_active} for x in rows]


@app.post("/api/v1/items", status_code=201)
def create_item(payload: ItemInput, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        row = Item(tenant_id=tenant_id, sku=payload.sku.strip(), name=payload.name.strip(), unit=payload.unit.strip())
        db.add(row)
        try:
            db.flush()
        except Exception as exc:
            raise HTTPException(status_code=409, detail="SKU already exists for this tenant") from exc
        return {"id": str(row.id), "sku": row.sku, "name": row.name, "unit": row.unit}


@app.get("/api/v1/items")
def list_items(x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal() as db:
        rows = db.scalars(select(Item).where(Item.tenant_id == tenant_id).order_by(Item.sku)).all()
        return [{"id": str(x.id), "sku": x.sku, "name": x.name, "unit": x.unit, "is_active": x.is_active} for x in rows]


@app.post("/api/v1/movements", status_code=201)
def create_movement(
    payload: MovementInput,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=120),
    x_tenant_id: str = Header(...),
):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        existing = db.scalar(select(StockMovement).where(
            StockMovement.tenant_id == tenant_id,
            StockMovement.idempotency_key == idempotency_key,
        ))
        if existing:
            return {"id": str(existing.id), "movement_type": existing.movement_type, "quantity": str(existing.quantity), "replayed": True}

        item = db.scalar(select(Item).where(Item.id == payload.item_id, Item.tenant_id == tenant_id, Item.is_active.is_(True)))
        warehouse = db.scalar(select(Warehouse).where(Warehouse.id == payload.warehouse_id, Warehouse.tenant_id == tenant_id, Warehouse.is_active.is_(True)))
        if not item or not warehouse:
            raise HTTPException(status_code=404, detail="Item or warehouse not found in this tenant")

        balance = db.scalar(select(StockBalance).where(
            StockBalance.tenant_id == tenant_id,
            StockBalance.item_id == item.id,
            StockBalance.warehouse_id == warehouse.id,
        ).with_for_update())
        if balance is None:
            balance = StockBalance(tenant_id=tenant_id, item_id=item.id, warehouse_id=warehouse.id, quantity=Decimal("0"))
            db.add(balance)
            db.flush()

        reserved_quantity = db.scalar(select(func.coalesce(func.sum(StockReservation.quantity), 0)).where(
            StockReservation.tenant_id == tenant_id,
            StockReservation.item_id == item.id,
            StockReservation.warehouse_id == warehouse.id,
            StockReservation.status == "reserved",
        )) or Decimal("0")
        if payload.movement_type == "issue" and balance.quantity - reserved_quantity < payload.quantity:
            raise HTTPException(status_code=409, detail="Insufficient unreserved stock")

        if payload.movement_type == "receipt":
            balance.quantity += payload.quantity
            source_id, destination_id = None, warehouse.id
        else:
            balance.quantity -= payload.quantity
            source_id, destination_id = warehouse.id, None

        movement = StockMovement(
            tenant_id=tenant_id, movement_type=payload.movement_type, item_id=item.id,
            source_warehouse_id=source_id, destination_warehouse_id=destination_id,
            quantity=payload.quantity, reference=payload.reference, idempotency_key=idempotency_key,
        )
        db.add(movement)
        db.flush()
        enqueue_stock_projection(db, tenant_id, item.id)
        return {"id": str(movement.id), "movement_type": movement.movement_type, "quantity": str(movement.quantity), "balance": str(balance.quantity), "replayed": False}


@app.post("/api/v1/warehouses/locations", status_code=201)
def create_location(payload: LocationInput, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        warehouse = db.scalar(select(Warehouse).where(Warehouse.id == payload.warehouse_id, Warehouse.tenant_id == tenant_id, Warehouse.is_active.is_(True)))
        if not warehouse:
            raise HTTPException(404, "Warehouse not found")
        row = WarehouseLocation(tenant_id=tenant_id, **payload.model_dump())
        db.add(row)
        try:
            db.flush()
        except Exception as exc:
            raise HTTPException(409, "Location code already exists in this warehouse") from exc
        return {"id": str(row.id), "warehouse_id": str(row.warehouse_id), "code": row.code, "name": row.name}


@app.get("/api/v1/warehouses/locations")
def list_locations(warehouse_id: uuid.UUID, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal() as db:
        rows = db.scalars(select(WarehouseLocation).where(WarehouseLocation.tenant_id == tenant_id, WarehouseLocation.warehouse_id == warehouse_id, WarehouseLocation.is_active.is_(True)).order_by(WarehouseLocation.code)).all()
        return [{"id": str(x.id), "warehouse_id": str(x.warehouse_id), "code": x.code, "name": x.name} for x in rows]


@app.post("/api/v1/transfers", status_code=201)
def transfer_stock(payload: TransferInput, idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=120), x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    if payload.source_warehouse_id == payload.destination_warehouse_id:
        raise HTTPException(400, "Source and destination warehouses must differ")
    with SessionLocal.begin() as db:
        existing = db.scalar(select(StockMovement).where(StockMovement.tenant_id == tenant_id, StockMovement.idempotency_key == idempotency_key))
        if existing:
            return {"id": str(existing.id), "replayed": True, "movement_type": existing.movement_type}
        item = db.scalar(select(Item).where(Item.id == payload.item_id, Item.tenant_id == tenant_id, Item.is_active.is_(True)))
        warehouses = db.scalars(select(Warehouse).where(Warehouse.tenant_id == tenant_id, Warehouse.is_active.is_(True), Warehouse.id.in_([payload.source_warehouse_id, payload.destination_warehouse_id]))).all()
        if not item or len(warehouses) != 2:
            raise HTTPException(404, "Item or warehouse not found")
        balances = {}
        for warehouse_id in sorted([payload.source_warehouse_id, payload.destination_warehouse_id], key=str):
            balance = db.scalar(select(StockBalance).where(StockBalance.tenant_id == tenant_id, StockBalance.item_id == item.id, StockBalance.warehouse_id == warehouse_id).with_for_update())
            if balance is None:
                balance = StockBalance(tenant_id=tenant_id, item_id=item.id, warehouse_id=warehouse_id, quantity=Decimal("0"))
                db.add(balance)
                db.flush()
            balances[warehouse_id] = balance
        source = balances[payload.source_warehouse_id]
        reserved = db.scalar(select(func.coalesce(func.sum(StockReservation.quantity), 0)).where(StockReservation.tenant_id == tenant_id, StockReservation.item_id == item.id, StockReservation.warehouse_id == payload.source_warehouse_id, StockReservation.status == "reserved")) or Decimal("0")
        if source.quantity - reserved < payload.quantity:
            raise HTTPException(409, "Insufficient unreserved stock for transfer")
        source.quantity -= payload.quantity
        balances[payload.destination_warehouse_id].quantity += payload.quantity
        movement = StockMovement(tenant_id=tenant_id, movement_type="transfer", item_id=item.id, source_warehouse_id=payload.source_warehouse_id, destination_warehouse_id=payload.destination_warehouse_id, quantity=payload.quantity, reference=payload.reference, idempotency_key=idempotency_key)
        db.add(movement)
        db.flush()
        enqueue_stock_projection(db, tenant_id, item.id)
        return {"id": str(movement.id), "movement_type": "transfer", "quantity": str(payload.quantity), "source_balance": str(source.quantity), "destination_balance": str(balances[payload.destination_warehouse_id].quantity), "replayed": False}


@app.post("/api/v1/reservations", status_code=201)
def reserve_stock(payload: ReservationInput, idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=120), x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        existing = db.scalar(select(StockReservation).where(StockReservation.tenant_id == tenant_id, StockReservation.idempotency_key == idempotency_key))
        if existing:
            same_request = (
                existing.item_id == payload.item_id
                and existing.warehouse_id == payload.warehouse_id
                and existing.quantity == payload.quantity
                and existing.reference == payload.reference
            )
            if not same_request:
                raise HTTPException(409, "Idempotency key was already used with a different reservation request")
            return {"id": str(existing.id), "status": existing.status, "replayed": True}
        item = db.scalar(select(Item).where(Item.id == payload.item_id, Item.tenant_id == tenant_id, Item.is_active.is_(True)))
        warehouse = db.scalar(select(Warehouse).where(Warehouse.id == payload.warehouse_id, Warehouse.tenant_id == tenant_id, Warehouse.is_active.is_(True)))
        if not item or not warehouse:
            raise HTTPException(404, "Item or warehouse not found")
        balance = db.scalar(select(StockBalance).where(StockBalance.tenant_id == tenant_id, StockBalance.item_id == item.id, StockBalance.warehouse_id == warehouse.id).with_for_update())
        on_hand = balance.quantity if balance else Decimal("0")
        reserved = db.scalar(select(func.coalesce(func.sum(StockReservation.quantity), 0)).where(StockReservation.tenant_id == tenant_id, StockReservation.item_id == item.id, StockReservation.warehouse_id == warehouse.id, StockReservation.status == "reserved")) or Decimal("0")
        if on_hand - reserved < payload.quantity:
            raise HTTPException(409, "Insufficient available stock to reserve")
        row = StockReservation(tenant_id=tenant_id, **payload.model_dump(), idempotency_key=idempotency_key)
        db.add(row)
        db.flush()
        enqueue_stock_projection(db, tenant_id, item.id)
        return {"id": str(row.id), "status": row.status, "available_after_reservation": str(on_hand - reserved - payload.quantity), "replayed": False}


@app.get("/api/v1/reservations")
def list_reservations(status: str = "reserved", x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    if status not in {"reserved", "released", "fulfilled"}:
        raise HTTPException(400, "Invalid reservation status")
    with SessionLocal() as db:
        rows = db.scalars(select(StockReservation).where(StockReservation.tenant_id == tenant_id, StockReservation.status == status).order_by(StockReservation.created_at.desc())).all()
        return [{"id": str(x.id), "item_id": str(x.item_id), "warehouse_id": str(x.warehouse_id), "quantity": str(x.quantity), "reference": x.reference, "status": x.status} for x in rows]


@app.post("/api/v1/reservations/{reservation_id}/release")
def release_reservation(reservation_id: uuid.UUID, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        row = db.scalar(select(StockReservation).where(StockReservation.id == reservation_id, StockReservation.tenant_id == tenant_id).with_for_update())
        if not row:
            raise HTTPException(404, "Reservation not found")
        if row.status != "reserved":
            raise HTTPException(409, "Only active reservations can be released")
        row.status = "released"
        enqueue_stock_projection(db, tenant_id, row.item_id)
        return {"id": str(row.id), "status": row.status}



@app.post("/api/v1/reservations/{reservation_id}/fulfill", status_code=201)
def fulfill_reservation(
    reservation_id: uuid.UUID,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=120),
    x_tenant_id: str = Header(...),
):
    """Convert a live reservation into an outbound stock movement exactly once."""
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        existing_movement = db.scalar(select(StockMovement).where(
            StockMovement.tenant_id == tenant_id,
            StockMovement.idempotency_key == idempotency_key,
        ))
        if existing_movement:
            if existing_movement.reference != f"reservation:{reservation_id}":
                raise HTTPException(409, "Idempotency key was already used for another stock movement")
            return {"id": str(existing_movement.id), "reservation_id": str(reservation_id),
                    "status": "fulfilled", "replayed": True}

        reservation = db.scalar(select(StockReservation).where(
            StockReservation.id == reservation_id,
            StockReservation.tenant_id == tenant_id,
        ).with_for_update())
        if not reservation:
            raise HTTPException(404, "Reservation not found")
        if reservation.status != "reserved":
            raise HTTPException(409, "Only active reservations can be fulfilled")

        balance = db.scalar(select(StockBalance).where(
            StockBalance.tenant_id == tenant_id,
            StockBalance.item_id == reservation.item_id,
            StockBalance.warehouse_id == reservation.warehouse_id,
        ).with_for_update())
        if not balance or balance.quantity < reservation.quantity:
            raise HTTPException(409, "Reserved quantity is no longer available in the stock balance")

        balance.quantity -= reservation.quantity
        reservation.status = "fulfilled"
        movement = StockMovement(
            tenant_id=tenant_id,
            movement_type="issue",
            item_id=reservation.item_id,
            source_warehouse_id=reservation.warehouse_id,
            destination_warehouse_id=None,
            quantity=reservation.quantity,
            reference=f"reservation:{reservation.id}",
            idempotency_key=idempotency_key,
        )
        db.add(movement)
        db.flush()
        enqueue_stock_projection(db, tenant_id, reservation.item_id)
        return {"id": str(movement.id), "reservation_id": str(reservation.id),
                "status": reservation.status, "quantity": str(reservation.quantity),
                "balance": str(balance.quantity), "replayed": False}


@app.post("/api/v1/counts", status_code=201)
def create_stock_count(payload: StockCountInput, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        item = db.scalar(select(Item).where(Item.id == payload.item_id, Item.tenant_id == tenant_id))
        warehouse = db.scalar(select(Warehouse).where(Warehouse.id == payload.warehouse_id, Warehouse.tenant_id == tenant_id))
        if not item or not warehouse:
            raise HTTPException(404, "Item or warehouse not found")
        balance = db.scalar(select(StockBalance).where(StockBalance.tenant_id == tenant_id, StockBalance.item_id == item.id, StockBalance.warehouse_id == warehouse.id).with_for_update())
        system_quantity = balance.quantity if balance else Decimal("0")
        row = StockCount(tenant_id=tenant_id, warehouse_id=warehouse.id, item_id=item.id, system_quantity=system_quantity, counted_quantity=payload.counted_quantity, note=payload.note)
        db.add(row)
        db.flush()
        return {"id": str(row.id), "system_quantity": str(system_quantity), "counted_quantity": str(row.counted_quantity), "variance": str(row.counted_quantity - system_quantity), "status": row.status}


@app.post("/api/v1/counts/{count_id}/approve")
def approve_stock_count(count_id: uuid.UUID, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        count = db.scalar(select(StockCount).where(StockCount.id == count_id, StockCount.tenant_id == tenant_id).with_for_update())
        if not count:
            raise HTTPException(404, "Stock count not found")
        if count.status != "pending":
            raise HTTPException(409, "Only pending counts can be approved")
        balance = db.scalar(select(StockBalance).where(StockBalance.tenant_id == tenant_id, StockBalance.item_id == count.item_id, StockBalance.warehouse_id == count.warehouse_id).with_for_update())
        if balance is None:
            balance = StockBalance(tenant_id=tenant_id, item_id=count.item_id, warehouse_id=count.warehouse_id, quantity=Decimal("0"))
            db.add(balance)
            db.flush()
        reserved = db.scalar(select(func.coalesce(func.sum(StockReservation.quantity), 0)).where(StockReservation.tenant_id == tenant_id, StockReservation.item_id == count.item_id, StockReservation.warehouse_id == count.warehouse_id, StockReservation.status == "reserved")) or Decimal("0")
        if count.counted_quantity < reserved:
            raise HTTPException(409, "Counted stock is below the quantity currently reserved")
        variance = count.counted_quantity - balance.quantity
        if variance != 0:
            movement = StockMovement(tenant_id=tenant_id, movement_type="adjustment_in" if variance > 0 else "adjustment_out", item_id=count.item_id, source_warehouse_id=count.warehouse_id if variance < 0 else None, destination_warehouse_id=count.warehouse_id if variance > 0 else None, quantity=abs(variance), reference=f"stock-count:{count.id}", idempotency_key=f"count-{count.id}")
            db.add(movement)
            balance.quantity = count.counted_quantity
        count.status = "approved"
        enqueue_stock_projection(db, tenant_id, count.item_id)
        return {"id": str(count.id), "status": count.status, "variance": str(variance), "adjustment_created": variance != 0}


@app.get("/api/v1/parts-catalog-sync/status")
def parts_catalog_sync_status(x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal() as db:
        state = db.get(PartsCatalogSyncState, (tenant_id, "products"))
        enabled = os.getenv("ERP_PARTS_PRODUCT_SYNC_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
        try:
            configured_tenant = uuid.UUID(os.getenv("ERP_INVENTORY_TENANT_ID", "").strip())
            tenant_ready = configured_tenant == tenant_id
        except (ValueError, TypeError):
            tenant_ready = False
        worker_ready = bool(
            enabled and tenant_ready
            and os.getenv("PARTS_SNAPSHOT_URL", "").strip()
            and os.getenv("STATOUR_FINANCE_INTEGRATION_SECRET", "").strip()
        )
        return {
            "enabled": enabled,
            "worker_ready": worker_ready,
            "status": state.status if state else "NOT_STARTED",
            "cursor": state.cursor if state else 0,
            "skipped_count": state.skipped_count if state else 0,
            "last_synced_at": state.last_synced_at.isoformat() if state and state.last_synced_at else None,
            "last_error": state.last_error if state else "",
        }


@app.post("/api/v1/parts-catalog-sync/retry")
def retry_parts_catalog_sync(x_tenant_id: str = Header(...)):
    if os.getenv("ERP_PARTS_PRODUCT_SYNC_ENABLED", "false").strip().lower() not in {"1", "true", "yes", "on"}:
        raise HTTPException(409, "Parts product catalog sync is disabled")
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        state = db.get(PartsCatalogSyncState, (tenant_id, "products"))
        if state is None:
            state = PartsCatalogSyncState(tenant_id=tenant_id, resource="products", cursor=0, status="PENDING")
            db.add(state)
        else:
            if state.status in {"SYNCED", "SYNCED_WITH_WARNINGS"}:
                state.cursor = 0
                state.skipped_count = 0
            state.status = "PENDING"
            state.last_error = ""
            state.updated_at = datetime.now(timezone.utc)
        return {"status": state.status, "cursor": state.cursor}


@app.get("/api/v1/parts-catalog-sync/status")
def parts_catalog_sync_status(x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal() as db:
        state = db.get(PartsCatalogSyncState, (tenant_id, "products"))
        enabled = os.getenv("ERP_PARTS_PRODUCT_SYNC_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
        try:
            configured_tenant = uuid.UUID(os.getenv("ERP_INVENTORY_TENANT_ID", "").strip())
            tenant_ready = configured_tenant == tenant_id
        except (ValueError, TypeError):
            tenant_ready = False
        worker_ready = bool(
            enabled and tenant_ready
            and os.getenv("PARTS_SNAPSHOT_URL", "").strip()
            and os.getenv("STATOUR_FINANCE_INTEGRATION_SECRET", "").strip()
        )
        return {
            "enabled": enabled,
            "worker_ready": worker_ready,
            "status": state.status if state else "NOT_STARTED",
            "cursor": state.cursor if state else 0,
            "skipped_count": state.skipped_count if state else 0,
            "last_synced_at": state.last_synced_at.isoformat() if state and state.last_synced_at else None,
            "last_error": state.last_error if state else "",
        }


@app.post("/api/v1/parts-catalog-sync/retry")
def retry_parts_catalog_sync(x_tenant_id: str = Header(...)):
    if os.getenv("ERP_PARTS_PRODUCT_SYNC_ENABLED", "false").strip().lower() not in {"1", "true", "yes", "on"}:
        raise HTTPException(409, "Parts product catalog sync is disabled")
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        state = db.get(PartsCatalogSyncState, (tenant_id, "products"))
        if state is None:
            state = PartsCatalogSyncState(tenant_id=tenant_id, resource="products", cursor=0, status="PENDING")
            db.add(state)
        else:
            if state.status in {"SYNCED", "SYNCED_WITH_WARNINGS"}:
                state.cursor = 0
                state.skipped_count = 0
            state.status = "PENDING"
            state.last_error = ""
            state.updated_at = datetime.now(timezone.utc)
        return {"status": state.status, "cursor": state.cursor}


@app.get("/api/v1/stock-projections/status")
def stock_projection_status(x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal() as db:
        grouped = db.execute(
            select(StockProjectionOutbox.status, func.count(StockProjectionOutbox.id))
            .where(StockProjectionOutbox.tenant_id == tenant_id)
            .group_by(StockProjectionOutbox.status)
        ).all()
        counts = {status: 0 for status in ("PENDING", "PROCESSING", "SENT", "FAILED")}
        counts.update({status: count for status, count in grouped})
        latest = db.scalar(select(StockProjectionOutbox).where(
            StockProjectionOutbox.tenant_id == tenant_id,
        ).order_by(StockProjectionOutbox.id.desc()).limit(1))
        latest_failed = db.scalar(select(StockProjectionOutbox).where(
            StockProjectionOutbox.tenant_id == tenant_id,
            StockProjectionOutbox.status == "FAILED",
        ).order_by(StockProjectionOutbox.id.desc()).limit(1))
        projection_enabled = os.getenv("ERP_STOCK_PROJECTION_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
        try:
            uuid.UUID(os.getenv("ERP_INVENTORY_TENANT_ID", "").strip())
            tenant_configured = True
        except (ValueError, TypeError):
            tenant_configured = False
        worker_ready = bool(
            projection_enabled
            and os.getenv("PARTS_STOCK_PROJECTION_URL", "").strip()
            and os.getenv("STATOUR_FINANCE_INTEGRATION_SECRET", "").strip()
            and tenant_configured
        )
        return {
            "enabled": projection_enabled,
            "worker_ready": worker_ready,
            "counts": counts,
            "latest_event": None if latest is None else {
                "event_id": latest.event_id,
                "sku": latest.sku,
                "available_quantity": latest.available_quantity,
                "source_version": latest.source_version,
                "status": latest.status,
                "last_error": latest.last_error,
            },
            "latest_failed": None if latest_failed is None else {
                "event_id": latest_failed.event_id,
                "sku": latest_failed.sku,
                "available_quantity": latest_failed.available_quantity,
                "source_version": latest_failed.source_version,
                "last_error": latest_failed.last_error,
            },
        }


@app.post("/api/v1/stock-projections/retry")
def retry_failed_stock_projections(x_tenant_id: str = Header(...), sku: str | None = None):
    if os.getenv("ERP_STOCK_PROJECTION_ENABLED", "false").strip().lower() not in {"1", "true", "yes", "on"}:
        raise HTTPException(409, "Stock projection delivery is disabled")
    tenant_id = tenant_uuid(x_tenant_id)
    now = datetime.now(timezone.utc)
    with SessionLocal.begin() as db:
        query = select(StockProjectionOutbox).where(
            StockProjectionOutbox.tenant_id == tenant_id,
            StockProjectionOutbox.status == "FAILED",
        )
        if sku:
            query = query.where(StockProjectionOutbox.sku == sku)
        rows = list(db.scalars(query.with_for_update()).all())
        for row in rows:
            row.status = "PENDING"
            row.attempts = 0
            row.available_at = now
            row.locked_at = None
            row.last_error = ""
        return {"retried": len(rows), "tenant_id": str(tenant_id), "sku": sku}


@app.get("/api/v1/stock")
def stock_levels(x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal() as db:
        rows = db.execute(
            select(StockBalance, Item, Warehouse)
            .join(Item, Item.id == StockBalance.item_id)
            .join(Warehouse, Warehouse.id == StockBalance.warehouse_id)
            .where(StockBalance.tenant_id == tenant_id)
            .order_by(Warehouse.code, Item.sku)
        ).all()
        return [{
            "item_id": str(balance.item_id), "sku": item.sku, "item_name": item.name,
            "warehouse_id": str(balance.warehouse_id), "warehouse": warehouse.name,
            "quantity": str(balance.quantity), "unit": item.unit,
        } for balance, item, warehouse in rows]


@app.get("/api/v1/movements")
def list_movements(limit: int = 100, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    if limit < 1 or limit > 500:
        raise HTTPException(status_code=400, detail="limit must be between 1 and 500")
    with SessionLocal() as db:
        rows = db.scalars(select(StockMovement).where(StockMovement.tenant_id == tenant_id).order_by(StockMovement.created_at.desc()).limit(limit)).all()
        return [{
            "id": str(x.id), "type": x.movement_type, "item_id": str(x.item_id),
            "source_warehouse_id": str(x.source_warehouse_id) if x.source_warehouse_id else None,
            "destination_warehouse_id": str(x.destination_warehouse_id) if x.destination_warehouse_id else None,
            "quantity": str(x.quantity), "reference": x.reference, "created_at": x.created_at.isoformat(),
        } for x in rows]


@app.post("/api/v1/suppliers", status_code=201)
def create_supplier(payload: SupplierInput, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        row = Supplier(tenant_id=tenant_id, **payload.model_dump())
        db.add(row)
        try:
            db.flush()
        except Exception as exc:
            raise HTTPException(409, "Supplier code already exists for this tenant") from exc
        return {"id": str(row.id), "code": row.code, "name": row.name, "is_active": row.is_active}


@app.get("/api/v1/suppliers")
def list_suppliers(x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal() as db:
        rows = db.scalars(select(Supplier).where(Supplier.tenant_id == tenant_id).order_by(Supplier.code)).all()
        return [{"id": str(x.id), "code": x.code, "name": x.name, "contact_name": x.contact_name,
                 "phone": x.phone, "email": x.email, "is_active": x.is_active} for x in rows]


@app.post("/api/v1/purchase-orders", status_code=201)
def create_purchase_order(payload: PurchaseOrderInput, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    if len(payload.currency) != 3 or not payload.currency.isalpha():
        raise HTTPException(422, "A three-letter currency code is required")
    if len({line.item_id for line in payload.lines}) != len(payload.lines):
        raise HTTPException(422, "Each item may appear only once per purchase order")
    with SessionLocal.begin() as db:
        supplier = db.scalar(select(Supplier).where(
            Supplier.id == payload.supplier_id, Supplier.tenant_id == tenant_id, Supplier.is_active.is_(True)))
        if not supplier:
            raise HTTPException(404, "Active supplier not found in this tenant")
        item_ids = [line.item_id for line in payload.lines]
        items = db.scalars(select(Item).where(
            Item.tenant_id == tenant_id, Item.is_active.is_(True), Item.id.in_(item_ids))).all()
        if len(items) != len(item_ids):
            raise HTTPException(404, "One or more active items were not found in this tenant")
        order = PurchaseOrder(tenant_id=tenant_id, supplier_id=supplier.id,
                              reference=payload.reference.strip(), currency=payload.currency.upper(), status="draft")
        db.add(order)
        try:
            db.flush()
        except Exception as exc:
            raise HTTPException(409, "Purchase order reference already exists in this tenant") from exc
        for line in payload.lines:
            db.add(PurchaseOrderLine(tenant_id=tenant_id, purchase_order_id=order.id,
                item_id=line.item_id, ordered_quantity=line.quantity, received_quantity=Decimal("0"),
                unit_cost_minor=line.unit_cost_minor))
        db.flush()
        return {"id": str(order.id), "reference": order.reference, "status": order.status,
                "currency": order.currency, "lines": len(payload.lines)}


@app.get("/api/v1/purchase-orders")
def list_purchase_orders(x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal() as db:
        orders = db.scalars(select(PurchaseOrder).where(
            PurchaseOrder.tenant_id == tenant_id).order_by(PurchaseOrder.created_at.desc())).all()
        result = []
        for order in orders:
            supplier = db.get(Supplier, order.supplier_id)
            lines = db.scalars(select(PurchaseOrderLine).where(
                PurchaseOrderLine.tenant_id == tenant_id,
                PurchaseOrderLine.purchase_order_id == order.id)).all()
            result.append({"id": str(order.id), "reference": order.reference,
                "supplier_id": str(order.supplier_id), "supplier_name": supplier.name if supplier else None,
                "status": order.status, "currency": order.currency,
                "lines": [{"id": str(line.id), "item_id": str(line.item_id),
                    "ordered_quantity": str(line.ordered_quantity), "received_quantity": str(line.received_quantity),
                    "unit_cost_minor": line.unit_cost_minor} for line in lines]})
        return result


@app.post("/api/v1/purchase-orders/{order_id}/approve")
def approve_purchase_order(order_id: uuid.UUID, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        order = db.scalar(select(PurchaseOrder).where(
            PurchaseOrder.id == order_id, PurchaseOrder.tenant_id == tenant_id).with_for_update())
        if not order:
            raise HTTPException(404, "Purchase order not found")
        if order.status != "draft":
            raise HTTPException(409, "Only draft purchase orders can be approved")
        order.status = "approved"
        return {"id": str(order.id), "status": order.status}


@app.post("/api/v1/purchase-orders/{order_id}/receipts", status_code=201)
def receive_purchase_order(order_id: uuid.UUID, payload: PurchaseReceiptInput,
                           idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=120),
                           x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    if len({line.purchase_order_line_id for line in payload.lines}) != len(payload.lines):
        raise HTTPException(422, "A purchase order line may appear only once per receipt")
    with SessionLocal.begin() as db:
        replay = db.scalar(select(PurchaseReceipt).where(
            PurchaseReceipt.tenant_id == tenant_id, PurchaseReceipt.idempotency_key == idempotency_key))
        if replay:
            if replay.purchase_order_id != order_id or replay.warehouse_id != payload.warehouse_id:
                raise HTTPException(409, "Idempotency key was already used for a different purchase receipt")
            existing_lines = db.scalars(select(PurchaseReceiptLine).where(
                PurchaseReceiptLine.tenant_id == tenant_id,
                PurchaseReceiptLine.purchase_receipt_id == replay.id)).all()
            old_quantities = {x.purchase_order_line_id: x.quantity for x in existing_lines}
            new_quantities = {x.purchase_order_line_id: x.quantity for x in payload.lines}
            if old_quantities != new_quantities:
                raise HTTPException(409, "Idempotency key was already used with different receipt lines")
            return {"id": str(replay.id), "status": "received", "duplicate": True}
        order = db.scalar(select(PurchaseOrder).where(
            PurchaseOrder.id == order_id, PurchaseOrder.tenant_id == tenant_id).with_for_update())
        warehouse = db.scalar(select(Warehouse).where(
            Warehouse.id == payload.warehouse_id, Warehouse.tenant_id == tenant_id, Warehouse.is_active.is_(True)))
        if not order or not warehouse:
            raise HTTPException(404, "Purchase order or active destination warehouse not found")
        if order.status not in {"approved", "partially_received"}:
            raise HTTPException(409, "Only approved or partially received orders can receive goods")
        receipt = PurchaseReceipt(tenant_id=tenant_id, purchase_order_id=order.id,
            warehouse_id=warehouse.id, idempotency_key=idempotency_key, reference=payload.reference)
        db.add(receipt)
        db.flush()
        for requested in payload.lines:
            line = db.scalar(select(PurchaseOrderLine).where(
                PurchaseOrderLine.id == requested.purchase_order_line_id,
                PurchaseOrderLine.tenant_id == tenant_id,
                PurchaseOrderLine.purchase_order_id == order.id).with_for_update())
            if not line:
                raise HTTPException(404, "Purchase order line not found in this order")
            if line.received_quantity + requested.quantity > line.ordered_quantity:
                raise HTTPException(409, "Receipt quantity exceeds the outstanding purchase order quantity")
            item = db.scalar(select(Item).where(
                Item.id == line.item_id, Item.tenant_id == tenant_id, Item.is_active.is_(True)))
            if not item:
                raise HTTPException(409, "Purchase order item is no longer active")
            balance = db.scalar(select(StockBalance).where(
                StockBalance.tenant_id == tenant_id, StockBalance.item_id == item.id,
                StockBalance.warehouse_id == warehouse.id).with_for_update())
            if balance is None:
                balance = StockBalance(tenant_id=tenant_id, item_id=item.id,
                    warehouse_id=warehouse.id, quantity=Decimal("0"))
                db.add(balance)
                db.flush()
            line.received_quantity += requested.quantity
            balance.quantity += requested.quantity
            receipt_line = PurchaseReceiptLine(tenant_id=tenant_id, purchase_receipt_id=receipt.id,
                purchase_order_line_id=line.id, quantity=requested.quantity)
            db.add(receipt_line)
            db.add(StockMovement(tenant_id=tenant_id, movement_type="purchase_receipt",
                item_id=item.id, source_warehouse_id=None, destination_warehouse_id=warehouse.id,
                quantity=requested.quantity, reference=payload.reference or order.reference,
                idempotency_key=f"po-receipt-{receipt.id}-{line.id}"))
            enqueue_stock_projection(db, tenant_id, item.id)
        db.flush()
        all_lines = db.scalars(select(PurchaseOrderLine).where(
            PurchaseOrderLine.tenant_id == tenant_id, PurchaseOrderLine.purchase_order_id == order.id)).all()
        order.status = "received" if all(x.received_quantity == x.ordered_quantity for x in all_lines) else "partially_received"
        return {"id": str(receipt.id), "purchase_order_id": str(order.id),
                "status": order.status, "duplicate": False,
                "received_lines": len(payload.lines)}
