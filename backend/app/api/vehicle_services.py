import json
import re
import secrets
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import get_db
from ..models import (
    CustomerVehicle, Vehicle, VinLookupRequest, PartDiagram, Part,
    PartWarranty, Supplier, Order, OrderReturn, OrderTrackingEvent,
    WorkshopProfile, WorkshopJob, CustomerVehicle, User, VehiclePartFitment, VehiclePartServiceRecord, VehicleOwnershipTransfer
)
from ..core.deps import current_user, require_roles

router = APIRouter(tags=['Vehicle garage, VIN, warranty and returns'])

@router.get('/garage')
async def garage(user=Depends(current_user), db:AsyncSession=Depends(get_db)):
    rows=(await db.execute(select(CustomerVehicle,Vehicle).join(Vehicle,Vehicle.id==CustomerVehicle.vehicle_id).where(CustomerVehicle.user_id==user.id).order_by(CustomerVehicle.id.desc()))).all()
    return [{'id':g.id,'vehicle_id':v.id,'brand':v.brand,'model':v.model,'year':g.model_year,'nickname':g.nickname,'vin':g.vin,'plate_number':g.plate_number,'mileage_km':g.mileage_km,'notes':g.notes} for g,v in rows]

@router.post('/garage',status_code=201)
async def add_garage_vehicle(data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    try: vehicle_id=int(data.get('vehicle_id')); mileage=int(data.get('mileage_km') or 0)
    except (TypeError,ValueError): raise HTTPException(422,'خودرو یا کارکرد معتبر نیست')
    vehicle=await db.get(Vehicle,vehicle_id)
    if not vehicle or not vehicle.is_active: raise HTTPException(404,'خودرو در کاتالوگ پیدا نشد')
    vin=str(data.get('vin') or '').strip().upper()
    if vin and not re.fullmatch(r'[A-HJ-NPR-Z0-9]{17}',vin): raise HTTPException(422,'شماره VIN باید ۱۷ نویسه معتبر داشته باشد')
    if mileage<0 or mileage>5000000: raise HTTPException(422,'کارکرد خودرو معتبر نیست')
    row=CustomerVehicle(user_id=user.id,vehicle_id=vehicle_id,nickname=str(data.get('nickname') or '')[:100],vin=vin,plate_number=str(data.get('plate_number') or '')[:30],model_year=int(data['model_year']) if data.get('model_year') else None,mileage_km=mileage,notes=str(data.get('notes') or '')[:1000])
    db.add(row);await db.commit();await db.refresh(row)
    return {'id':row.id,'vehicle_id':vehicle_id,'brand':vehicle.brand,'model':vehicle.model,'vin':row.vin,'mileage_km':row.mileage_km}

@router.patch('/garage/{garage_id}')
async def update_garage_vehicle(garage_id:int,data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    row=await db.get(CustomerVehicle,garage_id)
    if not row or row.user_id!=user.id:
        raise HTTPException(404,'خودرو در گاراژ شما پیدا نشد')
    try: mileage=int(data.get('mileage_km'))
    except (TypeError,ValueError): raise HTTPException(422,'کارکرد معتبر نیست')
    if mileage<0 or mileage>5000000:
        raise HTTPException(422,'کارکرد خودرو معتبر نیست')
    row.mileage_km=mileage
    await db.commit()
    return {'id':row.id,'mileage_km':row.mileage_km}

@router.delete('/garage/{garage_id}')
async def remove_garage_vehicle(garage_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    row=await db.get(CustomerVehicle,garage_id)
    if not row or row.user_id!=user.id: raise HTTPException(404,'خودرو در گاراژ شما پیدا نشد')
    await db.delete(row);await db.commit();return {'deleted':True}

@router.get('/garage/{garage_id}/compatible-parts')
async def garage_compatible_parts(garage_id:int,q:str='',user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    garage=await db.get(CustomerVehicle,garage_id)
    if not garage or garage.user_id!=user.id:
        raise HTTPException(404,'خودرو در گاراژ شما پیدا نشد')
    stmt=select(Part,VehiclePartFitment).join(VehiclePartFitment,VehiclePartFitment.part_id==Part.id).where(
        VehiclePartFitment.vehicle_id==garage.vehicle_id,
        VehiclePartFitment.verified.is_(True),Part.active.is_(True))
    if q.strip():
        term='%'+q.strip()+'%'
        stmt=stmt.where(Part.name.ilike(term)|Part.oem.ilike(term)|Part.brand.ilike(term)|Part.category.ilike(term))
    rows=(await db.execute(stmt.order_by(Part.category,Part.name).limit(100))).all()
    return [{'id':p.id,'name':p.name,'oem':p.oem,'brand':p.brand,'category':p.category,'price':float(p.price or 0),'stock':p.stock,'image_url':p.image_url,'fitment_note':fit.note} for p,fit in rows]

@router.get('/garage/{garage_id}/history')
async def garage_part_history(garage_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    garage=await db.get(CustomerVehicle,garage_id)
    if not garage or garage.user_id!=user.id:
        raise HTTPException(404,'خودرو در گاراژ شما پیدا نشد')
    rows=(await db.scalars(select(VehiclePartServiceRecord).where(VehiclePartServiceRecord.customer_vehicle_id==garage_id).order_by(VehiclePartServiceRecord.installed_at.desc(),VehiclePartServiceRecord.id.desc()))).all()
    return [{'id':x.id,'part_id':x.part_id,'part_name':x.part_name,'brand':x.brand,'supplier_name':x.supplier_name,'installed_at':x.installed_at.isoformat() if x.installed_at else None,'mileage_km':x.mileage_km,'next_due_km':x.next_due_km,'satisfaction':x.satisfaction,'notes':x.notes} for x in rows]

@router.post('/garage/{garage_id}/history',status_code=201)
async def add_garage_part_history(garage_id:int,data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    garage=await db.get(CustomerVehicle,garage_id)
    if not garage or garage.user_id!=user.id:
        raise HTTPException(404,'خودرو در گاراژ شما پیدا نشد')
    part_id=data.get('part_id')
    part=None
    if part_id:
        try: part=await db.get(Part,int(part_id))
        except (TypeError,ValueError): raise HTTPException(422,'شناسه قطعه معتبر نیست')
        if not part: raise HTTPException(404,'قطعه پیدا نشد')
    try:
        mileage=int(data.get('mileage_km') or 0)
        next_due=int(data['next_due_km']) if data.get('next_due_km') not in (None,'') else None
        installed=datetime.fromisoformat(str(data['installed_at'])) if data.get('installed_at') else None
        satisfaction=int(data['satisfaction']) if data.get('satisfaction') not in (None,'') else None
    except (TypeError,ValueError): raise HTTPException(422,'تاریخ، کارکرد یا امتیاز واردشده معتبر نیست')
    if mileage<0 or (next_due is not None and next_due<mileage) or (satisfaction is not None and satisfaction not in range(1,6)):
        raise HTTPException(422,'کارکرد بعدی یا امتیاز رضایت معتبر نیست')
    part_name=str(data.get('part_name') or (part.name if part else '')).strip()
    if not part_name: raise HTTPException(422,'نام قطعه را وارد کنید')
    if part:
        verified=await db.scalar(select(VehiclePartFitment).where(VehiclePartFitment.vehicle_id==garage.vehicle_id,VehiclePartFitment.part_id==part.id,VehiclePartFitment.verified.is_(True)))
        if not verified:
            raise HTTPException(422,'این قطعه هنوز برای خودروی شما به‌عنوان قطعه سازگار تأیید نشده است')
    row=VehiclePartServiceRecord(customer_vehicle_id=garage_id,part_id=part.id if part else None,part_name=part_name[:180],
        brand=str(data.get('brand') or (part.brand if part else ''))[:100],supplier_name=str(data.get('supplier_name') or '')[:180],
        installed_at=installed,mileage_km=mileage,next_due_km=next_due,satisfaction=satisfaction,notes=str(data.get('notes') or '')[:3000])
    db.add(row)
    if mileage>garage.mileage_km: garage.mileage_km=mileage
    await db.commit();await db.refresh(row)
    return {'id':row.id,'part_name':row.part_name,'brand':row.brand,'mileage_km':row.mileage_km}

@router.delete('/garage/{garage_id}/history/{record_id}')
async def delete_garage_part_history(garage_id:int,record_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    garage=await db.get(CustomerVehicle,garage_id)
    row=await db.get(VehiclePartServiceRecord,record_id)
    if not garage or garage.user_id!=user.id or not row or row.customer_vehicle_id!=garage_id:
        raise HTTPException(404,'سابقه قطعه پیدا نشد')
    await db.delete(row);await db.commit();return {'deleted':True}

@router.post('/garage/{garage_id}/transfer')
async def create_garage_transfer(garage_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    garage=await db.get(CustomerVehicle,garage_id)
    if not garage or garage.user_id!=user.id:
        raise HTTPException(404,'خودرو در گاراژ شما پیدا نشد')
    token=secrets.token_urlsafe(32)
    row=VehicleOwnershipTransfer(customer_vehicle_id=garage_id,from_user_id=user.id,token=token,expires_at=datetime.utcnow()+timedelta(days=7))
    db.add(row);await db.commit()
    return {'token':token,'expires_at':row.expires_at.isoformat(),'message':'پیوند انتقال مالکیت تا ۷ روز معتبر است. با پذیرش آن، خودرو و تمام سوابق قطعات به حساب مالک جدید منتقل می‌شود.'}

@router.post('/garage/transfer/accept')
async def accept_garage_transfer(data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    token=str(data.get('token') or '').strip()
    row=await db.scalar(select(VehicleOwnershipTransfer).where(VehicleOwnershipTransfer.token==token,VehicleOwnershipTransfer.used_at.is_(None)))
    if not row or row.expires_at<datetime.utcnow():
        raise HTTPException(404,'پیوند انتقال نامعتبر یا منقضی شده است')
    garage=await db.get(CustomerVehicle,row.customer_vehicle_id)
    if not garage or garage.user_id!=row.from_user_id or garage.user_id==user.id:
        raise HTTPException(409,'مالکیت خودرو تغییر کرده یا انتقال قابل انجام نیست')
    garage.user_id=user.id
    row.used_at=datetime.utcnow()
    await db.commit()
    return {'transferred':True,'garage_id':garage.id,'message':'خودرو و تمام سوابق ثبت‌شده آن به گاراژ شما منتقل شد.'}

@router.post('/vin/lookup')
async def vin_lookup(data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    vin=str(data.get('vin') or '').strip().upper()
    if not re.fullmatch(r'[A-HJ-NPR-Z0-9]{17}',vin): raise HTTPException(422,'VIN باید ۱۷ نویسه داشته باشد و شامل I، O یا Q نباشد')
    existing=await db.scalar(select(VinLookupRequest).where(VinLookupRequest.vin==vin,user.id==VinLookupRequest.user_id).order_by(VinLookupRequest.id.desc()))
    if existing: return {'request_id':existing.id,'status':existing.status,'vehicle_id':existing.vehicle_id,'message':'این VIN قبلاً ثبت شده است.'}
    row=VinLookupRequest(user_id=user.id,vin=vin,brand_hint=str(data.get('brand_hint') or '')[:100],model_hint=str(data.get('model_hint') or '')[:120],model_year=int(data['model_year']) if data.get('model_year') else None)
    db.add(row);await db.commit();await db.refresh(row)
    return {'request_id':row.id,'status':row.status,'coverage':'MANUAL_VERIFICATION','message':'ساختار VIN بررسی شد؛ رمزگشایی خودکار برای همه خودروهای ایرانی هنوز پوشش تأییدشده ندارد. درخواست برای تطبیق با بانک خودرو ثبت شد.'}

@router.get('/vin/requests/mine')
async def vin_requests(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(VinLookupRequest).where(VinLookupRequest.user_id==user.id).order_by(VinLookupRequest.id.desc()).limit(50))).all()
    return [{'id':x.id,'vin':x.vin,'brand_hint':x.brand_hint,'model_hint':x.model_hint,'model_year':x.model_year,'status':x.status,'admin_note':x.admin_note} for x in rows]

@router.get('/parts/{part_id}/diagram')
async def get_part_diagram(part_id:int,db:AsyncSession=Depends(get_db)):
    row=await db.scalar(select(PartDiagram).where(PartDiagram.part_id==part_id,PartDiagram.verified.is_(True)))
    if not row:return {'available':False,'message':'برای این قطعه هنوز نقشه انفجاری تأییدشده ثبت نشده است.'}
    try: markers=json.loads(row.markers_json or '[]')
    except Exception: markers=[]
    return {'available':True,'id':row.id,'title':row.title,'image_url':row.image_url,'markers':markers,'instructions':row.instructions}

@router.post('/admin/parts/{part_id}/diagram')
async def save_part_diagram(part_id:int,data:dict,user=Depends(require_roles('ADMIN','SUPER_ADMIN')),db:AsyncSession=Depends(get_db)):
    part=await db.get(Part,part_id)
    if not part:raise HTTPException(404,'قطعه پیدا نشد')
    image_url=str(data.get('image_url') or '').strip()
    if not image_url.startswith('/uploads/') and not image_url.startswith('https://'):raise HTTPException(422,'آدرس تصویر معتبر نیست')
    markers=data.get('markers') or []
    if not isinstance(markers,list) or len(markers)>100:raise HTTPException(422,'نقاط نقشه معتبر نیستند')
    row=await db.scalar(select(PartDiagram).where(PartDiagram.part_id==part_id))
    if not row:row=PartDiagram(part_id=part_id);db.add(row)
    row.title=str(data.get('title') or 'نمای انفجاری قطعه')[:180];row.image_url=image_url;row.markers_json=json.dumps(markers,ensure_ascii=False);row.instructions=str(data.get('instructions') or '')[:5000];row.verified=bool(data.get('verified',False))
    await db.commit();await db.refresh(row);return {'id':row.id,'verified':row.verified}

@router.get('/warranties/verify/{code}')
async def verify_warranty(code:str,db:AsyncSession=Depends(get_db)):
    row=await db.scalar(select(PartWarranty).where(PartWarranty.verification_code==code.strip()))
    if not row:raise HTTPException(404,'گواهی ضمانت پیدا نشد')
    part=await db.get(Part,row.part_id);supplier=await db.get(Supplier,row.supplier_id)
    return {'valid':row.status=='ACTIVE' and (not row.expires_at or row.expires_at>=datetime.utcnow()),'status':row.status,'part_name':part.name if part else '','oem':part.oem if part else '','supplier_name':supplier.name if supplier else '','serial_number':row.serial_number,'warranty_days':row.warranty_days,'expires_at':row.expires_at.isoformat() if row.expires_at else None,'note':row.note}

@router.post('/warranties')
async def register_warranty(data:dict,user=Depends(require_roles('SUPPLIER','SUPPLIER_ADMIN')),db:AsyncSession=Depends(get_db)):
    supplier=await db.scalar(select(Supplier).where(Supplier.owner_user_id==user.id))
    if not supplier:raise HTTPException(403,'حساب شما به پروفایل تأمین‌کننده متصل نیست')
    try:part_id=int(data.get('part_id'));days=int(data.get('warranty_days',0))
    except (TypeError,ValueError):raise HTTPException(422,'شناسه قطعه یا مدت ضمانت معتبر نیست')
    part=await db.get(Part,part_id)
    if not part or days<0 or days>3650:raise HTTPException(422,'قطعه یا مدت ضمانت معتبر نیست')
    serial=str(data.get('serial_number') or '').strip()
    if len(serial)<4 or len(serial)>120:raise HTTPException(422,'شماره سریال باید حداقل ۴ نویسه باشد')
    if await db.scalar(select(PartWarranty).where(PartWarranty.serial_number==serial)):raise HTTPException(409,'این شماره سریال قبلاً ثبت شده است')
    code=secrets.token_urlsafe(12)
    row=PartWarranty(part_id=part_id,supplier_id=supplier.id,serial_number=serial,verification_code=code,status='ACTIVE',warranty_days=days,purchased_at=datetime.utcnow(),expires_at=datetime.utcnow()+timedelta(days=days) if days else None,note=str(data.get('note') or '')[:1000])
    db.add(row);await db.commit();await db.refresh(row)
    return {'id':row.id,'verification_code':row.verification_code,'status':row.status}

@router.post('/orders/{order_id}/returns',status_code=201)
async def request_return(order_id:int,data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    order=await db.scalar(select(Order).where(Order.id==order_id,Order.user_id==user.id))
    if not order:raise HTTPException(404,'برای ثبت مرجوعی، سفارش معتبری در حساب شما پیدا نشد')
    try:quantity=int(data.get('quantity',1))
    except (TypeError,ValueError):raise HTTPException(422,'تعداد معتبر نیست')
    if quantity<1 or quantity>10000:raise HTTPException(422,'تعداد مرجوعی معتبر نیست')
    reason=str(data.get('reason') or '').strip()
    if reason not in {'DAMAGED','WRONG_ITEM','NOT_COMPATIBLE','MISSING_PARTS','OTHER'}:raise HTTPException(422,'دلیل مرجوعی را انتخاب کنید')
    row=OrderReturn(order_id=order_id,user_id=user.id,quantity=quantity,reason=reason,description=str(data.get('description') or '')[:2000])
    db.add(row);await db.commit();await db.refresh(row)
    return {'id':row.id,'status':row.status,'message':'درخواست مرجوعی ثبت شد و در انتظار بررسی است.'}

@router.get('/returns/mine')
async def my_returns(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(OrderReturn).where(OrderReturn.user_id==user.id).order_by(OrderReturn.id.desc()))).all()
    return [{'id':x.id,'order_id':x.order_id,'quantity':x.quantity,'reason':x.reason,'description':x.description,'status':x.status,'admin_note':x.admin_note,'created_at':x.created_at.isoformat() if x.created_at else None} for x in rows]

@router.get('/admin/returns')
async def admin_returns(user=Depends(require_roles('ADMIN','SUPER_ADMIN')),db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(OrderReturn).order_by(OrderReturn.id.desc()).limit(300))).all()
    return [{'id':x.id,'order_id':x.order_id,'user_id':x.user_id,'quantity':x.quantity,'reason':x.reason,'description':x.description,'status':x.status,'admin_note':x.admin_note} for x in rows]

@router.put('/admin/returns/{return_id}')
async def update_return(return_id:int,data:dict,user=Depends(require_roles('ADMIN','SUPER_ADMIN')),db:AsyncSession=Depends(get_db)):
    row=await db.get(OrderReturn,return_id)
    if not row:raise HTTPException(404,'درخواست مرجوعی پیدا نشد')
    status=str(data.get('status') or row.status).upper()
    if status not in {'REQUESTED','APPROVED','REJECTED','RECEIVED','REFUNDED'}:raise HTTPException(422,'وضعیت مرجوعی معتبر نیست')
    row.status=status;row.admin_note=str(data.get('admin_note') or '')[:2000]
    await db.commit();return {'id':row.id,'status':row.status}

@router.get('/orders/{order_id}/tracking')
async def order_tracking(order_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    order=await db.get(Order,order_id)
    if not order or order.user_id!=user.id:raise HTTPException(404,'سفارش پیدا نشد')
    rows=(await db.scalars(select(OrderTrackingEvent).where(OrderTrackingEvent.order_id==order_id).order_by(OrderTrackingEvent.id))).all()
    return [{'id':x.id,'status':x.status,'title':x.title,'description':x.description,'carrier':x.carrier,'tracking_code':x.tracking_code,'created_at':x.created_at.isoformat() if x.created_at else None} for x in rows]

@router.post('/admin/orders/{order_id}/tracking')
async def add_tracking_event(order_id:int,data:dict,user=Depends(require_roles('ADMIN','SUPER_ADMIN','STAFF')),db:AsyncSession=Depends(get_db)):
    order=await db.get(Order,order_id)
    if not order:raise HTTPException(404,'سفارش پیدا نشد')
    status=str(data.get('status') or '').upper()
    allowed={'CONFIRMED','PROCESSING','PACKED','SHIPPED','IN_TRANSIT','OUT_FOR_DELIVERY','DELIVERED','CANCELLED'}
    if status not in allowed:raise HTTPException(422,'وضعیت رهگیری معتبر نیست')
    title=str(data.get('title') or status)[:180]
    event=OrderTrackingEvent(order_id=order_id,status=status,title=title,description=str(data.get('description') or '')[:2000],carrier=str(data.get('carrier') or '')[:100],tracking_code=str(data.get('tracking_code') or '')[:120])
    order.status=status
    db.add(event);await db.commit();await db.refresh(event)
    return {'id':event.id,'status':event.status}

@router.get('/workshops')
async def list_workshops(db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(WorkshopProfile).where(WorkshopProfile.verified.is_(True)).order_by(WorkshopProfile.name).limit(200))).all()
    return [{'id':x.id,'name':x.name,'city':x.city,'phone':x.phone,'address':x.address,'verified':x.verified} for x in rows]

@router.get('/workshop/profile')
async def workshop_profile(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    row=await db.scalar(select(WorkshopProfile).where(WorkshopProfile.owner_user_id==user.id))
    if not row:return None
    return {'id':row.id,'name':row.name,'city':row.city,'phone':row.phone,'address':row.address,'verified':row.verified}

@router.post('/workshop/profile')
async def save_workshop_profile(data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    name=str(data.get('name') or '').strip()
    if len(name)<3:raise HTTPException(422,'نام تعمیرگاه حداقل ۳ نویسه باشد')
    row=await db.scalar(select(WorkshopProfile).where(WorkshopProfile.owner_user_id==user.id))
    if not row:row=WorkshopProfile(owner_user_id=user.id,name=name);db.add(row)
    row.name=name[:180];row.city=str(data.get('city') or '')[:100];row.phone=str(data.get('phone') or '')[:20];row.address=str(data.get('address') or '')[:1000]
    row.verified=False
    await db.commit();await db.refresh(row)
    return {'id':row.id,'name':row.name,'city':row.city,'verified':row.verified,'message':'پروفایل تعمیرگاه ثبت شد و برای احراز هویت در انتظار بررسی است.'}

@router.get('/workshop/jobs')
async def workshop_jobs(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    workshop=await db.scalar(select(WorkshopProfile).where(WorkshopProfile.owner_user_id==user.id))
    if workshop:
        rows=(await db.execute(select(WorkshopJob,CustomerVehicle,Vehicle,User).join(CustomerVehicle,CustomerVehicle.id==WorkshopJob.customer_vehicle_id).join(Vehicle,Vehicle.id==CustomerVehicle.vehicle_id).join(User,User.id==WorkshopJob.customer_user_id).where(WorkshopJob.workshop_id==workshop.id).order_by(WorkshopJob.id.desc()))).all()
        return [{'id':j.id,'title':j.title,'description':j.description,'status':j.status,'estimated_cost':float(j.estimated_cost or 0),'notes':j.notes,'vehicle':v.brand+' '+v.model,'customer_name':u.full_name,'created_at':j.created_at.isoformat() if j.created_at else None} for j,g,v,u in rows]
    rows=(await db.execute(select(WorkshopJob,WorkshopProfile,CustomerVehicle,Vehicle).join(WorkshopProfile,WorkshopProfile.id==WorkshopJob.workshop_id).join(CustomerVehicle,CustomerVehicle.id==WorkshopJob.customer_vehicle_id).join(Vehicle,Vehicle.id==CustomerVehicle.vehicle_id).where(WorkshopJob.customer_user_id==user.id).order_by(WorkshopJob.id.desc()))).all()
    return [{'id':j.id,'workshop_id':w.id,'workshop_name':w.name,'title':j.title,'description':j.description,'status':j.status,'estimated_cost':float(j.estimated_cost or 0),'vehicle':v.brand+' '+v.model,'created_at':j.created_at.isoformat() if j.created_at else None} for j,w,g,v in rows]

@router.post('/workshop/jobs',status_code=201)
async def create_workshop_job(data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    try:workshop_id=int(data.get('workshop_id'));garage_id=int(data.get('customer_vehicle_id'))
    except (TypeError,ValueError):raise HTTPException(422,'تعمیرگاه و خودرو را انتخاب کنید')
    workshop=await db.get(WorkshopProfile,workshop_id)
    garage=await db.get(CustomerVehicle,garage_id)
    if not workshop or not workshop.verified:raise HTTPException(404,'تعمیرگاه تأییدشده پیدا نشد')
    if not garage or garage.user_id!=user.id:raise HTTPException(404,'خودرو در گاراژ شما پیدا نشد')
    title=str(data.get('title') or '').strip()
    if len(title)<3:raise HTTPException(422,'عنوان درخواست تعمیر حداقل ۳ نویسه باشد')
    row=WorkshopJob(workshop_id=workshop_id,customer_user_id=user.id,customer_vehicle_id=garage_id,title=title[:180],description=str(data.get('description') or '')[:3000])
    db.add(row);await db.commit();await db.refresh(row)
    return {'id':row.id,'status':row.status}

@router.put('/workshop/jobs/{job_id}')
async def update_workshop_job(job_id:int,data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    row=await db.get(WorkshopJob,job_id)
    workshop=await db.scalar(select(WorkshopProfile).where(WorkshopProfile.owner_user_id==user.id))
    if not row or not workshop or row.workshop_id!=workshop.id:raise HTTPException(404,'پرونده تعمیر پیدا نشد')
    status=str(data.get('status') or row.status).upper()
    if status not in {'REQUESTED','ACCEPTED','DIAGNOSIS','WAITING_PART','IN_REPAIR','READY','DELIVERED','REJECTED'}:raise HTTPException(422,'وضعیت تعمیر معتبر نیست')
    try:cost=float(data.get('estimated_cost',row.estimated_cost or 0))
    except (TypeError,ValueError):raise HTTPException(422,'هزینه برآوردی معتبر نیست')
    if cost<0 or cost>1000000000000:raise HTTPException(422,'هزینه خارج از محدوده است')
    row.status=status;row.estimated_cost=cost;row.notes=str(data.get('notes') or '')[:2000]
    await db.commit();return {'id':row.id,'status':row.status}

@router.get('/admin/workshops')
async def admin_workshops(user=Depends(require_roles('ADMIN','SUPER_ADMIN')),db:AsyncSession=Depends(get_db)):
    rows=(await db.execute(select(WorkshopProfile,User).join(User,User.id==WorkshopProfile.owner_user_id).order_by(WorkshopProfile.id.desc()))).all()
    return [{'id':w.id,'owner_user_id':u.id,'owner_name':u.full_name,'name':w.name,'city':w.city,'phone':w.phone,'address':w.address,'verified':w.verified} for w,u in rows]

@router.put('/admin/workshops/{workshop_id}')
async def verify_workshop(workshop_id:int,data:dict,user=Depends(require_roles('ADMIN','SUPER_ADMIN')),db:AsyncSession=Depends(get_db)):
    row=await db.get(WorkshopProfile,workshop_id)
    if not row:raise HTTPException(404,'تعمیرگاه پیدا نشد')
    row.verified=bool(data.get('verified',False))
    await db.commit()
    return {'id':row.id,'verified':row.verified}

@router.get('/admin/vin/requests')
async def admin_vin_requests(user=Depends(require_roles('ADMIN','SUPER_ADMIN')),db:AsyncSession=Depends(get_db)):
    rows=(await db.execute(select(VinLookupRequest,User).join(User,User.id==VinLookupRequest.user_id).order_by(VinLookupRequest.id.desc()).limit(300))).all()
    return [{'id':r.id,'user_id':u.id,'customer_name':u.full_name,'vin':r.vin,'brand_hint':r.brand_hint,'model_hint':r.model_hint,'model_year':r.model_year,'vehicle_id':r.vehicle_id,'status':r.status,'admin_note':r.admin_note} for r,u in rows]

@router.put('/admin/vin/requests/{request_id}')
async def update_vin_request(request_id:int,data:dict,user=Depends(require_roles('ADMIN','SUPER_ADMIN')),db:AsyncSession=Depends(get_db)):
    row=await db.get(VinLookupRequest,request_id)
    if not row:raise HTTPException(404,'درخواست VIN پیدا نشد')
    status=str(data.get('status') or row.status).upper()
    if status not in {'PENDING_VERIFICATION','MATCHED','NOT_COVERED','REJECTED'}:raise HTTPException(422,'وضعیت درخواست معتبر نیست')
    vehicle_id=data.get('vehicle_id')
    if vehicle_id:
        vehicle=await db.get(Vehicle,int(vehicle_id))
        if not vehicle:raise HTTPException(404,'خودرو پیدا نشد')
        row.vehicle_id=vehicle.id
    row.status=status;row.admin_note=str(data.get('admin_note') or '')[:2000]
    await db.commit()
    return {'id':row.id,'status':row.status,'vehicle_id':row.vehicle_id}
