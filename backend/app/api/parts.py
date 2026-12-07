from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_
from ..db import get_db
from ..models import Part
from ..schemas import PartOut
from ..core.rate_limit import check_limit
router=APIRouter(prefix='/parts',tags=['Parts'])
@router.get('',response_model=list[PartOut])
async def list_parts(request:Request,q:str='',category:str='',db:AsyncSession=Depends(get_db)):
    await check_limit(request,'parts',120,60)
    stmt=select(Part).where(Part.active==True)
    if q: stmt=stmt.where(or_(Part.name.ilike(f'%{q}%'),Part.oem.ilike(f'%{q}%'),Part.brand.ilike(f'%{q}%')))
    if category: stmt=stmt.where(Part.category==category)
    rows=(await db.scalars(stmt.order_by(Part.id.desc()).limit(100))).all()
    return [PartOut(id=x.id,name=x.name,oem=x.oem,category=x.category,brand=x.brand,price=float(x.price),stock=x.stock,warranty=x.warranty,description=x.description,image_url=x.image_url) for x in rows]
@router.get('/{part_id}',response_model=PartOut)
async def get_part(part_id:int,db:AsyncSession=Depends(get_db)):
    x=await db.get(Part,part_id)
    if not x or not x.active: from fastapi import HTTPException; raise HTTPException(404,'قطعه پیدا نشد')
    return PartOut(id=x.id,name=x.name,oem=x.oem,category=x.category,brand=x.brand,price=float(x.price),stock=x.stock,warranty=x.warranty,description=x.description)
