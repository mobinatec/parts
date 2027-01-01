from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.deps import current_user
from ..db import get_db
from ..commerce_pricing import PriceContext, PriceResolutionError, resolve_price_rule

router = APIRouter(prefix="/commerce", tags=["Multi-channel commerce"])

BUYER_ROLES = {"CUSTOMER", "SHOPKEEPER", "REPAIR_SHOP"}
CHANNELS = {"B2C", "B2B"}
SALE_MODES = {"RETAIL", "WHOLESALE"}


class PriceResolveIn(BaseModel):
    part_id: int = Field(gt=0)
    buyer_role: str = Field(default="CUSTOMER")
    buyer_organization_id: int | None = Field(default=None, gt=0)
    seller_organization_id: int | None = Field(default=None, gt=0)
    channel: str = "B2C"
    sale_mode: str = "RETAIL"
    quantity: int = Field(default=1, ge=1, le=100000)
    currency: str = Field(default="IRR", min_length=3, max_length=3)


@router.post("/pricing/resolve")
async def resolve_commerce_price(
    data: PriceResolveIn,
    user=Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    buyer_role = data.buyer_role.strip().upper()
    channel = data.channel.strip().upper()
    sale_mode = data.sale_mode.strip().upper()
    currency = data.currency.strip().upper()
    if buyer_role not in BUYER_ROLES:
        raise HTTPException(422, "نقش خریدار معتبر نیست")
    if channel not in CHANNELS or sale_mode not in SALE_MODES:
        raise HTTPException(422, "کانال یا نوع فروش معتبر نیست")
    if (channel == "B2C") != (buyer_role == "CUSTOMER"):
        raise HTTPException(422, "نقش خریدار با کانال معامله سازگار نیست")
    if buyer_role != "CUSTOMER":
        if not data.buyer_organization_id:
            raise HTTPException(422, "برای خرید حرفه‌ای، سازمان خریدار الزامی است")
        membership = await db.execute(text("""
            SELECT id FROM commerce_memberships
            WHERE user_id=:user_id AND organization_id=:org_id
              AND role=:role AND status='ACTIVE'
            LIMIT 1
        """), {"user_id": user.id, "org_id": data.buyer_organization_id, "role": buyer_role})
        if membership.first() is None:
            raise HTTPException(403, "عضویت فعال این کاربر برای نقش خریدار تأیید نشده است")
    if data.seller_organization_id is not None:
        seller = await db.execute(text("""
            SELECT id FROM commerce_organizations
            WHERE id=:org_id AND status='ACTIVE'
        """), {"org_id": data.seller_organization_id})
        if seller.first() is None:
            raise HTTPException(404, "سازمان فروشنده فعال نیست")

    rows = await db.execute(text("""
        SELECT r.id, r.price_list_id, l.version AS price_list_version,
               r.part_id, r.buyer_segment, r.buyer_organization_id,
               l.seller_organization_id, l.channel, l.sale_mode,
               r.min_quantity, r.max_quantity, r.unit_price_minor,
               r.priority, l.currency, r.is_active,
               l.effective_from, l.effective_to, r.contract_reference
        FROM commerce_price_rules r
        JOIN commerce_price_lists l ON l.id=r.price_list_id
        WHERE r.part_id=:part_id AND r.is_active=TRUE AND l.status='ACTIVE'
          AND (l.seller_organization_id IS NULL OR l.seller_organization_id=:seller_org)
          AND (l.channel='ANY' OR l.channel=:channel)
          AND (l.sale_mode='ANY' OR l.sale_mode=:sale_mode)
          AND l.currency=:currency
          AND (l.effective_from IS NULL OR l.effective_from<=:at)
          AND (l.effective_to IS NULL OR l.effective_to>:at)
    """), {
        "part_id": data.part_id,
        "seller_org": data.seller_organization_id,
        "channel": channel,
        "sale_mode": sale_mode,
        "currency": currency,
        "at": datetime.utcnow(),
    })
    rules = [dict(row) for row in rows.mappings().all()]
    context = PriceContext(
        part_id=data.part_id,
        buyer_segment=buyer_role,
        buyer_organization_id=data.buyer_organization_id,
        seller_organization_id=data.seller_organization_id,
        channel=channel,
        sale_mode=sale_mode,
        quantity=data.quantity,
        currency=currency,
    )
    try:
        result = resolve_price_rule(rules, context)
    except PriceResolutionError as exc:
        raise HTTPException(409, str(exc))
    return {
        "success": True,
        "buyer_role": buyer_role,
        "channel": channel,
        "sale_mode": sale_mode,
        "quantity": data.quantity,
        **result,
    }


# Admin controls for price lists and rules. These routes remain inside Stator;
# they do not depend on the separate ERP service.
from pydantic import ConfigDict
from datetime import datetime as _datetime
from typing import Literal
from ..core.deps import require_roles


class PriceListCreate(BaseModel):
    code: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=2, max_length=160)
    seller_organization_id: int | None = Field(default=None, gt=0)
    channel: Literal["ANY", "B2C", "B2B"] = "ANY"
    sale_mode: Literal["ANY", "RETAIL", "WHOLESALE"] = "ANY"
    currency: str = Field(default="IRR", min_length=3, max_length=3)
    effective_from: _datetime | None = None
    effective_to: _datetime | None = None


