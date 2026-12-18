from pathlib import Path
import uuid
import json
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import get_db
from ..models import Category, PartBrand, Part, Vehicle, SiteContent, VehiclePartFitment, ProductGroup, PartGroupLink
from ..core.deps import require_roles

router=APIRouter(prefix="/admin/content",tags=["Admin content"])
admin=Depends(require_roles("ADMIN","SUPER_ADMIN"))

@router.get("/categories")
async def categories(user=admin,db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(Category).order_by(Category.sort_order,Category.id))).all()
    return [{"id":x.id,"name":x.name,"slug":x.slug,"description":x.description,"image_url":x.image_url,"parent_id":x.parent_id,"is_active":x.is_active,"sort_order":x.sort_order} for x in rows]

@router.post("/categories")
async def create_category(payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    name=str(payload.get("name","")).strip()
    if not name: raise HTTPException(422,"نام دسته‌بندی الزامی است")
    row=Category(name=name,slug=str(payload.get("slug") or ("category-"+uuid.uuid4().hex[:8])),description=str(payload.get("description") or ""),image_url=str(payload.get("image_url") or ""),parent_id=payload.get("parent_id") or None,is_active=True,sort_order=int(payload.get("sort_order") or 0))
    db.add(row)
    try: await db.commit()
    except Exception: await db.rollback(); raise HTTPException(409,"نام یا شناسه دسته‌بندی تکراری است")
    await db.refresh(row)
    return {"id":row.id,"name":row.name}

@router.put("/categories/{item_id}")
async def update_category(item_id:int,payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    row=await db.get(Category,item_id)
    if not row: raise HTTPException(404,"دسته‌بندی پیدا نشد")
    for k in ("name","slug","description","image_url","parent_id","is_active","sort_order"):
        if k in payload: setattr(row,k,payload[k])
    await db.commit()
    return {"success":True}

@router.delete("/categories/{item_id}")
async def archive_category(item_id:int,user=admin,db:AsyncSession=Depends(get_db)):
    row=await db.get(Category,item_id)
    if not row: raise HTTPException(404,"دسته‌بندی پیدا نشد")
    row.is_active=False
    await db.commit()
    return {"success":True,"archived":True}

@router.get("/parts")
async def parts(user=admin,db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(Part).order_by(Part.id.desc()))).all()
    return [{"id":x.id,"name":x.name,"oem":x.oem,"category":x.category,"brand":x.brand,"price":float(x.price or 0),"price_on_request":bool(x.price_on_request),"stock":x.stock,"warranty":x.warranty,"description":x.description,"image_url":x.image_url,"active":x.active,"manufacturer_country":x.manufacturer_country,"authenticity_status":x.authenticity_status,"technical_specs":x.technical_specs,"price_mode":x.price_mode,"compare_at_price":float(x.compare_at_price) if x.compare_at_price is not None else None,"pricing_group":x.pricing_group,"category_id":x.category_id,"brand_id":x.brand_id,"wholesale_price":float(x.wholesale_price) if x.wholesale_price is not None else None,"wholesale_min_qty":x.wholesale_min_qty,"sales_mode":x.sales_mode,"cart_enabled":bool(x.cart_enabled),"cart_disabled_reason":x.cart_disabled_reason or "","custom_attributes":x.custom_attributes} for x in rows]

@router.post("/parts")
async def create_part(payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    if any(not str(payload.get(k,"")).strip() for k in ("name","oem","category")): raise HTTPException(422,"نام، کد OEM و دسته‌بندی الزامی است")
    row=Part(name=payload["name"],oem=payload["oem"],category=payload["category"],brand=str(payload.get("brand") or ""),price=payload.get("price") or 0,price_on_request=bool(payload.get("price_on_request",False)),price_mode=str(payload.get("price_mode") or ("CALL" if payload.get("price_on_request") else "FIXED")),compare_at_price=payload.get("compare_at_price"),pricing_group=str(payload.get("pricing_group") or ""),stock=int(payload.get("stock") or 0),warranty=str(payload.get("warranty") or ""),description=str(payload.get("description") or ""),image_url=str(payload.get("image_url") or ""),active=bool(payload.get("active",True)),manufacturer_country=str(payload.get("manufacturer_country") or ""),authenticity_status=str(payload.get("authenticity_status") or "UNKNOWN"),technical_specs=str(payload.get("technical_specs") or ""),category_id=payload.get("category_id") or None,brand_id=payload.get("brand_id") or None,wholesale_price=payload.get("wholesale_price") or None,wholesale_min_qty=max(1,int(payload.get("wholesale_min_qty") or 1)),sales_mode=str(payload.get("sales_mode") or "BOTH").upper(),cart_enabled=bool(payload.get("cart_enabled",True)),cart_disabled_reason=str(payload.get("cart_disabled_reason") or "").strip()[:500],custom_attributes=json.dumps(payload.get("custom_attributes") or {},ensure_ascii=False))
    if row.sales_mode not in {"BOTH","RETAIL_ONLY","WHOLESALE_ONLY"}: raise HTTPException(422,"نوع فروش معتبر نیست")
    db.add(row)
    try:
        await db.flush()
        vehicle_ids=list(dict.fromkeys(int(x) for x in payload.get("vehicle_ids",[]) or []))
        group_ids=list(dict.fromkeys(int(x) for x in payload.get("group_ids",[]) or []))
        if vehicle_ids:
            found=(await db.scalars(select(Vehicle.id).where(Vehicle.id.in_(vehicle_ids),Vehicle.is_active.is_(True)))).all()
            if set(vehicle_ids)!=set(found): raise HTTPException(422,"خودرو نامعتبر است")
            for vehicle_id in vehicle_ids: db.add(VehiclePartFitment(vehicle_id=vehicle_id,part_id=row.id,note="ثبت‌شده از فرم محصول",verified=bool(payload.get("fitment_verified",False))))
        if group_ids:
            found=(await db.scalars(select(ProductGroup.id).where(ProductGroup.id.in_(group_ids),ProductGroup.is_active.is_(True)))).all()
            if set(group_ids)!=set(found): raise HTTPException(422,"گروه نامعتبر است")
            for group_id in group_ids: db.add(PartGroupLink(part_id=row.id,group_id=group_id))
        await db.commit()
    except Exception as exc:
        await db.rollback()
        if isinstance(exc,HTTPException): raise
        raise HTTPException(409,"کد OEM تکراری یا اطلاعات نامعتبر است")
    return {"success":True,"id":row.id}

@router.put("/parts/{item_id}")
async def update_part(item_id:int,payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    row=await db.get(Part,item_id)
    if not row: raise HTTPException(404,"قطعه پیدا نشد")
    for k in ("name","oem","category","brand","price","price_on_request","stock","warranty","description","image_url","active","manufacturer_country","authenticity_status","technical_specs","category_id","brand_id","price_mode","compare_at_price","pricing_group","wholesale_price","wholesale_min_qty","sales_mode","cart_enabled","cart_disabled_reason"):
        if k in payload: setattr(row,k,payload[k])
    if "price_on_request" in payload and "price_mode" not in payload: row.price_mode="CALL" if payload["price_on_request"] else "FIXED"
    if "wholesale_min_qty" in payload: row.wholesale_min_qty=max(1,int(payload["wholesale_min_qty"] or 1))
    if "cart_disabled_reason" in payload:
        row.cart_disabled_reason=str(payload["cart_disabled_reason"] or "").strip()[:500]
    if "sales_mode" in payload:
        row.sales_mode=str(payload["sales_mode"]).upper()
        if row.sales_mode not in {"BOTH","RETAIL_ONLY","WHOLESALE_ONLY"}: raise HTTPException(422,"نوع فروش معتبر نیست")
    if "custom_attributes" in payload:
        if not isinstance(payload["custom_attributes"],dict): raise HTTPException(422,"ویژگی‌های محصول باید به‌صورت کلید و مقدار باشند")
        row.custom_attributes=json.dumps(payload["custom_attributes"],ensure_ascii=False)
    if "vehicle_ids" in payload or "group_ids" in payload:
        if "vehicle_ids" in payload:
            ids=list(dict.fromkeys(int(x) for x in payload.get("vehicle_ids") or []))
            found=(await db.scalars(select(Vehicle.id).where(Vehicle.id.in_(ids),Vehicle.is_active.is_(True)))).all() if ids else []
            if set(ids)!=set(found): raise HTTPException(422,"خودرو نامعتبر است")
            old=(await db.scalars(select(VehiclePartFitment).where(VehiclePartFitment.part_id==item_id))).all()
            existing={x.vehicle_id:x for x in old}
            for vehicle_id,row_fitment in existing.items():
                if vehicle_id not in ids: await db.delete(row_fitment)
            for vehicle_id in ids:
                if vehicle_id not in existing: db.add(VehiclePartFitment(vehicle_id=vehicle_id,part_id=item_id,note="ثبت‌شده از فرم محصول",verified=bool(payload.get("fitment_verified",False))))
        if "group_ids" in payload:
            ids=list(dict.fromkeys(int(x) for x in payload.get("group_ids") or []))
            found=(await db.scalars(select(ProductGroup.id).where(ProductGroup.id.in_(ids),ProductGroup.is_active.is_(True)))).all() if ids else []
            if set(ids)!=set(found): raise HTTPException(422,"گروه نامعتبر است")
            old=(await db.scalars(select(PartGroupLink).where(PartGroupLink.part_id==item_id))).all()
            for x in old: await db.delete(x)
            for group_id in ids: db.add(PartGroupLink(part_id=item_id,group_id=group_id))
    try: await db.commit()
    except Exception: await db.rollback(); raise HTTPException(409,"کد OEM تکراری یا اطلاعات نامعتبر است")
    return {"success":True}

@router.delete("/parts/{item_id}")
async def hide_part(item_id:int,user=admin,db:AsyncSession=Depends(get_db)):
    row=await db.get(Part,item_id)
    if not row: raise HTTPException(404,"قطعه پیدا نشد")
    row.active=False
    await db.commit()
    return {"success":True,"hidden":True}

@router.get("/brands")
async def brands(user=admin,db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(PartBrand).order_by(PartBrand.name))).all()
    return [{"id":x.id,"name":x.name,"slug":x.slug,"country":x.country,"description":x.description,"is_active":x.is_active} for x in rows]

@router.post("/brands")
async def create_brand(payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    name=str(payload.get("name","")).strip()
    if not name: raise HTTPException(422,"نام برند الزامی است")
    row=PartBrand(name=name,slug=str(payload.get("slug") or ("brand-"+uuid.uuid4().hex[:8])),country=str(payload.get("country") or ""),description=str(payload.get("description") or ""),is_active=True)
    db.add(row)
    try: await db.commit()
    except Exception: await db.rollback(); raise HTTPException(409,"نام یا شناسه برند تکراری است")
    return {"success":True,"id":row.id}

@router.put("/brands/{item_id}")
async def update_brand(item_id:int,payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    row=await db.get(PartBrand,item_id)
    if not row: raise HTTPException(404,"برند پیدا نشد")
    for k in ("name","slug","country","description","is_active"):
        if k in payload: setattr(row,k,payload[k])
    await db.commit()
    return {"success":True}

@router.delete("/brands/{item_id}")
async def hide_brand(item_id:int,user=admin,db:AsyncSession=Depends(get_db)):
    row=await db.get(PartBrand,item_id)
    if not row: raise HTTPException(404,"برند پیدا نشد")
    row.is_active=False
    await db.commit()
    return {"success":True,"hidden":True}

@router.post("/vehicles")
async def create_vehicle(payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    if not payload.get("brand") or not payload.get("model"): raise HTTPException(422,"برند و مدل خودرو الزامی است")
    allowed=("brand","model","year_from","year_to","engine","image_url","is_active","brand_latin","model_latin","trim","generation","engine_code","transmission","body_type","aliases")
    row=Vehicle(**{k:payload[k] for k in allowed if k in payload})
    db.add(row); await db.commit()
    return {"success":True,"id":row.id}

@router.get("/vehicles")
async def vehicles(user=admin,db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(Vehicle).order_by(Vehicle.brand,Vehicle.model))).all()
    return [{"id":x.id,"brand":x.brand,"model":x.model,"year_from":x.year_from,"year_to":x.year_to,"engine":x.engine,"image_url":x.image_url,"trim":x.trim,"generation":x.generation,"is_active":x.is_active} for x in rows]

@router.put("/vehicles/{item_id}")
async def update_vehicle(item_id:int,payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    row=await db.get(Vehicle,item_id)
    if not row: raise HTTPException(404,"خودرو پیدا نشد")
    for k in ("brand","model","year_from","year_to","engine","image_url","is_active","brand_latin","model_latin","trim","generation","engine_code","transmission","body_type","aliases"):
        if k in payload: setattr(row,k,payload[k])
    await db.commit()
    return {"success":True}

@router.delete("/vehicles/{item_id}")
async def hide_vehicle(item_id:int,user=admin,db:AsyncSession=Depends(get_db)):
    row=await db.get(Vehicle,item_id)
    if not row: raise HTTPException(404,"خودرو پیدا نشد")
    row.is_active=False
    await db.commit()
    return {"success":True,"hidden":True}

@router.get("/texts")
async def texts(user=admin,db:AsyncSession=Depends(get_db)):
    # Keep the public contact number editable from the site-content manager.
    phone=await db.scalar(select(SiteContent).where(SiteContent.content_key=="footer.contact_phone"))
    if phone is None:
        db.add(SiteContent(content_key="footer.contact_phone",value="09330121231"))
    price_label=await db.scalar(select(SiteContent).where(SiteContent.content_key=="pricing.unannounced_label"))
    if price_label is None:
        db.add(SiteContent(content_key="pricing.unannounced_label",value="قیمت اعلام نشده"))
    await db.commit()
    rows=(await db.scalars(select(SiteContent).order_by(SiteContent.content_key))).all()
    return [{"id":x.id,"key":x.content_key,"value":x.value} for x in rows]

@router.put("/texts")
async def save_text(payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    key=str(payload.get("key","")).strip()
    if not key: raise HTTPException(422,"کلید محتوا الزامی است")
    row=await db.scalar(select(SiteContent).where(SiteContent.content_key==key))
    if row is None: row=SiteContent(content_key=key,value=str(payload.get("value") or "")); db.add(row)
    else: row.value=str(payload.get("value") or "")
    await db.commit()
    return {"success":True}

@router.delete("/texts/{item_id}")
async def delete_text(item_id:int,user=admin,db:AsyncSession=Depends(get_db)):
    row=await db.get(SiteContent,item_id)
    if not row: raise HTTPException(404,"محتوا پیدا نشد")
    await db.delete(row)
    await db.commit()
    return {"success":True,"deleted":True}

@router.post("/media")
async def upload_media(file:UploadFile=File(...),user=admin):
    types={"image/jpeg":".jpg","image/png":".png","image/webp":".webp","image/gif":".gif"}
    if file.content_type not in types: raise HTTPException(415,"فرمت تصویر پشتیبانی نمی‌شود")
    data=await file.read()
    if not data or len(data)>8*1024*1024: raise HTTPException(413,"حجم تصویر باید کمتر از ۸ مگابایت باشد")
    name=uuid.uuid4().hex+types[file.content_type]
    folder=Path("/app/uploads"); folder.mkdir(parents=True,exist_ok=True)
    (folder/name).write_bytes(data)
    return {"url":"/uploads/"+name,"filename":name,"size":len(data)}


# Public read-only content endpoint consumed by the website.
public_router=APIRouter(tags=["Site content"])
@public_router.get("/site-content")
async def public_site_texts(db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(SiteContent).order_by(SiteContent.content_key))).all()
    return {x.content_key:x.value for x in rows}
