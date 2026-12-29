from fastapi import APIRouter, Depends, Request, UploadFile, File, Form, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_, func
from ..models import SupplierInventory, PricingPolicy
from .pricing import resolve_part_pricing
from ..db import get_db
from ..models import Part, PartImageRequest, PartImageShare, Supplier
from ..schemas import PartOut
from ..cart import cart_available
from ..core.rate_limit import check_limit
from ..core.deps import current_user, require_roles
from pathlib import Path
import uuid
import base64
import json
import httpx
from ..models import PluginConfiguration
from ..integrations import decrypt_config
router=APIRouter(prefix='/parts',tags=['Parts'])
@router.get('',response_model=list[PartOut])
async def list_parts(request:Request,q:str='',category:str='',limit:int=Query(default=100,ge=1,le=500),offset:int=Query(default=0,ge=0),db:AsyncSession=Depends(get_db)):
    await check_limit(request,'parts',120,60)
    stmt=select(Part).where(Part.active==True)
    if q: stmt=stmt.where(or_(Part.name.ilike(f'%{q}%'),Part.oem.ilike(f'%{q}%'),Part.brand.ilike(f'%{q}%')))
    if category: stmt=stmt.where(Part.category==category)
    rows=(await db.scalars(stmt.order_by(Part.id.desc()).offset(offset).limit(limit))).all()
    ids=[x.id for x in rows]
    inventory_rows=(await db.execute(select(SupplierInventory.part_id,func.max(SupplierInventory.stock),func.min(SupplierInventory.unit_price)).where(SupplierInventory.part_id.in_(ids),SupplierInventory.stock>0,SupplierInventory.unit_price>0).group_by(SupplierInventory.part_id))).all() if ids else []
    inventory={int(pid):(int(stock or 0),float(price or 0)) for pid,stock,price in inventory_rows}
    active_policies=(await db.scalars(select(PricingPolicy).where(PricingPolicy.is_active.is_(True)))).all()
    result=[]
    for x in rows:
        pricing=await resolve_part_pricing(db,x,active_policies)
        mode=pricing["price_mode"]
        price=pricing["price"] if pricing["policy_applied"] else (inventory[x.id][1] if x.id in inventory else pricing["price"])
        if mode in {"CALL","UNANNOUNCED"}: price=0
        result.append(PartOut(id=x.id,name=x.name,oem=x.oem,category=x.category,brand=x.brand,price=price,price_on_request=mode=="CALL",price_mode=mode,compare_at_price=pricing["compare_at_price"],pricing_group=pricing["pricing_group"],wholesale_price=float(x.wholesale_price) if x.wholesale_price is not None else None,wholesale_min_qty=x.wholesale_min_qty,sales_mode=x.sales_mode,cart_enabled=cart_available(x),cart_disabled_reason=x.cart_disabled_reason or "",custom_attributes=x.custom_attributes,stock=inventory[x.id][0] if x.id in inventory else int(x.stock or 0),warranty=x.warranty,description=x.description,image_url=x.image_url,manufacturer_country=x.manufacturer_country,authenticity_status=x.authenticity_status,technical_specs=x.technical_specs))
    return result

@router.get('/{part_id}',response_model=PartOut)
async def get_part(part_id:int,db:AsyncSession=Depends(get_db)):
    x=await db.get(Part,part_id)
    if not x or not x.active: from fastapi import HTTPException; raise HTTPException(404,'قطعه پیدا نشد')
    inventory=(await db.execute(select(func.sum(SupplierInventory.stock),func.min(SupplierInventory.unit_price)).where(SupplierInventory.part_id==x.id,SupplierInventory.stock>0,SupplierInventory.unit_price>0))).one()
    stock=int(inventory[0] or 0) if inventory[0] else int(x.stock or 0)
    pricing=await resolve_part_pricing(db,x)
    mode=pricing["price_mode"]
    price=pricing["price"] if pricing["policy_applied"] else (float(inventory[1] or 0) if inventory[1] else float(x.price or 0))
    if mode in {"CALL","UNANNOUNCED"}: price=0
    return PartOut(id=x.id,name=x.name,oem=x.oem,category=x.category,brand=x.brand,price=price,price_on_request=mode=="CALL",price_mode=mode,compare_at_price=pricing["compare_at_price"],pricing_group=pricing["pricing_group"],sales_mode=x.sales_mode,cart_enabled=cart_available(x),cart_disabled_reason=x.cart_disabled_reason or "",wholesale_price=float(x.wholesale_price) if x.wholesale_price is not None else None,wholesale_min_qty=x.wholesale_min_qty,stock=stock,warranty=x.warranty,description=x.description,image_url=x.image_url,manufacturer_country=x.manufacturer_country,authenticity_status=x.authenticity_status,technical_specs=x.technical_specs)



