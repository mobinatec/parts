from fastapi import APIRouter, Depends, Request, UploadFile, File, Form, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_
from ..db import get_db
from ..models import Part, PartImageRequest
from ..schemas import PartOut
from ..core.rate_limit import check_limit
from ..core.deps import current_user, require_roles
from pathlib import Path
import uuid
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


@router.post('/image-identify')
async def image_identify(
    image: UploadFile = File(...),
    description: str = Form(default=''),
    user=Depends(current_user),
    db: AsyncSession=Depends(get_db)
):
    allowed = {'image/jpeg':'.jpg','image/png':'.png','image/webp':'.webp'}
    if image.content_type not in allowed:
        raise HTTPException(415,'فقط تصویر JPG، PNG یا WEBP پذیرفته می‌شود.')
    data = await image.read()
    if not data or len(data) > 8 * 1024 * 1024:
        raise HTTPException(413,'حجم تصویر باید کمتر از ۸ مگابایت باشد.')
    valid = (
        (image.content_type == 'image/jpeg' and data.startswith(b'\\xff\\xd8\\xff')) or
        (image.content_type == 'image/png' and data.startswith(b'\\x89PNG\\r\\n\\x1a\\n')) or
        (image.content_type == 'image/webp' and data.startswith(b'RIFF') and data[8:12] == b'WEBP')
    )
    if not valid:
        raise HTTPException(415,'محتوای فایل با فرمت تصویر اعلام‌شده مطابقت ندارد.')
    filename = uuid.uuid4().hex + allowed[image.content_type]
    folder = Path('/app/uploads')
    folder.mkdir(parents=True, exist_ok=True)
    (folder / filename).write_bytes(data)
    image_url = '/uploads/' + filename
    request_row = PartImageRequest(
        user_id=user.id, image_url=image_url,
        description=description.strip()[:1000], status='PENDING_REVIEW'
    )
    db.add(request_row)
    await db.commit()
    await db.refresh(request_row)
    matches = []
    terms = [x for x in description.strip().split() if len(x) > 1]
    if terms:
        conditions = [Part.name.ilike(f'%{term}%') | Part.oem.ilike(f'%{term}%') | Part.brand.ilike(f'%{term}%') for term in terms[:8]]
        rows = (await db.scalars(select(Part).where(Part.active.is_(True), or_(*conditions)).order_by(Part.id.desc()).limit(8))).all()
        matches = [PartOut(id=x.id,name=x.name,oem=x.oem,category=x.category,brand=x.brand,price=float(x.price or 0),stock=x.stock,warranty=x.warranty,description=x.description,image_url=x.image_url).model_dump() for x in rows]
    return {
        'request_id': request_row.id, 'image_url': image_url,
        'status': request_row.status,
        'message': 'تصویر دریافت شد و برای شناسایی توسط کارشناس قطعات ثبت شد. پیشنهادهای متنی احتمالی قطعی نیستند.',
        'matches': matches
    }

@router.get('/image-identify/mine')
async def my_image_requests(user=Depends(current_user), db: AsyncSession=Depends(get_db)):
    rows = (await db.scalars(select(PartImageRequest).where(PartImageRequest.user_id==user.id).order_by(PartImageRequest.id.desc()).limit(50))).all()
    return [{'id':x.id,'image_url':x.image_url,'description':x.description,'status':x.status,'admin_note':x.admin_note,'created_at':x.created_at.isoformat() if x.created_at else None} for x in rows]

@router.get('/image-identify/admin')
async def image_requests_admin(user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession=Depends(get_db)):
    from ..models import User
    rows = (await db.execute(select(PartImageRequest, User).join(User, User.id==PartImageRequest.user_id).order_by(PartImageRequest.id.desc()).limit(200))).all()
    return [{'id':r.id,'image_url':r.image_url,'description':r.description,'status':r.status,'admin_note':r.admin_note,'created_at':r.created_at.isoformat() if r.created_at else None,'customer_name':u.full_name,'customer_phone':u.phone} for r,u in rows]

@router.put('/image-identify/admin/{request_id}')
async def update_image_request(request_id:int, payload:dict, user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db:AsyncSession=Depends(get_db)):
    row=await db.get(PartImageRequest,request_id)
    if not row: raise HTTPException(404,'درخواست شناسایی پیدا نشد')
    status=str(payload.get('status') or row.status).upper()
    if status not in {'PENDING_REVIEW','IDENTIFIED','UNIDENTIFIED','CLOSED'}:
        raise HTTPException(422,'وضعیت درخواست معتبر نیست')
    row.status=status
    row.admin_note=str(payload.get('admin_note') or '')[:2000]
    await db.commit()
    return {'success':True,'id':row.id,'status':row.status}
