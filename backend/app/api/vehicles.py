from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_
from ..db import get_db
from ..models import Vehicle
from ..schemas import VehicleOut

router = APIRouter(prefix="/vehicles", tags=["Vehicles"])

@router.get("", response_model=list[VehicleOut])
async def vehicles(
    q: str | None = Query(default=None, max_length=120),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Vehicle).where(Vehicle.is_active.is_(True))
    if q and q.strip():
        term = f"%{q.strip()}%"
        stmt = stmt.where(or_(
            Vehicle.brand.ilike(term),
            Vehicle.model.ilike(term),
            Vehicle.brand_latin.ilike(term),
            Vehicle.model_latin.ilike(term),
            Vehicle.trim.ilike(term),
            Vehicle.engine.ilike(term),
            Vehicle.engine_code.ilike(term),
            Vehicle.aliases.ilike(term),
        ))
    stmt = stmt.order_by(Vehicle.brand, Vehicle.model).limit(500)
    rows = (await db.scalars(stmt)).all()
    return [VehicleOut.model_validate(x) for x in rows]
