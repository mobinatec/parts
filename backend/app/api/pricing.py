from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import get_db
from ..models import Part, PricingPolicy
from ..core.deps import require_roles

router=APIRouter(prefix="/admin/pricing",tags=["Admin pricing"])
admin=Depends(require_roles("ADMIN","SUPER_ADMIN"))
VALID_SCOPES={"ALL","CATEGORY","GROUP","PART"}
VALID_MODES={"FIXED","CALL","UNANNOUNCED","DISCOUNT"}

async def _next_policy_timestamp(db):
    # MySQL DATETIME columns use second precision by default. Advance at least
    # one second when necessary so a just-saved policy always outranks older
    # policies even when two edits happen within the same second.
    rows=(await db.scalars(select(PricingPolicy))).all()
    latest=max((item.updated_at or item.created_at for item in rows if item.updated_at or item.created_at),default=None)
    now=datetime.utcnow().replace(microsecond=0)
    if latest is not None and now<=latest:
        now=latest.replace(microsecond=0)+timedelta(seconds=1)
    return now

def _money(value):
    return Decimal(str(value or 0)).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)

async def resolve_part_pricing(db,part,policies=None):
    if policies is None:
        policies=(await db.scalars(select(PricingPolicy).where(PricingPolicy.is_active.is_(True)))).all()
    # Pricing is last-write-wins across every applicable scope; scope specificity is irrelevant.
    applicable=[]
    scopes={("PART",str(part.id)),("GROUP",str(part.pricing_group or "")),("CATEGORY",str(part.category or "")),("ALL","")}
    for item in policies:
        if item.is_active and (item.scope_type,item.scope_value) in scopes:
            stamp=item.updated_at or item.created_at
            applicable.append((stamp or datetime.min,item.id,item))
    policy=max(applicable,key=lambda entry:(entry[0],entry[1]))[2] if applicable else None
    if policy:
        mode=policy.price_mode
        policy_details={"policy_mode":mode,"policy_scope_type":policy.scope_type,"policy_scope_value":policy.scope_value,"policy_price":float(policy.price) if policy.price is not None else None,"policy_discount_type":policy.discount_type,"policy_discount_value":float(policy.discount_value) if policy.discount_value is not None else None,"policy_updated_at":(policy.updated_at or policy.created_at).isoformat() if (policy.updated_at or policy.created_at) else None}
        base=_money(policy.price if policy.price is not None else (part.compare_at_price if part.compare_at_price is not None and part.compare_at_price>part.price else part.price))
        if mode=="DISCOUNT":
            original=base
            if policy.discount_type=="PERCENT":
                current=(base*(Decimal("100")-_money(policy.discount_value))/Decimal("100")).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)
            else:
                current=base-_money(policy.discount_value)
            current=max(Decimal("0"),current)
            return {"price_mode":"FIXED","price":float(current),"compare_at_price":float(original),"pricing_group":part.pricing_group or "","policy_applied":True,"policy_id":policy.id,**policy_details}
        return {"price_mode":mode,"price":float(base),"compare_at_price":float(part.compare_at_price or 0) or None,"pricing_group":part.pricing_group or "","policy_applied":True,"policy_id":policy.id,**policy_details}
    direct_mode=part.price_mode or ("CALL" if part.price_on_request else "FIXED")
    if part.price_on_request and direct_mode=="FIXED":
        direct_mode="CALL"
    policy_details={"policy_mode":direct_mode,"policy_scope_type":"DIRECT","policy_scope_value":str(part.id),"policy_price":float(_money(part.price)),"policy_discount_type":None,"policy_discount_value":None,"policy_updated_at":None}
    if direct_mode in {"CALL","UNANNOUNCED"}:
        return {"price_mode":direct_mode,"price":float(_money(part.price)),"compare_at_price":float(part.compare_at_price or 0) or None,"pricing_group":part.pricing_group or "","policy_applied":False,"policy_id":None,**policy_details}
    if part.compare_at_price is not None and part.compare_at_price>part.price:
        return {"price_mode":"FIXED","price":float(_money(part.price)),"compare_at_price":float(_money(part.compare_at_price)),"pricing_group":part.pricing_group or "","policy_applied":False,"policy_id":None,**policy_details}
    return {"price_mode":"FIXED","price":float(_money(part.price)),"compare_at_price":float(part.compare_at_price or 0) or None,"pricing_group":part.pricing_group or "","policy_applied":False,"policy_id":None}

