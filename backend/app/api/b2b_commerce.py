from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import get_db
from ..core.deps import current_user

router=APIRouter(prefix="/commerce/pricing",tags=["B2B commerce pricing"])
SEGMENTS={"CUSTOMER_RETAIL","REPAIR_PROFESSIONAL","SHOPKEEPER","SUPPLIER"}
CHANNELS={"STATOR_DIRECT","MARKETPLACE_STORE","SUPPLIER_DIRECT","WORKSHOP","RFQ"}
SELLERS={"STATOR","SUPPLIER","SHOPKEEPER","WORKSHOP"}
MODES={"RETAIL","WHOLESALE","CONTRACT","NEGOTIATED"}

def money(v):
    try: n=Decimal(str(v))
    except (InvalidOperation,TypeError,ValueError): raise HTTPException(422,"قیمت نامعتبر است")
    if not n.is_finite() or n<0 or n.quantize(Decimal("0.01"))!=n: raise HTTPException(422,"قیمت باید عدد مثبت با حداکثر دو رقم اعشار باشد")
    return n

def seller_scope(user,p):
    kind=str(p.get("seller_type") or "").upper(); sid=str(p.get("seller_id") or "")
    if kind not in SELLERS: raise HTTPException(422,"نوع فروشنده معتبر نیست")
    role=str(user.role).upper()
    if kind=="STATOR":
        if role not in {"ADMIN","SUPER_ADMIN"}: raise HTTPException(403,"مدیریت قیمت استاتور فقط در اختیار مدیر است")
        sid="platform"
    elif role not in {"ADMIN","SUPER_ADMIN"} and sid!=str(user.id):
        raise HTTPException(403,"امکان مدیریت قیمت فروشنده دیگر وجود ندارد")
    return kind,sid

@router.get("/rules")
async def list_rules(seller_type:str="",seller_id:str="",db:AsyncSession=Depends(get_db),user=Depends(current_user)):
    q="SELECT id,seller_type,seller_id,part_id,buyer_segment,buyer_org_id,channel,sale_mode,min_qty,max_qty,unit_price,currency,effective_from,effective_until,priority,active FROM commerce_price_rules WHERE active=TRUE"
    p={}
    if seller_type: q+=" AND seller_type=:kind";p["kind"]=seller_type.upper()
    if seller_id: q+=" AND seller_id=:sid";p["sid"]=seller_id
    if str(user.role).upper() not in {"ADMIN","SUPER_ADMIN"}: q+=" AND seller_id=:own";p["own"]=str(user.id)
    rows=(await db.execute(text(q+" ORDER BY priority DESC,id DESC"),p)).mappings().all()
    return {"rules":[dict(x) for x in rows]}

@router.post("/rules")
async def create_rule(payload:dict,db:AsyncSession=Depends(get_db),user=Depends(current_user)):
    kind,sid=seller_scope(user,payload)
    segment=str(payload.get("buyer_segment") or "").upper(); channel=str(payload.get("channel") or "").upper(); mode=str(payload.get("sale_mode") or "").upper()
    qty=int(payload.get("min_qty") or 1); max_qty=payload.get("max_qty")
    if segment not in SEGMENTS or channel not in CHANNELS or mode not in MODES: raise HTTPException(422,"بخش خریدار، کانال یا روش فروش معتبر نیست")
    if qty<1 or (max_qty is not None and int(max_qty)<qty): raise HTTPException(422,"بازه تعداد معتبر نیست")
    currency=str(payload.get("currency") or "IRR").upper()
    if currency not in {"IRR","IRT"}: raise HTTPException(422,"واحد پول باید ریال یا تومان باشد")
    start=datetime.fromisoformat(payload["effective_from"]) if payload.get("effective_from") else datetime.now(timezone.utc).replace(tzinfo=None)
    end=datetime.fromisoformat(payload["effective_until"]) if payload.get("effective_until") else None
    if end and end<=start: raise HTTPException(422,"پایان اعتبار باید بعد از شروع باشد")
    res=await db.execute(text("""INSERT INTO commerce_price_rules
    (seller_type,seller_id,part_id,buyer_segment,buyer_org_id,channel,sale_mode,min_qty,max_qty,unit_price,currency,effective_from,effective_until,priority,active,created_by)
    VALUES (:kind,:sid,:part,:segment,:org,:channel,:mode,:qty,:maxq,:price,:currency,:start,:end,:priority,TRUE,:actor) RETURNING id"""),
    {"kind":kind,"sid":sid,"part":int(payload["part_id"]),"segment":segment,"org":str(payload.get("buyer_org_id") or "").strip() or None,"channel":channel,"mode":mode,"qty":qty,"maxq":int(max_qty) if max_qty is not None else None,"price":money(payload.get("unit_price")),"currency":currency,"start":start,"end":end,"priority":int(payload.get("priority") or 100),"actor":user.id})
    rule_id=res.scalar_one(); await db.commit(); return {"success":True,"id":rule_id}

@router.get("/resolve/{part_id}")
async def resolve(part_id:int,buyer_segment:str,seller_type:str,seller_id:str,channel:str,quantity:int=1,buyer_org_id:str="",db:AsyncSession=Depends(get_db),user=Depends(current_user)):
    segment=buyer_segment.upper(); kind=seller_type.upper(); ch=channel.upper()
    if quantity<1 or segment not in SEGMENTS or kind not in SELLERS or ch not in CHANNELS: raise HTTPException(422,"مشخصات معامله معتبر نیست")
    now=datetime.utcnow()
    rows=(await db.execute(text("""SELECT id,unit_price,currency,sale_mode,min_qty,max_qty,buyer_org_id,priority FROM commerce_price_rules
    WHERE active=TRUE AND part_id=:part AND seller_type=:kind AND seller_id=:sid AND buyer_segment=:segment AND channel=:channel
    AND min_qty<=:qty AND (max_qty IS NULL OR max_qty>=:qty) AND effective_from<=:now AND (effective_until IS NULL OR effective_until>:now)
    AND (buyer_org_id IS NULL OR buyer_org_id=:org)
    ORDER BY (buyer_org_id IS NOT NULL) DESC,priority DESC,min_qty DESC,id DESC LIMIT 2"""),
    {"part":part_id,"kind":kind,"sid":seller_id,"segment":segment,"channel":ch,"qty":quantity,"now":now,"org":buyer_org_id or None})).mappings().all()
    if not rows: raise HTTPException(404,"برای این مسیر خرید قیمت معتبر تعریف نشده است؛ قیمت خرده‌فروشی جایگزین نمی‌شود")
    if len(rows)>1 and rows[0]["buyer_org_id"]==rows[1]["buyer_org_id"] and rows[0]["priority"]==rows[1]["priority"] and rows[0]["min_qty"]==rows[1]["min_qty"]: raise HTTPException(409,"قواعد قیمت‌گذاری هم‌اولویت هستند")
    r=rows[0]
    return {"part_id":part_id,"price_rule_id":r["id"],"unit_price":str(r["unit_price"]),"currency":r["currency"],"sale_mode":r["sale_mode"],"quantity":quantity,"buyer_segment":segment,"seller_type":kind,"seller_id":seller_id,"channel":ch}
