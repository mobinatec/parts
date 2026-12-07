from fastapi import APIRouter,Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from ..db import get_db
from ..models import Order
from ..schemas import OrderIn
from ..core.deps import current_user
router=APIRouter(prefix='/orders',tags=['Orders'])
@router.post('')
async def create(data:OrderIn,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    o=Order(user_id=user.id,total=data.total);db.add(o);await db.commit();await db.refresh(o);return {'id':o.id,'total':float(o.total),'status':o.status,'payment_status':o.payment_status,'created_at':o.created_at.isoformat()}
@router.get('/mine')
async def mine(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(Order).where(Order.user_id==user.id).order_by(Order.id.desc()))).all()
    return [{'id':x.id,'total':float(x.total),'status':x.status,'payment_status':x.payment_status,'created_at':x.created_at.isoformat()} for x in rows]
