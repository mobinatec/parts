import json
import re
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import get_db
from ..models import Advertisement, ProductGroup, PartGroupLink, Part, VehiclePartFitment, Vehicle
from ..core.deps import require_roles

router=APIRouter(tags=['Catalog groups, wholesale and advertisements'])
admin=Depends(require_roles('ADMIN','SUPER_ADMIN'))

def _json(value, fallback):
    if isinstance(value, (dict,list)): return value
    try: return json.loads(value or '')
    except (TypeError,ValueError): return fallback

def _date(value):
    if value in (None,''): return None
    try:
        parsed=datetime.fromisoformat(str(value).replace('Z','+00:00'))
        return parsed.astimezone(timezone.utc).replace(tzinfo=None) if parsed.tzinfo else parsed
    except ValueError: raise HTTPException(422,'تاریخ زمان‌بندی معتبر نیست')

def _safe_target(value):
    value=str(value or '').strip()[:700]
    if value and not (value.startswith('https://') or value.startswith('http://') or value.startswith('/#/') or value.startswith('#/') or (value.startswith('/') and not value.startswith('//'))):
        raise HTTPException(422,'لینک مقصد باید نشانی وب یا مسیر داخلی سایت باشد')
    return value

def _group_out(x):
    return {'id':x.id,'name':x.name,'slug':x.slug,'description':x.description,'group_type':x.group_type,'criteria':_json(x.criteria_json,{}),'is_active':x.is_active}

def _ad_out(x):
    return {'id':x.id,'title':x.title,'subtitle':x.subtitle,'image_url':x.image_url,'target_url':x.target_url,'placement':x.placement,'offer_code':x.offer_code,'starts_at':x.starts_at.isoformat() if x.starts_at else None,'ends_at':x.ends_at.isoformat() if x.ends_at else None,'priority':x.priority,'is_active':x.is_active}


async def _matching_ids(db,group):
    criteria=_json(group.criteria_json,{})
    links=set((await db.scalars(select(PartGroupLink.part_id).where(PartGroupLink.group_id==group.id))).all())
    if not criteria: return sorted(links)
    parts=(await db.scalars(select(Part).where(Part.active.is_(True)))).all()
    vehicle_keys=set()
    if 'vehicle_id' in criteria or 'vehicle_ids' in criteria:
        wanted=criteria.get('vehicle_ids') or ([criteria['vehicle_id']] if criteria.get('vehicle_id') else [])
        wanted={int(x) for x in wanted}
        vehicle_keys=set((await db.scalars(select(VehiclePartFitment.part_id).where(VehiclePartFitment.vehicle_id.in_(wanted),VehiclePartFitment.verified.is_(True)))).all()) if wanted else set()
    reserved={'category_id','brand_id','category','brand','pricing_group','sales_mode','vehicle_id','vehicle_ids','custom_attributes'}
    matches=set()
    for part in parts:
        ok=True
        for key,value in criteria.items():
            if key=='vehicle_id' or key=='vehicle_ids':
                ok=ok and part.id in vehicle_keys
            elif key=='custom_attributes':
                attrs=_json(part.custom_attributes,{})
                ok=ok and isinstance(value,dict) and all(attrs.get(k)==v for k,v in value.items())
            elif key in reserved:
                ok=ok and str(getattr(part,key,None))==str(value)
            else:
                attrs=_json(part.custom_attributes,{})
                ok=ok and attrs.get(key)==value
            if not ok: break
        if ok: matches.add(part.id)
    return sorted(links|matches)
@router.get('/admin/catalog/groups')
async def list_groups(user=admin,db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(ProductGroup).order_by(ProductGroup.name))).all()
    return [_group_out(x) for x in rows]

