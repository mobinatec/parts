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
