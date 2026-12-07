from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from ..db import get_db
from ..models import Supplier
from ..schemas import SupplierOut
router=APIRouter(prefix='/suppliers',tags=['Suppliers'])
@router.get('',response_model=list[SupplierOut])
async def suppliers(db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(Supplier).order_by(Supplier.rating.desc()))).all()
    return [SupplierOut(id=x.id,name=x.name,city=x.city,verified=x.verified,rating=float(x.rating),delivery_days=x.delivery_days,phone=x.phone,description=x.description) for x in rows]
