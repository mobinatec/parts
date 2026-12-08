from fastapi import APIRouter,Depends,HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from ..db import get_db
from ..models import RFQ,Part,Vehicle,VehiclePartFitment
from ..schemas import RFQIn,RFQOut
from ..core.deps import current_user

router=APIRouter(prefix='/rfqs',tags=['RFQ'])

@router.post('',response_model=RFQOut)
async def create(data:RFQIn,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    part=await db.get(Part,data.part_id)
    if not part or not part.active:
        raise HTTPException(404,'قطعه پیدا نشد')
    if data.vehicle_id is not None:
        vehicle=await db.get(Vehicle,data.vehicle_id)
        if not vehicle or not vehicle.is_active:
            raise HTTPException(404,'خودرو پیدا نشد')
        fitment=await db.scalar(select(VehiclePartFitment).where(
            VehiclePartFitment.vehicle_id==data.vehicle_id,
            VehiclePartFitment.part_id==data.part_id,
            VehiclePartFitment.verified.is_(True)
        ))
        if not fitment:
            raise HTTPException(422,'سازگاری این قطعه با خودروی انتخابی هنوز تأیید نشده است')
    x=RFQ(user_id=user.id,part_id=data.part_id,vehicle_id=data.vehicle_id,quantity=data.quantity,note=data.note)
    db.add(x)
    await db.commit()
    await db.refresh(x)
    return RFQOut(id=x.id,part_id=x.part_id,part_name=part.name,vehicle_id=x.vehicle_id,quantity=x.quantity,note=x.note,status=x.status,created_at=x.created_at.isoformat())

@router.get('/mine',response_model=list[RFQOut])
async def mine(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    rows=(await db.execute(select(RFQ,Part).join(Part,Part.id==RFQ.part_id).where(RFQ.user_id==user.id).order_by(RFQ.id.desc()))).all()
    return [RFQOut(id=r.id,part_id=r.part_id,part_name=p.name,vehicle_id=r.vehicle_id,quantity=r.quantity,note=r.note,status=r.status,created_at=r.created_at.isoformat()) for r,p in rows]
