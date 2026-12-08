from fastapi import APIRouter, Depends, Request, UploadFile, File, Form, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_
from ..db import get_db
from ..models import Part, PartImageRequest, PartImageShare, Supplier
from ..schemas import PartOut
from ..core.rate_limit import check_limit
from ..core.deps import current_user, require_roles
from pathlib import Path
import uuid
import asyncio
import base64
import json
import urllib.request
import urllib.error
from ..config import settings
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



def _analyze_part_image(image_bytes: bytes, mime_type: str, description: str) -> dict:
    """Return a cautious structured visual assessment, or raise on provider failure."""
    if not settings.vision_api_key:
        return {}
    prompt = (
        "You are an automotive spare-parts visual triage assistant. Analyze the supplied photo. "
        "Return ONLY a JSON object with keys: is_automotive_part (boolean), part_name (string), "
        "brand (string), oem_candidates (array of strings), category (string), vehicle_make (string), "
        "vehicle_model (string), confidence (number 0..1), visual_description (string), "
        "caveats (array of strings). Identify only what is visibly supported. Never invent an OEM "
        "number, brand, vehicle fitment, or exact model. If uncertain, leave fields empty, use a low "
        "confidence, and explain what extra angle/marking is needed. Distinguish visible printed "
        "codes from inferred codes. Confidence is an estimate, not verification. "
        f"Customer context (untrusted hint, not proof): {description[:1000]}"
    )
    payload = {
        "model": settings.vision_model,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {
                    "url": f"data:{mime_type};base64,{base64.b64encode(image_bytes).decode('ascii')}",
                    "detail": "high"
                }}
            ]
        }],
        "response_format": {"type": "json_object"},
        "max_tokens": 700
    }
    request = urllib.request.Request(
        settings.vision_api_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {settings.vision_api_key}", "Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=35) as response:
            result = json.loads(response.read().decode("utf-8"))
        raw = result["choices"][0]["message"]["content"]
        parsed = json.loads(raw)
    except (urllib.error.URLError, TimeoutError, KeyError, IndexError, TypeError, ValueError, UnicodeDecodeError) as exc:
        raise RuntimeError("vision provider request failed") from exc

    def clean(value, limit=240):
        return str(value or "").strip()[:limit]
    codes = parsed.get("oem_candidates", [])
    caveats = parsed.get("caveats", [])
    try:
        confidence = max(0.0, min(1.0, float(parsed.get("confidence", 0))))
    except (TypeError, ValueError):
        confidence = 0.0
    return {
        "is_automotive_part": bool(parsed.get("is_automotive_part", False)),
        "part_name": clean(parsed.get("part_name"), 180),
        "brand": clean(parsed.get("brand"), 100),
        "oem_candidates": [clean(x, 80) for x in codes[:8] if clean(x, 80)] if isinstance(codes, list) else [],
        "category": clean(parsed.get("category"), 100),
        "vehicle_make": clean(parsed.get("vehicle_make"), 100),
        "vehicle_model": clean(parsed.get("vehicle_model"), 120),
        "confidence": confidence,
        "visual_description": clean(parsed.get("visual_description"), 1200),
        "caveats": [clean(x, 240) for x in caveats[:6] if clean(x, 240)] if isinstance(caveats, list) else []
    }


@router.post('/image-identify')
async def image_identify(
    image: UploadFile = File(...),
    description: str = Form(default=''),
    share_with_suppliers: bool = Form(default=False),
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
        (image.content_type == 'image/jpeg' and data.startswith(b'\xff\xd8\xff')) or
        (image.content_type == 'image/png' and data.startswith(b'\x89PNG\r\n\x1a\n')) or
        (image.content_type == 'image/webp' and data.startswith(b'RIFF') and data[8:12] == b'WEBP')
    )
    if not valid:
        raise HTTPException(415,'محتوای فایل با فرمت تصویر اعلام‌شده مطابقت ندارد.')
    filename = uuid.uuid4().hex + allowed[image.content_type]
    folder = Path('/app/uploads')
    folder.mkdir(parents=True, exist_ok=True)
    (folder / filename).write_bytes(data)
    image_url = '/uploads/' + filename
    vision_result = {}
    vision_status = 'NOT_CONFIGURED'
    if settings.vision_api_key:
        try:
            vision_result = await asyncio.to_thread(_analyze_part_image, data, image.content_type, description.strip())
            vision_status = 'COMPLETED'
        except Exception:
            vision_status = 'FAILED'

    request_row = PartImageRequest(
        user_id=user.id, image_url=image_url,
        description=description.strip()[:1000], status='PENDING_REVIEW',
        ai_result=json.dumps(vision_result, ensure_ascii=False) if vision_result else ''
    )
    db.add(request_row)
    await db.flush()
    supplier_count = 0
    if share_with_suppliers:
        suppliers = (await db.scalars(select(Supplier).where(Supplier.verified.is_(True)))).all()
        for supplier in suppliers:
            db.add(PartImageShare(image_request_id=request_row.id,supplier_id=supplier.id,status='SENT'))
        supplier_count = len(suppliers)
    await db.commit()
    await db.refresh(request_row)
    matches = []
    search_terms = []
    if vision_result:
        search_terms.extend(vision_result.get('oem_candidates', []))
        search_terms.extend([vision_result.get('part_name', ''), vision_result.get('brand', '')])
    search_terms.extend([x for x in description.strip().split() if len(x) > 1][:8])
    search_terms = list(dict.fromkeys(x.strip() for x in search_terms if x.strip()))[:12]
    if search_terms:
        conditions = [Part.name.ilike(f'%{term}%') | Part.oem.ilike(f'%{term}%') | Part.brand.ilike(f'%{term}%') for term in search_terms]
        rows = (await db.scalars(select(Part).where(Part.active.is_(True), or_(*conditions)).order_by(Part.id.desc()).limit(8))).all()
        matches = [PartOut(id=x.id,name=x.name,oem=x.oem,category=x.category,brand=x.brand,price=float(x.price or 0),stock=x.stock,warranty=x.warranty,description=x.description,image_url=x.image_url).model_dump() for x in rows]
    if vision_status == 'COMPLETED':
        message = 'تحلیل تصویری انجام شد؛ پیشنهادها و کدهای استخراج‌شده احتمالی‌اند و پیش از خرید باید با شماره فنی و مشخصات خودرو تطبیق داده شوند.'
    elif vision_status == 'NOT_CONFIGURED':
        message = 'تصویر ثبت شد، اما سرویس هوش مصنوعی هنوز روی سرور پیکربندی نشده است؛ درخواست برای بررسی کارشناس باقی ماند.'
    else:
        message = 'تصویر ثبت شد، اما سرویس تحلیل تصویر موقتاً پاسخ نداد؛ درخواست برای بررسی کارشناس باقی ماند.'
    return {
        'request_id': request_row.id, 'image_url': image_url,
        'status': request_row.status, 'ai_status': vision_status,
        'ai_result': vision_result,
        'message': message,
        'matches': matches, 'shared_with_suppliers': supplier_count
    }

