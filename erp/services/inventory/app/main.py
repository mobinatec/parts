import os
import uuid
from decimal import Decimal
from typing import Literal

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.orm import sessionmaker

from .database import engine
from .models import Base, Item, StockBalance, StockMovement, Warehouse, WarehouseLocation, StockReservation, StockCount

SERVICE = os.getenv("SERVICE_NAME", "erp-inventory")
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
app = FastAPI(title="ERP Inventory", version="0.2.0", docs_url="/docs")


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


def tenant_uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="X-Tenant-ID must be a UUID")


@app.on_event("startup")
def initialize_schema():
    # Development bootstrap only; replace with reviewed Alembic migrations before production.
    Base.metadata.create_all(bind=engine)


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
        return {"id": str(movement.id), "movement_type": "transfer", "quantity": str(payload.quantity), "source_balance": str(source.quantity), "destination_balance": str(balances[payload.destination_warehouse_id].quantity), "replayed": False}


@app.post("/api/v1/reservations", status_code=201)
def reserve_stock(payload: ReservationInput, idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=120), x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        existing = db.scalar(select(StockReservation).where(StockReservation.tenant_id == tenant_id, StockReservation.idempotency_key == idempotency_key))
        if existing:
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
        return {"id": str(row.id), "status": row.status}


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
        return {"id": str(count.id), "status": count.status, "variance": str(variance), "adjustment_created": variance != 0}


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