async def _analyze_part_image(data: bytes, mime: str, description: str, db: AsyncSession):
    """Return a cautious visual description using the configured OpenAI-compatible vision model."""
    config_row = await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name == "voice_assistant"))
    config = decrypt_config(config_row.encrypted_config) if config_row else {}
    api_key = str(config.get("api_key") or "").strip()
    model = str(config.get("vision_model") or config.get("model") or "").strip()
    if not api_key or not model:
        return None
    base_url = str(config.get("base_url") or "https://api.openai.com/v1").rstrip("/")
    encoded = base64.b64encode(data).decode("ascii")
    prompt = (
        "این تصویر مربوط به قطعه خودرو است. فقط JSON معتبر برگردان با کلیدهای "
        "part_name, brand, oem, category, visual_description, search_terms, confidence. "
        "اگر مطمئن نیستی مقدار رشته را خالی و confidence را پایین بده. "
        "شماره فنی را فقط اگر واقعاً در تصویر خواناست استخراج کن؛ حدس نزن. "
        "search_terms آرایه‌ای از حداکثر ۸ عبارت فارسی یا انگلیسی برای جست‌وجوی کاتالوگ باشد. "
        "قیمت، موجودی، سازگاری خودرو یا اصالت را استنتاج نکن. "
        "توضیح کاربر: " + (description or "ارائه نشده")
    )
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(35.0)) as client:
            response = await client.post(
                base_url + "/chat/completions",
                headers={"Authorization": "Bearer " + api_key},
                json={
                    "model": model,
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                    "messages": [{
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {"type": "image_url", "image_url": {"url": "data:" + mime + ";base64," + encoded, "detail": "high"}}
                        ]
                    }]
                }
            )
            response.raise_for_status()
            raw = response.json()["choices"][0]["message"]["content"]
            parsed = json.loads(raw)
        terms = parsed.get("search_terms", [])
        if not isinstance(terms, list):
            terms = []
        return {
            "part_name": str(parsed.get("part_name") or "")[:180],
            "brand": str(parsed.get("brand") or "")[:100],
            "oem": str(parsed.get("oem") or "")[:100],
            "category": str(parsed.get("category") or "")[:100],
            "visual_description": str(parsed.get("visual_description") or "")[:500],
            "search_terms": list(dict.fromkeys(str(x).strip()[:100] for x in terms if str(x).strip()))[:8],
            "confidence": max(0, min(1, float(parsed.get("confidence") or 0)))
        }
    except Exception:
        return None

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
    analysis = await _analyze_part_image(data, image.content_type, description.strip()[:1000], db)
    request_row = PartImageRequest(
        user_id=user.id, image_url=image_url,
        description=description.strip()[:1000], status='PENDING_REVIEW'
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
    terms = [x for x in description.strip().split() if len(x) > 1]
    if analysis:
        terms = list(dict.fromkeys(terms + [analysis.get('part_name', ''), analysis.get('brand', ''), analysis.get('oem', ''), analysis.get('category', '')] + analysis.get('search_terms', [])))
        terms = [x for x in terms if len(x.strip()) > 1][:16]
    if terms:
        conditions = [Part.name.ilike(f'%{term}%') | Part.oem.ilike(f'%{term}%') | Part.brand.ilike(f'%{term}%') for term in terms[:8]]
        rows = (await db.scalars(select(Part).where(Part.active.is_(True), or_(*conditions)).order_by(Part.id.desc()).limit(8))).all()
        matches = [PartOut(id=x.id,name=x.name,oem=x.oem,category=x.category,brand=x.brand,price=float(x.price or 0),price_on_request=bool(x.price_on_request),wholesale_price=float(x.wholesale_price) if x.wholesale_price is not None else None,wholesale_min_qty=x.wholesale_min_qty,sales_mode=x.sales_mode,custom_attributes=x.custom_attributes,stock=x.stock,warranty=x.warranty,description=x.description,image_url=x.image_url).model_dump() for x in rows]
    return {
        'request_id': request_row.id, 'image_url': image_url,
        'status': request_row.status,
        'message': ('تحلیل اولیه تصویر: ' + (analysis.get('part_name') or 'نوع قطعه هنوز قطعی نیست') + ((' · برند احتمالی: ' + analysis['brand']) if analysis.get('brand') else '') + ((' · کد خوانده‌شده: ' + analysis['oem']) if analysis.get('oem') else '') + (' · ' + analysis['visual_description'] if analysis.get('visual_description') else '') + ' · این تشخیص خودکار اولیه است و پیش از خرید باید توسط کارشناس و مشخصات خودرو تأیید شود.') if analysis else 'تصویر دریافت شد و برای شناسایی توسط کارشناس قطعات ثبت شد. برای فعال‌کردن تحلیل خودکار، مدل بینایی و کلید API را در تنظیمات دستیار هوشمند وارد کنید.',
        'analysis': analysis,
        'matches': matches, 'shared_with_suppliers': supplier_count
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


@router.patch('/{part_id}/identity')
async def update_part_identity(part_id:int, payload:dict, user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db:AsyncSession=Depends(get_db)):
    part=await db.get(Part,part_id)
    if not part:
        raise HTTPException(404,'قطعه پیدا نشد')
    country=str(payload.get('manufacturer_country') or '').strip()
    status=str(payload.get('authenticity_status') or 'UNKNOWN').upper()
    if status not in {'UNKNOWN','VERIFIED_GENUINE','BRAND_NEW','AFTERMARKET','REFURBISHED','COUNTERFEIT_SUSPECTED'}:
        raise HTTPException(422,'وضعیت اصالت معتبر نیست')
    part.manufacturer_country=country[:80]
    part.authenticity_status=status
    part.technical_specs=str(payload.get('technical_specs') or '')[:5000]
    await db.commit()
    return {'success':True,'id':part.id,'manufacturer_country':part.manufacturer_country,'authenticity_status':part.authenticity_status,'technical_specs':part.technical_specs}