def _validate(payload):
    scope=str(payload.get("scope_type","")).upper()
    value=str(payload.get("scope_value") or "").strip()
    mode=str(payload.get("price_mode","")).upper()
    if scope not in VALID_SCOPES: raise HTTPException(422,"دامنه سیاست قیمت معتبر نیست")
    if scope=="ALL": value=""
    elif not value: raise HTTPException(422,"مقدار هدف سیاست الزامی است")
    if mode not in VALID_MODES: raise HTTPException(422,"روش قیمت‌گذاری معتبر نیست")
    price=payload.get("price")
    discount=payload.get("discount_value")
    if mode=="FIXED" and (price is None or _money(price)<0): raise HTTPException(422,"قیمت معتبر وارد کنید")
    if mode=="DISCOUNT":
        if discount is None or _money(discount)<=0: raise HTTPException(422,"مقدار تخفیف باید بیشتر از صفر باشد")
        kind=str(payload.get("discount_type","PERCENT")).upper()
        if kind not in {"PERCENT","FIXED"}: raise HTTPException(422,"نوع تخفیف معتبر نیست")
        if kind=="PERCENT" and _money(discount)>100: raise HTTPException(422,"درصد تخفیف نمی‌تواند بیشتر از ۱۰۰ باشد")
    return scope,value,mode

@router.get("/dashboard")
async def pricing_dashboard(q:str="",mode:str="",db:AsyncSession=Depends(get_db),user=admin):
    stmt=select(Part).where(Part.active.is_(True))
    if q.strip():
        needle="%"+q.strip()+"%"
        stmt=stmt.where(or_(Part.name.ilike(needle),Part.oem.ilike(needle),Part.brand.ilike(needle),Part.category.ilike(needle),Part.pricing_group.ilike(needle)))
    rows=(await db.scalars(stmt.order_by(Part.name))).all()
    active_policies=(await db.scalars(select(PricingPolicy).where(PricingPolicy.is_active.is_(True)))).all()
    result=[]
    for part in rows:
        pricing=await resolve_part_pricing(db,part,active_policies)
        if mode and pricing["price_mode"]!=mode.upper(): continue
        result.append({"id":part.id,"name":part.name,"oem":part.oem,"brand":part.brand,"category":part.category,"stock":part.stock,"price":pricing["price"],"price_mode":pricing["price_mode"],"compare_at_price":pricing["compare_at_price"],"base_price":float(part.price or 0),"base_compare_at_price":float(part.compare_at_price) if part.compare_at_price is not None else None,"pricing_group":pricing["pricing_group"],"policy_applied":pricing["policy_applied"],"policy_id":pricing["policy_id"],"policy_mode":pricing.get("policy_mode"),"policy_scope_type":pricing.get("policy_scope_type"),"policy_scope_value":pricing.get("policy_scope_value"),"policy_price":pricing.get("policy_price"),"policy_discount_type":pricing.get("policy_discount_type"),"policy_discount_value":pricing.get("policy_discount_value"),"policy_updated_at":pricing.get("policy_updated_at")})
    policies=(await db.scalars(select(PricingPolicy).order_by(PricingPolicy.id.desc()))).all()
    return {"products":result,"policies":[{"id":x.id,"scope_type":x.scope_type,"scope_value":x.scope_value,"price_mode":x.price_mode,"price":float(x.price) if x.price is not None else None,"discount_type":x.discount_type,"discount_value":float(x.discount_value) if x.discount_value is not None else None,"is_active":x.is_active} for x in policies]}

