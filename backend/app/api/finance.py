from datetime import datetime
from decimal import Decimal
from fastapi import APIRouter, Depends
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..models import PaymentTransaction, MarketplaceLedger, MarketplacePayout, MarketplaceStore, Order
from ..core.deps import require_roles

router = APIRouter(prefix="/admin/finance", tags=["Admin Finance"])


def amount(value):
    return float(value or 0)


@router.get("/overview")
async def finance_overview(
    user=Depends(require_roles("ADMIN", "SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    payment_rows = (await db.execute(
        select(PaymentTransaction.status, func.count(PaymentTransaction.id), func.coalesce(func.sum(PaymentTransaction.amount), 0))
        .group_by(PaymentTransaction.status)
    )).all()
    ledger_rows = (await db.execute(
        select(MarketplaceLedger.status, func.count(MarketplaceLedger.id),
               func.coalesce(func.sum(MarketplaceLedger.gross_amount), 0),
               func.coalesce(func.sum(MarketplaceLedger.commission_amount), 0),
               func.coalesce(func.sum(MarketplaceLedger.net_amount), 0))
        .group_by(MarketplaceLedger.status)
    )).all()
    payout_rows = (await db.execute(
        select(MarketplacePayout.status, func.count(MarketplacePayout.id),
               func.coalesce(func.sum(MarketplacePayout.amount), 0))
        .group_by(MarketplacePayout.status)
    )).all()
    payments = (await db.scalars(
        select(PaymentTransaction).order_by(PaymentTransaction.id.desc()).limit(20)
    )).all()
    ledger = (await db.scalars(
        select(MarketplaceLedger).order_by(MarketplaceLedger.id.desc()).limit(20)
    )).all()
    payouts = (await db.scalars(
        select(MarketplacePayout).order_by(MarketplacePayout.id.desc()).limit(20)
    )).all()
    stores = (await db.scalars(
        select(MarketplaceStore).order_by(MarketplaceStore.id.desc()).limit(100)
    )).all()
    orders_total = await db.scalar(select(func.count(Order.id))) or 0
    return {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "currency": "IRR",
        "orders_total": int(orders_total),
        "payment_summary": [
            {"status": str(status or "UNKNOWN"), "count": int(count), "amount": amount(total)}
            for status, count, total in payment_rows
        ],
        "ledger_summary": [
            {"status": str(status or "UNKNOWN"), "count": int(count), "gross": amount(gross),
             "commission": amount(commission), "net": amount(net)}
            for status, count, gross, commission, net in ledger_rows
        ],
        "payout_summary": [
            {"status": str(status or "UNKNOWN"), "count": int(count), "amount": amount(total)}
            for status, count, total in payout_rows
        ],
        "payments": [
            {"id": x.id, "order_id": x.order_id, "user_id": x.user_id, "gateway": x.gateway,
             "amount": amount(x.amount), "status": x.status, "ref_id": x.ref_id,
             "created_at": x.created_at.isoformat() if x.created_at else None,
             "verified_at": x.verified_at.isoformat() if x.verified_at else None}
            for x in payments
        ],
        "ledger": [
            {"id": x.id, "store_id": x.store_id, "order_id": x.order_id, "order_item_id": x.order_item_id,
             "entry_type": x.entry_type, "gross": amount(x.gross_amount),
             "commission": amount(x.commission_amount), "net": amount(x.net_amount),
             "status": x.status, "created_at": x.created_at.isoformat() if x.created_at else None}
            for x in ledger
        ],
        "payouts": [
            {"id": x.id, "store_id": x.store_id, "amount": amount(x.amount), "status": x.status,
             "reference": x.reference, "requested_at": x.requested_at.isoformat() if x.requested_at else None,
             "processed_at": x.processed_at.isoformat() if x.processed_at else None}
            for x in payouts
        ],
        "partners": [
            {"store_id": x.id, "owner_user_id": x.owner_user_id, "name": x.name, "status": x.status,
             "plan_code": x.plan_code, "commission_rate": amount(x.commission_rate),
             "payout_name": x.payout_name, "payout_iban_masked": ("••••" + x.payout_iban[-4:]) if x.payout_iban else ""}
            for x in stores
        ],
        "capabilities": {
            "legacy_marketplace_ledger": True,
            "double_entry_ledger": False,
            "automated_multi_party_payout": False,
            "gateway_split_settlement": False,
            "commission_contract_engine": False
        }
    }


@router.get("/transactions")
async def finance_transactions(
    user=Depends(require_roles("ADMIN", "SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
    limit: int = 100,
    offset: int = 0,
):
    rows = (await db.scalars(
        select(PaymentTransaction).order_by(PaymentTransaction.id.desc())
        .offset(max(0, offset)).limit(min(max(limit, 1), 250))
    )).all()
    return [{"id": x.id, "order_id": x.order_id, "user_id": x.user_id, "gateway": x.gateway,
             "amount": amount(x.amount), "status": x.status, "ref_id": x.ref_id,
             "created_at": x.created_at.isoformat() if x.created_at else None,
             "verified_at": x.verified_at.isoformat() if x.verified_at else None} for x in rows]