class PriceRuleCreate(BaseModel):
    part_id: int = Field(gt=0)
    buyer_segment: Literal["ANY", "CUSTOMER", "SHOPKEEPER", "REPAIR_SHOP"] = "ANY"
    buyer_organization_id: int | None = Field(default=None, gt=0)
    min_quantity: int = Field(default=1, ge=1, le=100000)
    max_quantity: int | None = Field(default=None, ge=1, le=100000)
    unit_price_minor: int = Field(ge=0)
    priority: int = Field(default=0, ge=-100000, le=100000)
    contract_reference: str = Field(default="", max_length=100)
    is_active: bool = True


@router.get("/admin/price-lists")
async def admin_price_lists(
    user=Depends(require_roles("ADMIN", "SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    rows = await db.execute(text("""
        SELECT l.id, l.code, l.name, l.seller_organization_id, o.display_name AS seller_name,
               l.channel, l.sale_mode, l.currency, l.version, l.status,
               l.effective_from, l.effective_to, l.created_at,
               COUNT(r.id)::int AS rule_count
        FROM commerce_price_lists l
        LEFT JOIN commerce_organizations o ON o.id=l.seller_organization_id
        LEFT JOIN commerce_price_rules r ON r.price_list_id=l.id
        GROUP BY l.id, o.display_name
        ORDER BY l.id DESC
    """))
    return [dict(x) for x in rows.mappings().all()]


@router.post("/admin/price-lists")
async def admin_create_price_list(
    data: PriceListCreate,
    user=Depends(require_roles("ADMIN", "SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    if data.effective_from and data.effective_to and data.effective_to <= data.effective_from:
        raise HTTPException(422, "پایان اعتبار باید بعد از شروع اعتبار باشد")
    if data.seller_organization_id:
        exists = await db.execute(text(
            "SELECT id FROM commerce_organizations WHERE id=:id AND status='ACTIVE'"
        ), {"id": data.seller_organization_id})
        if exists.first() is None:
            raise HTTPException(422, "سازمان فروشنده فعال پیدا نشد")
    try:
        row = await db.execute(text("""
            INSERT INTO commerce_price_lists
              (code,name,seller_organization_id,channel,sale_mode,currency,version,status,effective_from,effective_to)
            VALUES (:code,:name,:seller,:channel,:sale_mode,:currency,1,'DRAFT',:starts,:ends)
            RETURNING id,code,name,seller_organization_id,channel,sale_mode,currency,version,status,effective_from,effective_to
        """), {"code":data.code.strip().upper(),"name":data.name.strip(),
               "seller":data.seller_organization_id,"channel":data.channel,
               "sale_mode":data.sale_mode,"currency":data.currency.upper(),
               "starts":data.effective_from,"ends":data.effective_to})
        result = dict(row.mappings().one())
        await db.commit()
        return result
    except Exception as exc:
        await db.rollback()
        if "unique" in str(exc).lower():
            raise HTTPException(409, "کد این فهرست قیمت قبلاً استفاده شده است")
        raise


@router.get("/admin/price-lists/{list_id}/rules")
async def admin_price_rules(
    list_id: int,
    user=Depends(require_roles("ADMIN", "SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    exists = await db.execute(text("SELECT id FROM commerce_price_lists WHERE id=:id"), {"id":list_id})
    if exists.first() is None:
        raise HTTPException(404, "فهرست قیمت پیدا نشد")
    rows = await db.execute(text("""
        SELECT r.id,r.price_list_id,r.part_id,r.buyer_segment,r.buyer_organization_id,
               r.min_quantity,r.max_quantity,r.unit_price_minor,r.priority,
               r.contract_reference,r.is_active,r.created_at
        FROM commerce_price_rules r WHERE r.price_list_id=:id ORDER BY r.id DESC
    """), {"id":list_id})
    return [dict(x) for x in rows.mappings().all()]


@router.post("/admin/price-lists/{list_id}/rules")
async def admin_create_price_rule(
    list_id: int,
    data: PriceRuleCreate,
    user=Depends(require_roles("ADMIN", "SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    if data.max_quantity is not None and data.max_quantity < data.min_quantity:
        raise HTTPException(422, "حداکثر تعداد نمی‌تواند کمتر از حداقل تعداد باشد")
    price_list = await db.execute(text("SELECT id,status FROM commerce_price_lists WHERE id=:id FOR UPDATE"), {"id":list_id})
    if price_list.first() is None:
        raise HTTPException(404, "فهرست قیمت پیدا نشد")
    part = await db.execute(text("SELECT id FROM parts WHERE id=:id"), {"id":data.part_id})
    if part.first() is None:
        raise HTTPException(404, "قطعه انتخاب‌شده پیدا نشد")
    if data.buyer_organization_id:
        org = await db.execute(text("SELECT id FROM commerce_organizations WHERE id=:id AND status='ACTIVE'"), {"id":data.buyer_organization_id})
        if org.first() is None:
            raise HTTPException(422, "سازمان خریدار فعال پیدا نشد")
    row = await db.execute(text("""
        INSERT INTO commerce_price_rules
          (price_list_id,part_id,buyer_segment,buyer_organization_id,min_quantity,max_quantity,
           unit_price_minor,priority,contract_reference,is_active)
        VALUES (:list_id,:part_id,:segment,:buyer_org,:min_qty,:max_qty,:price,:priority,:contract,:active)
        RETURNING id,price_list_id,part_id,buyer_segment,buyer_organization_id,min_quantity,
                  max_quantity,unit_price_minor,priority,contract_reference,is_active,created_at
    """), {"list_id":list_id,"part_id":data.part_id,"segment":data.buyer_segment,
           "buyer_org":data.buyer_organization_id,"min_qty":data.min_quantity,
           "max_qty":data.max_quantity,"price":data.unit_price_minor,
           "priority":data.priority,"contract":data.contract_reference.strip(),"active":data.is_active})
    result = dict(row.mappings().one())
    await db.commit()
    return result


@router.patch("/admin/price-rules/{rule_id}")
async def admin_update_price_rule(
    rule_id: int,
    data: PriceRuleCreate,
    user=Depends(require_roles("ADMIN", "SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    if data.max_quantity is not None and data.max_quantity < data.min_quantity:
        raise HTTPException(422, "حداکثر تعداد نمی‌تواند کمتر از حداقل تعداد باشد")
    exists = await db.execute(text("SELECT id FROM parts WHERE id=:id"), {"id":data.part_id})
    if exists.first() is None:
        raise HTTPException(404, "قطعه انتخاب‌شده پیدا نشد")
    row = await db.execute(text("""
        UPDATE commerce_price_rules SET part_id=:part_id,buyer_segment=:segment,
          buyer_organization_id=:buyer_org,min_quantity=:min_qty,max_quantity=:max_qty,
          unit_price_minor=:price,priority=:priority,contract_reference=:contract,is_active=:active
        WHERE id=:id
        RETURNING id,price_list_id,part_id,buyer_segment,buyer_organization_id,min_quantity,
                  max_quantity,unit_price_minor,priority,contract_reference,is_active,created_at
    """), {"id":rule_id,"part_id":data.part_id,"segment":data.buyer_segment,
           "buyer_org":data.buyer_organization_id,"min_qty":data.min_quantity,
           "max_qty":data.max_quantity,"price":data.unit_price_minor,
           "priority":data.priority,"contract":data.contract_reference.strip(),"active":data.is_active})
    result = row.mappings().first()
    if result is None:
        raise HTTPException(404, "قاعده قیمت پیدا نشد")
    await db.commit()
    return dict(result)


@router.patch("/admin/price-lists/{list_id}/status")
async def admin_set_price_list_status(
    list_id: int,
    data: dict,
    user=Depends(require_roles("ADMIN", "SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    status = str(data.get("status") or "").upper()
    if status not in {"DRAFT", "ACTIVE", "ARCHIVED"}:
        raise HTTPException(422, "وضعیت فهرست قیمت معتبر نیست")
    if status == "ACTIVE":
        count = await db.scalar(text("SELECT COUNT(*) FROM commerce_price_rules WHERE price_list_id=:id AND is_active=TRUE"), {"id":list_id})
        if not count:
            raise HTTPException(409, "برای فعال‌سازی، دست‌کم یک قاعده فعال لازم است")
    result = await db.execute(text("""
        UPDATE commerce_price_lists SET status=:status,version=version+1
        WHERE id=:id RETURNING id,status,version
    """), {"id":list_id,"status":status})
    row = result.mappings().first()
    if row is None:
        raise HTTPException(404, "فهرست قیمت پیدا نشد")
    await db.commit()
    return dict(row)
