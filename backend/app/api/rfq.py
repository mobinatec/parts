from fastapi import APIRouter,Depends,HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from ..db import get_db
from ..models import RFQ,Part
from ..schemas import RFQIn,RFQOut
from ..core.deps import current_user
router=APIRouter(prefix='/rfqs',tags=['RFQ'])
@router.post('',response_model=RFQOut)
async def create(data:RFQIn,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    part=await db.get(Part,data.part_id)
    if not part: raise HTTPException(404,'قطعه پیدا نشد')
    x=RFQ(user_id=user.id,part_id=data.part_id,quantity=data.quantity,note=data.note); db.add(x); await db.commit(); await db.refresh(x)
    return RFQOut(id=x.id,part_id=x.part_id,part_name=part.name,quantity=x.quantity,note=x.note,status=x.status,created_at=x.created_at.isoformat())
@router.get('/mine',response_model=list[RFQOut])
async def mine(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    rows=(await db.execute(select(RFQ,Part).join(Part,Part.id==RFQ.part_id).where(RFQ.user_id==user.id).order_by(RFQ.id.desc()))).all()
    return [RFQOut(id=r.id,part_id=r.part_id,part_name=p.name,quantity=r.quantity,note=r.note,status=r.status,created_at=r.created_at.isoformat()) for r,p in rows]
