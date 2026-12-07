from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from ..db import get_db
from ..models import Supplier, SupplierMemory
from ..schemas import SupplierMemoryIn
from ..core.deps import current_user
from datetime import datetime
router=APIRouter(prefix='/supplier-memory',tags=['Supplier Memory'])
@router.get('/{supplier_id}')
async def get_memory(supplier_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    m=await db.scalar(select(SupplierMemory).where(SupplierMemory.supplier_id==supplier_id,SupplierMemory.customer_id==user.id))
    return m or {'supplier_id':supplier_id,'customer_id':user.id,'preferred_brands':'','preferred_categories':'','notes':'','last_contact_at':None,'updated_at':None}
@router.put('/{supplier_id}')
async def save_memory(supplier_id:int,data:SupplierMemoryIn,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    if not await db.get(Supplier,supplier_id):raise HTTPException(404,'تأمین‌کننده پیدا نشد')
    m=await db.scalar(select(SupplierMemory).where(SupplierMemory.supplier_id==supplier_id,SupplierMemory.customer_id==user.id))
    if not m:m=SupplierMemory(supplier_id=supplier_id,customer_id=user.id);db.add(m)
    m.preferred_brands=data.preferred_brands;m.preferred_categories=data.preferred_categories;m.notes=data.notes;m.last_contact_at=datetime.utcnow()
    await db.commit();await db.refresh(m)
    return m