@router.post("/policies")
async def save_policy(payload:dict,db:AsyncSession=Depends(get_db),user=admin):
    scope,value,mode=_validate(payload)
    row=await db.scalar(select(PricingPolicy).where(PricingPolicy.scope_type==scope,PricingPolicy.scope_value==value))
    if row is None:
        row=PricingPolicy(scope_type=scope,scope_value=value)
        db.add(row)
    row.price_mode=mode
    row.updated_at=await _next_policy_timestamp(db)
    row.price=payload.get("price") if mode=="FIXED" else None
    row.discount_type=str(payload.get("discount_type","PERCENT")).upper()
    row.discount_value=payload.get("discount_value") if mode=="DISCOUNT" else None
    row.is_active=bool(payload.get("is_active",True))
    await db.commit()
    return {"success":True,"id":row.id,"price_mode":mode,"updated_at":row.updated_at.isoformat()}

@router.delete("/policies/{policy_id}")
async def delete_policy(policy_id:int,db:AsyncSession=Depends(get_db),user=admin):
    row=await db.get(PricingPolicy,policy_id)
    if not row: raise HTTPException(404,"سیاست قیمت پیدا نشد")
    await db.delete(row);await db.commit()
    return {"success":True}

@router.get("/parts/{part_id}")
async def get_part_pricing(part_id:int,db:AsyncSession=Depends(get_db),user=admin):
    part=await db.get(Part,part_id)
    if not part: raise HTTPException(404,"محصول پیدا نشد")
    return {"id":part.id,**(await resolve_part_pricing(db,part))}

@router.put("/parts/{part_id}")
async def update_part_pricing(part_id:int,payload:dict,db:AsyncSession=Depends(get_db),user=admin):
    part=await db.get(Part,part_id)
    if not part: raise HTTPException(404,"محصول پیدا نشد")
    mode=str(payload.get("price_mode",part.price_mode or "FIXED")).upper()
    if mode not in VALID_MODES: raise HTTPException(422,"روش قیمت‌گذاری معتبر نیست")
    if mode=="DISCOUNT":
        _validate({"scope_type":"PART","scope_value":str(part.id),"price_mode":mode,"discount_type":payload.get("discount_type","PERCENT"),"discount_value":payload.get("discount_value")})
    if "price" in payload:
        price=_money(payload["price"])
        if price<0: raise HTTPException(422,"قیمت معتبر نیست")
        part.price=price
    if "compare_at_price" in payload:
        original=payload["compare_at_price"]
        part.compare_at_price=_money(original) if original not in (None,"") else None
        # Compare-at price is relevant only when an actual discount is selected.
        # Switching to FIXED, CALL, or UNANNOUNCED must not be blocked by a
        # stale optional compare_at_price value left from a previous edit.
        if mode=="DISCOUNT" and part.compare_at_price is not None and part.compare_at_price<part.price:
            raise HTTPException(422,"قیمت قبل از تخفیف باید بیشتر از قیمت فعلی باشد")
    if "pricing_group" in payload:
        part.pricing_group=str(payload["pricing_group"] or "").strip()[:120]
    part.price_mode="FIXED" if mode=="DISCOUNT" else mode
    part.price_on_request=(mode=="CALL")
    # A direct product edit is itself a pricing policy update. Its timestamp
    # competes with category/group/store policies, so the latest saved change wins.
    row=await db.scalar(select(PricingPolicy).where(
        PricingPolicy.scope_type=="PART",PricingPolicy.scope_value==str(part.id)
    ))
    if row is None:
        row=PricingPolicy(scope_type="PART",scope_value=str(part.id))
        db.add(row)
    row.price_mode=mode
    row.price=part.price if mode=="FIXED" else None
    row.discount_type=str(payload.get("discount_type","PERCENT")).upper()
    row.discount_value=payload.get("discount_value") if mode=="DISCOUNT" else None
    row.is_active=True
    row.updated_at=await _next_policy_timestamp(db)
    await db.commit()
    return {"success":True,"policy_id":row.id,"price_mode":mode,"price":float(part.price or 0),"updated_at":row.updated_at.isoformat()}
