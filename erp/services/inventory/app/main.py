import os
import uuid
from decimal import Decimal
from typing import Literal

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from .database import engine
from .models import Base, Item, StockBalance, StockMovement, Warehouse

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

        if payload.movement_type == "issue" and balance.quantity < payload.quantity:
            raise HTTPException(status_code=409, detail="Insufficient available stock")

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
