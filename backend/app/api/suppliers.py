from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from ..db import get_db
from ..models import Supplier, User
from ..schemas import SupplierOut

router=APIRouter(prefix='/suppliers',tags=['Suppliers'])

@router.get('',response_model=list[SupplierOut])
async def suppliers(db:AsyncSession=Depends(get_db)):
    rows=(await db.execute(select(Supplier, User.is_active).outerjoin(User, User.id==Supplier.owner_user_id).order_by(Supplier.rating.desc()))).all()
    return [SupplierOut(id=s.id,name=s.name,city=s.city,verified=s.verified,rating=float(s.rating or 0),delivery_days=s.delivery_days,phone=s.phone,description=s.description,owner_user_id=s.owner_user_id,account_is_active=bool(is_active) if is_active is not None else False) for s,is_active in rows]
