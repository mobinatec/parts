from fastapi import APIRouter,Depends,HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from ..db import get_db
from ..models import RFQ,Part,Vehicle,VehiclePartFitment,Quote,Supplier,User
from ..integrations import send_sms_event
from ..schemas import RFQIn,RFQOut
from ..core.deps import current_user, require_roles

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
    result=[]
    for r,p in rows:
        quote_rows=(await db.execute(select(Quote,Supplier).join(Supplier,Supplier.id==Quote.supplier_id).where(Quote.rfq_id==r.id).order_by(Quote.unit_price,Quote.delivery_days))).all()
        result.append({'id':r.id,'part_id':r.part_id,'part_name':p.name,'vehicle_id':r.vehicle_id,'quantity':r.quantity,'note':r.note,'status':r.status,'created_at':r.created_at.isoformat(),'quotes':[{'id':q.id,'supplier_id':s.id,'supplier_name':s.name,'verified':s.verified,'rating':float(s.rating or 0),'unit_price':float(q.unit_price or 0),'delivery_days':q.delivery_days,'note':q.note,'status':q.status,'created_at':q.created_at.isoformat() if q.created_at else None} for q,s in quote_rows]})
    return result

@router.get('/supplier/inbox')
async def supplier_inbox(user=Depends(require_roles('SUPPLIER','SUPPLIER_ADMIN')),db:AsyncSession=Depends(get_db)):
    supplier=await db.scalar(select(Supplier).where(Supplier.owner_user_id==user.id))
    if not supplier:
        raise HTTPException(403,'برای این حساب، پروفایل تأمین‌کننده متصل نشده است؛ مدیر سامانه باید حساب شرکت را متصل کند.')
    rows=(await db.execute(select(RFQ,Part,Vehicle).join(Part,Part.id==RFQ.part_id).outerjoin(Vehicle,Vehicle.id==RFQ.vehicle_id).where(RFQ.status.in_(['OPEN','IN_PROGRESS','QUOTED'])).order_by(RFQ.created_at.desc()).limit(200))).all()
    result=[]
    for r,p,v in rows:
        existing=await db.scalar(select(Quote).where(Quote.rfq_id==r.id,Quote.supplier_id==supplier.id))
        result.append({'id':r.id,'part_id':p.id,'part_name':p.name,'oem':p.oem,'category':p.category,'vehicle':(v.brand+' '+v.model) if v else '', 'quantity':r.quantity,'note':r.note,'status':r.status,'created_at':r.created_at.isoformat() if r.created_at else None,'my_quote':None if not existing else {'id':existing.id,'unit_price':float(existing.unit_price or 0),'delivery_days':existing.delivery_days,'note':existing.note,'status':existing.status}})
    return result

@router.post('/{rfq_id}/quotes')
async def submit_quote(rfq_id:int,data:dict,user=Depends(require_roles('SUPPLIER','SUPPLIER_ADMIN')),db:AsyncSession=Depends(get_db)):
    supplier=await db.scalar(select(Supplier).where(Supplier.owner_user_id==user.id))
    if not supplier:
        raise HTTPException(403,'پروفایل تأمین‌کننده به حساب شما متصل نیست.')
    rfq=await db.get(RFQ,rfq_id)
    if not rfq or rfq.status not in {'OPEN','IN_PROGRESS','QUOTED'}:
        raise HTTPException(404,'درخواست فعال پیدا نشد.')
    try:
        unit_price=float(data.get('unit_price',0))
        delivery_days=int(data.get('delivery_days',0))
    except (TypeError,ValueError):
        raise HTTPException(422,'قیمت و زمان تحویل معتبر نیست.')
    if unit_price<=0 or unit_price>1000000000000 or delivery_days<0 or delivery_days>365:
        raise HTTPException(422,'قیمت باید بیشتر از صفر و زمان تحویل بین صفر تا ۳۶۵ روز باشد.')
    note=str(data.get('note') or '').strip()[:1000]
    quote=await db.scalar(select(Quote).where(Quote.rfq_id==rfq.id,Quote.supplier_id==supplier.id))
    if quote:
        quote.unit_price=unit_price;quote.delivery_days=delivery_days;quote.note=note;quote.status='PENDING'
    else:
        quote=Quote(rfq_id=rfq.id,supplier_id=supplier.id,unit_price=unit_price,delivery_days=delivery_days,note=note,status='PENDING')
        db.add(quote)
    rfq.status='QUOTED'
    await db.commit()
    await db.refresh(quote)
    customer=await db.get(User,rfq.user_id)
    if customer and customer.phone:
        try:
            await send_sms_event(db,customer.phone,'rfq_quote',{'name':customer.full_name or 'کاربر','rfq_id':rfq.id},f'پاسخ استعلام شماره {rfq.id} در استاتور آماده مشاهده است.')
        except Exception:
            pass
    return {'ok':True,'quote_id':quote.id,'status':quote.status,'unit_price':float(quote.unit_price),'delivery_days':quote.delivery_days}
