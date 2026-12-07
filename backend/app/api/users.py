from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from ..db import get_db
from ..core.deps import current_user
from ..models import RFQ, Order, Favorite
router=APIRouter(prefix='/users',tags=['Users'])
@router.get('/dashboard')
async def dashboard(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    rfqs=await db.scalar(select(func.count(RFQ.id)).where(RFQ.user_id==user.id)) or 0
    orders=await db.scalar(select(func.count(Order.id)).where(Order.user_id==user.id)) or 0
    favorites=await db.scalar(select(func.count(Favorite.id)).where(Favorite.user_id==user.id)) or 0
    return {'user':{'id':user.id,'full_name':user.full_name,'phone':user.phone,'role':user.role},'stats':{'rfqs':rfqs,'orders':orders,'favorites':favorites}}