@router.get('/image-identify/mine')
async def my_image_requests(user=Depends(current_user), db: AsyncSession=Depends(get_db)):
    rows = (await db.scalars(select(PartImageRequest).where(PartImageRequest.user_id==user.id).order_by(PartImageRequest.id.desc()).limit(50))).all()
    return [{'id':x.id,'image_url':x.image_url,'description':x.description,'status':x.status,'admin_note':x.admin_note,'ai_result':json.loads(x.ai_result) if x.ai_result else None,'created_at':x.created_at.isoformat() if x.created_at else None} for x in rows]

@router.get('/image-identify/admin')
async def image_requests_admin(user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession=Depends(get_db)):
    from ..models import User
    rows = (await db.execute(select(PartImageRequest, User).join(User, User.id==PartImageRequest.user_id).order_by(PartImageRequest.id.desc()).limit(200))).all()
    return [{'id':r.id,'image_url':r.image_url,'description':r.description,'status':r.status,'admin_note':r.admin_note,'ai_result':json.loads(r.ai_result) if r.ai_result else None,'created_at':r.created_at.isoformat() if r.created_at else None,'customer_name':u.full_name,'customer_phone':u.phone} for r,u in rows]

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

@router.get('/image-identify/supplier/inbox')
async def supplier_image_inbox(user=Depends(require_roles('SUPPLIER','SUPPLIER_ADMIN')),db:AsyncSession=Depends(get_db)):
    supplier=await db.scalar(select(Supplier).where(Supplier.owner_user_id==user.id))
    if not supplier:raise HTTPException(403,'پروفایل تأمین‌کننده به حساب شما متصل نشده است')
    rows=(await db.execute(select(PartImageShare,PartImageRequest).join(PartImageRequest,PartImageRequest.id==PartImageShare.image_request_id).where(PartImageShare.supplier_id==supplier.id).order_by(PartImageShare.id.desc()).limit(100))).all()
    return [{'share_id':share.id,'request_id':req.id,'image_url':req.image_url,'description':req.description,'suggested_part_name':share.suggested_part_name,'unit_price':float(share.unit_price) if share.unit_price is not None else None,'delivery_days':share.delivery_days,'note':share.note,'status':share.status,'created_at':req.created_at.isoformat() if req.created_at else None} for share,req in rows]

@router.post('/image-identify/{request_id}/supplier-offer')
async def supplier_image_offer(request_id:int,payload:dict,user=Depends(require_roles('SUPPLIER','SUPPLIER_ADMIN')),db:AsyncSession=Depends(get_db)):
    supplier=await db.scalar(select(Supplier).where(Supplier.owner_user_id==user.id))
    if not supplier:raise HTTPException(403,'پروفایل تأمین‌کننده به حساب شما متصل نشده است')
    share=await db.scalar(select(PartImageShare).where(PartImageShare.image_request_id==request_id,PartImageShare.supplier_id==supplier.id))
    if not share:raise HTTPException(404,'این درخواست تصویری برای شما ارسال نشده است')
    try:price=float(payload.get('unit_price'));days=int(payload.get('delivery_days',3))
    except (TypeError,ValueError):raise HTTPException(422,'قیمت و زمان تحویل معتبر نیست')
    if price<=0 or price>1000000000000 or days<0 or days>365:raise HTTPException(422,'قیمت یا زمان تحویل خارج از محدوده است')
    share.suggested_part_name=str(payload.get('suggested_part_name') or '')[:180]
    share.unit_price=price;share.delivery_days=days;share.note=str(payload.get('note') or '')[:1500];share.status='OFFERED'
    await db.commit();return {'success':True,'status':share.status}

@router.get('/image-identify/{request_id}/offers')
async def image_request_offers(request_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    req=await db.get(PartImageRequest,request_id)
    if not req or req.user_id!=user.id:raise HTTPException(404,'درخواست پیدا نشد')
    rows=(await db.execute(select(PartImageShare,Supplier).join(Supplier,Supplier.id==PartImageShare.supplier_id).where(PartImageShare.image_request_id==request_id,PartImageShare.status=='OFFERED').order_by(PartImageShare.unit_price))).all()
    return [{'supplier_name':supplier.name,'verified':supplier.verified,'suggested_part_name':share.suggested_part_name,'unit_price':float(share.unit_price or 0),'delivery_days':share.delivery_days,'note':share.note} for share,supplier in rows]