@router.post('/admin/catalog/groups')
async def create_group(payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    name=str(payload.get('name') or '').strip()
    if not name: raise HTTPException(422,'نام گروه الزامی است')
    slug=str(payload.get('slug') or re.sub(r'[^a-z0-9-]+','-',name.lower()).strip('-') or ('group-'+str(abs(hash(name)))))[:160]
    row=ProductGroup(name=name,slug=slug,description=str(payload.get('description') or ''),group_type=str(payload.get('group_type') or 'CUSTOM').upper(),criteria_json=json.dumps(payload.get('criteria') or {},ensure_ascii=False),is_active=bool(payload.get('is_active',True)))
    db.add(row)
    try: await db.commit()
    except Exception: await db.rollback(); raise HTTPException(409,'شناسه گروه تکراری یا نامعتبر است')
    await db.refresh(row); return _group_out(row)

@router.put('/admin/catalog/groups/{group_id}')
async def update_group(group_id:int,payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    row=await db.get(ProductGroup,group_id)
    if not row: raise HTTPException(404,'گروه پیدا نشد')
    for key in ('name','slug','description','group_type','is_active'):
        if key in payload: setattr(row,key,payload[key])
    if 'criteria' in payload: row.criteria_json=json.dumps(payload['criteria'] or {},ensure_ascii=False)
    await db.commit(); return _group_out(row)

@router.delete('/admin/catalog/groups/{group_id}')
async def archive_group(group_id:int,user=admin,db:AsyncSession=Depends(get_db)):
    row=await db.get(ProductGroup,group_id)
    if not row: raise HTTPException(404,'گروه پیدا نشد')
    row.is_active=False; await db.commit(); return {'success':True,'archived':True}

@router.get('/admin/catalog/parts/{part_id}/relations')
async def get_part_relations(part_id:int,user=admin,db:AsyncSession=Depends(get_db)):
    part=await db.get(Part,part_id)
    if not part: raise HTTPException(404,'محصول پیدا نشد')
    vehicles=(await db.scalars(select(VehiclePartFitment.vehicle_id).where(VehiclePartFitment.part_id==part_id))).all()
    groups=(await db.scalars(select(PartGroupLink.group_id).where(PartGroupLink.part_id==part_id))).all()
    return {'vehicle_ids':vehicles,'group_ids':groups,'custom_attributes':_json(part.custom_attributes,{})}

@router.put('/admin/catalog/parts/{part_id}/relations')
async def set_part_relations(part_id:int,payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    part=await db.get(Part,part_id)
    if not part: raise HTTPException(404,'محصول پیدا نشد')
    if 'vehicle_ids' in payload:
        ids=list(dict.fromkeys(int(x) for x in payload.get('vehicle_ids') or []))
        found=(await db.scalars(select(Vehicle.id).where(Vehicle.id.in_(ids),Vehicle.is_active.is_(True)))).all() if ids else []
        if set(ids)!=set(found): raise HTTPException(422,'یک یا چند خودرو معتبر نیست')
        old=(await db.scalars(select(VehiclePartFitment).where(VehiclePartFitment.part_id==part_id))).all()
        existing={row.vehicle_id:row for row in old}
        for vehicle_id,row_fitment in existing.items():
            if vehicle_id not in ids: await db.delete(row_fitment)
        for vehicle_id in ids:
            if vehicle_id not in existing: db.add(VehiclePartFitment(vehicle_id=vehicle_id,part_id=part_id,note='ثبت‌شده از فرم محصول',verified=bool(payload.get('fitment_verified',False))))
    if 'group_ids' in payload:
        ids=list(dict.fromkeys(int(x) for x in payload.get('group_ids') or []))
        found=(await db.scalars(select(ProductGroup.id).where(ProductGroup.id.in_(ids),ProductGroup.is_active.is_(True)))).all() if ids else []
        if set(ids)!=set(found): raise HTTPException(422,'یک یا چند گروه معتبر نیست')
        old=(await db.scalars(select(PartGroupLink).where(PartGroupLink.part_id==part_id))).all()
        for row in old: await db.delete(row)
        for group_id in ids: db.add(PartGroupLink(part_id=part_id,group_id=group_id))
    if 'custom_attributes' in payload:
        if not isinstance(payload['custom_attributes'],dict): raise HTTPException(422,'ویژگی‌های سفارشی باید به‌صورت کلید و مقدار ارسال شوند')
        part.custom_attributes=json.dumps(payload['custom_attributes'],ensure_ascii=False)
    await db.commit(); return {'success':True}

@router.get('/admin/catalog/ads')
async def list_ads(user=admin,db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(Advertisement).order_by(Advertisement.priority.desc(),Advertisement.id.desc()))).all()
    return [_ad_out(x) for x in rows]

@router.post('/admin/catalog/ads')
async def create_ad(payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    title=str(payload.get('title') or '').strip()
    if not title: raise HTTPException(422,'عنوان بنر الزامی است')
    placement=str(payload.get('placement') or 'HOME_HERO').upper()
    if placement not in {'HOME_HERO','CATALOG'}: raise HTTPException(422,'جایگاه تبلیغ معتبر نیست')
    row=Advertisement(title=title,subtitle=str(payload.get('subtitle') or '')[:300],image_url=str(payload.get('image_url') or '')[:700],target_url=_safe_target(payload.get('target_url')),placement=placement,offer_code=str(payload.get('offer_code') or '')[:80],starts_at=_date(payload.get('starts_at')),ends_at=_date(payload.get('ends_at')),priority=int(payload.get('priority') or 0),is_active=bool(payload.get('is_active',True)))
    if row.starts_at and row.ends_at and row.ends_at<=row.starts_at: raise HTTPException(422,'پایان کمپین باید بعد از شروع باشد')
    db.add(row); await db.commit(); await db.refresh(row); return _ad_out(row)

@router.put('/admin/catalog/ads/{ad_id}')
async def update_ad(ad_id:int,payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    row=await db.get(Advertisement,ad_id)
    if not row: raise HTTPException(404,'بنر پیدا نشد')
    for key in ('title','subtitle','image_url','target_url','placement','offer_code','priority','is_active'):
        if key in payload: setattr(row,key,_safe_target(payload[key]) if key=='target_url' else payload[key])
    if row.placement not in {'HOME_HERO','HOME_SECONDARY','CATALOG','PRODUCT'}: raise HTTPException(422,'جایگاه تبلیغ معتبر نیست')
    if 'starts_at' in payload: row.starts_at=_date(payload['starts_at'])
    if 'ends_at' in payload: row.ends_at=_date(payload['ends_at'])
    if row.starts_at and row.ends_at and row.ends_at<=row.starts_at: raise HTTPException(422,'پایان کمپین باید بعد از شروع باشد')
    await db.commit(); return _ad_out(row)

@router.delete('/admin/catalog/ads/{ad_id}')
async def disable_ad(ad_id:int,user=admin,db:AsyncSession=Depends(get_db)):
    row=await db.get(Advertisement,ad_id)
    if not row: raise HTTPException(404,'بنر پیدا نشد')
    row.is_active=False; await db.commit(); return {'success':True,'disabled':True}

@router.get('/ads')
async def public_ads(placement:str='HOME_HERO',db:AsyncSession=Depends(get_db)):
    now=datetime.utcnow()
    rows=(await db.scalars(select(Advertisement).where(Advertisement.is_active.is_(True),Advertisement.placement==placement.upper()).order_by(Advertisement.priority.desc(),Advertisement.id.desc()))).all()
    return [_ad_out(x) for x in rows if (not x.starts_at or x.starts_at<=now) and (not x.ends_at or x.ends_at>now)]

@router.get('/admin/catalog/wholesale')
async def wholesale_products(user=admin,db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(Part).where(Part.active.is_(True)).order_by(Part.name))).all()
    return [{'id':x.id,'name':x.name,'oem':x.oem,'retail_price':float(x.price or 0),'wholesale_price':float(x.wholesale_price) if x.wholesale_price is not None else None,'wholesale_min_qty':x.wholesale_min_qty,'sales_mode':x.sales_mode} for x in rows]


@router.get('/catalog/groups')
async def public_groups(db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(ProductGroup).where(ProductGroup.is_active.is_(True)).order_by(ProductGroup.name))).all()
    return [{'id':x.id,'name':x.name,'slug':x.slug,'group_type':x.group_type} for x in rows]

@router.get('/catalog/groups/{group_id}/part-ids')
async def public_group_part_ids(group_id:int,db:AsyncSession=Depends(get_db)):
    group=await db.get(ProductGroup,group_id)
    if not group or not group.is_active: raise HTTPException(404,'گروه پیدا نشد')
    return {'group_id':group.id,'part_ids':await _matching_ids(db,group)}

@router.get('/admin/catalog/groups/{group_id}/matches')
async def admin_group_matches(group_id:int,user=admin,db:AsyncSession=Depends(get_db)):
    group=await db.get(ProductGroup,group_id)
    if not group: raise HTTPException(404,'گروه پیدا نشد')
    ids=await _matching_ids(db,group)
    rows=(await db.scalars(select(Part).where(Part.id.in_(ids)).order_by(Part.name))).all() if ids else []
    return [{'id':x.id,'name':x.name,'oem':x.oem,'category':x.category,'brand':x.brand} for x in rows]
