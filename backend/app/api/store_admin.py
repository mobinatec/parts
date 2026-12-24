from datetime import datetime, timezone
import uuid
import os
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import get_db
from ..models import Order, OrderItem, User, Part, PaymentTransaction, StoreCoupon, OrderTrackingEvent, MarketplaceLedger, MarketplaceOffer
from ..core.deps import require_roles
from ..integrations import zarinpal_merchant, send_sms_event

router=APIRouter(prefix='/admin/store',tags=['Store administration'])
admin=Depends(require_roles('ADMIN','SUPER_ADMIN'))

def money(v): return float(v or 0)

def parse_expiry(value):
    if not value: return None
    try: parsed=datetime.fromisoformat(str(value).replace('Z','+00:00'))
    except ValueError: raise HTTPException(422,'تاریخ انقضا معتبر نیست')
    return parsed.astimezone(timezone.utc).replace(tzinfo=None) if parsed.tzinfo else parsed

def order_summary(o,u,items=None):
    out={'id':o.id,'user_id':o.user_id,'user_name':u.full_name if u else '—','user_phone':u.phone if u else '', 'total':money(o.total),'subtotal':money(o.subtotal),'discount':money(o.discount),'shipping_cost':money(o.shipping_cost),'status':o.status,'payment_status':o.payment_status,'shipping_name':o.shipping_name,'shipping_phone':o.shipping_phone,'shipping_city':o.shipping_city,'shipping_address':o.shipping_address,'shipping_postal_code':o.shipping_postal_code,'shipping_method':o.shipping_method,'shipping_carrier':o.shipping_carrier,'tracking_code':o.tracking_code,'coupon_code':o.coupon_code,'customer_note':o.customer_note,'created_at':o.created_at.isoformat() if o.created_at else None}
    if items is not None: out['items']=items
    return out

@router.get('/overview')
async def overview(user=admin,db:AsyncSession=Depends(get_db)):
    total_orders=await db.scalar(select(func.count(Order.id))) or 0
    paid_orders=await db.scalar(select(func.count(Order.id)).where(Order.payment_status=='PAID')) or 0
    pending_orders=await db.scalar(select(func.count(Order.id)).where(Order.status.in_(['PENDING','CONFIRMED','PROCESSING']))) or 0
    paid_revenue=await db.scalar(select(func.coalesce(func.sum(Order.total),0)).where(Order.payment_status=='PAID')) or 0
    pending_value=await db.scalar(select(func.coalesce(func.sum(Order.total),0)).where(Order.payment_status.in_(['UNPAID','PENDING']))) or 0
    products=await db.scalar(select(func.count(Part.id)).where(Part.active.is_(True))) or 0
    stock_value=await db.scalar(select(func.coalesce(func.sum(Part.price*Part.stock),0)).where(Part.active.is_(True))) or 0
    payments_pending=await db.scalar(select(func.count(PaymentTransaction.id)).where(PaymentTransaction.status=='PENDING')) or 0
    return {'orders':total_orders,'paid_orders':paid_orders,'pending_orders':pending_orders,'paid_revenue':money(paid_revenue),'pending_value':money(pending_value),'products':products,'stock_value':money(stock_value),'payments_pending':payments_pending,'zarinpal_configured':bool(await zarinpal_merchant(db)),'gateway':'ZARINPAL'}

@router.get('/orders')
async def orders(user=admin,db:AsyncSession=Depends(get_db)):
    rows=(await db.execute(select(Order,User).join(User,User.id==Order.user_id).order_by(Order.id.desc()).limit(500))).all()
    return [order_summary(o,u) for o,u in rows]

@router.get('/orders/{order_id}')
async def order_detail(order_id:int,user=admin,db:AsyncSession=Depends(get_db)):
    o=await db.get(Order,order_id)
    if not o: raise HTTPException(404,'سفارش پیدا نشد')
    u=await db.get(User,o.user_id)
    items=(await db.scalars(select(OrderItem).where(OrderItem.order_id==o.id))).all()
    events=(await db.scalars(select(OrderTrackingEvent).where(OrderTrackingEvent.order_id==o.id).order_by(OrderTrackingEvent.id))).all()
    return {**order_summary(o,u,[{'id':i.id,'part_id':i.part_id,'name':i.product_name,'oem':i.product_oem,'quantity':i.quantity,'unit_price':money(i.unit_price),'line_total':money(i.unit_price)*i.quantity} for i in items]),'timeline':[{'id':e.id,'status':e.status,'title':e.title,'description':e.description,'carrier':e.carrier,'tracking_code':e.tracking_code,'created_at':e.created_at.isoformat() if e.created_at else None} for e in events]}

@router.put('/orders/{order_id}')
async def update_order(order_id:int,payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    o=await db.get(Order,order_id)
    if not o: raise HTTPException(404,'سفارش پیدا نشد')
    old_status=o.status
    if 'status' in payload:
        status=str(payload['status']).upper()
        if status not in {'PENDING','CONFIRMED','PROCESSING','PACKED','SHIPPED','DELIVERED','COMPLETED','CANCELLED'}: raise HTTPException(422,'وضعیت سفارش معتبر نیست')
        if status=='CANCELLED' and old_status!='CANCELLED':
            if o.payment_status=='PAID': raise HTTPException(409,'سفارش پرداخت‌شده را نمی‌توان بدون ثبت فرایند استرداد لغو کرد.')
            items=(await db.scalars(select(OrderItem).where(OrderItem.order_id==o.id))).all()
            for item in items:
                if item.marketplace_offer_id:
                    vendor_offer=await db.get(MarketplaceOffer,item.marketplace_offer_id)
                    if vendor_offer: vendor_offer.stock=int(vendor_offer.stock or 0)+int(item.quantity or 0)
                else:
                    part=await db.get(Part,item.part_id)
                    if part: part.stock=int(part.stock or 0)+int(item.quantity or 0)
            if o.coupon_code:
                coupon=await db.scalar(select(StoreCoupon).where(StoreCoupon.code==o.coupon_code))
                if coupon: coupon.used_count=max(0,coupon.used_count-1)
        o.status=status
    if status in {'DELIVERED','COMPLETED'} and o.payment_status=='PAID':
        ledger_rows=(await db.scalars(select(MarketplaceLedger).where(MarketplaceLedger.order_id==o.id,MarketplaceLedger.status=='ON_HOLD').with_for_update())).all()
        for entry in ledger_rows: entry.status='REVIEW'
    if 'shipping_carrier' in payload: o.shipping_carrier=str(payload['shipping_carrier'] or '')[:100]
    if 'tracking_code' in payload: o.tracking_code=str(payload['tracking_code'] or '')[:120]
    if 'shipping_method' in payload: o.shipping_method=str(payload['shipping_method'] or '')[:40]
    if 'payment_status' in payload:
        payment=str(payload['payment_status']).upper()
        if payment not in {'UNPAID','PENDING','PAID','FAILED','REFUNDED'}: raise HTTPException(422,'وضعیت پرداخت معتبر نیست')
        if o.payment_status=='PAID' and payment!='PAID':
            raise HTTPException(409,'تراکنش پرداخت‌شده را نمی‌توان بدون فرایند رسمی استرداد تغییر داد.')
        if payment=='REFUNDED' and payment!=o.payment_status:
            raise HTTPException(409,'ثبت استرداد فقط پس از تأیید بازگشت وجه در درگاه مجاز است.')
        if payment=='PAID' and payment!=o.payment_status:
            raise HTTPException(409,'برای ثبت پرداخت از عملیات تطبیق وجه یا تأیید تراکنش درگاه استفاده کنید.')
        o.payment_status=payment
    if o.status!=old_status or any(k in payload for k in ('shipping_carrier','tracking_code')):
        title={'PENDING':'در انتظار بررسی','CONFIRMED':'سفارش تأیید شد','PROCESSING':'در حال آماده‌سازی','PACKED':'بسته‌بندی شد','SHIPPED':'تحویل به حامل ارسال','DELIVERED':'تحویل مشتری شد','COMPLETED':'سفارش تکمیل شد','CANCELLED':'سفارش لغو شد'}.get(o.status,'به‌روزرسانی سفارش')
        db.add(OrderTrackingEvent(order_id=o.id,status=o.status,title=title,description=str(payload.get('note') or '')[:1000],carrier=o.shipping_carrier,tracking_code=o.tracking_code))
    await db.commit()
    if o.status!=old_status and o.shipping_phone:
        try:
            event='order_ready' if o.status=='PACKED' else 'order_status'
            title={'PENDING':'در انتظار بررسی','CONFIRMED':'تأییدشده','PROCESSING':'در حال آماده‌سازی','PACKED':'آماده ارسال','SHIPPED':'ارسال‌شده','DELIVERED':'تحویل‌شده','COMPLETED':'تکمیل‌شده','CANCELLED':'لغوشده'}.get(o.status,o.status)
            await send_sms_event(db,o.shipping_phone,event,{'name':o.shipping_name or 'کاربر','order_id':o.id,'status':title},f'وضعیت سفارش {o.id} در استاتور به {title} تغییر کرد.')
        except Exception:
            pass
    return {'success':True,'id':o.id,'status':o.status,'payment_status':o.payment_status,'tracking_code':o.tracking_code}

@router.post('/orders/{order_id}/manual-payment')
async def confirm_manual_payment(order_id:int,payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    o=await db.get(Order,order_id)
    if not o: raise HTTPException(404,'سفارش پیدا نشد')
    if o.payment_status=='PAID': raise HTTPException(409,'این سفارش قبلاً تسویه شده است')
    if o.status=='CANCELLED': raise HTTPException(409,'سفارش لغوشده قابل تسویه نیست')
    method=str(payload.get('method') or '').upper()
    if method not in {'CASH_ON_DELIVERY','BANK_TRANSFER'}: raise HTTPException(422,'روش دریافت وجه معتبر نیست')
    reference=str(payload.get('reference') or '').strip()[:100]
    if method=='BANK_TRANSFER' and not reference: raise HTTPException(422,'شماره پیگیری یا مرجع واریز الزامی است')
    note=str(payload.get('note') or '')[:1000]
    tx=PaymentTransaction(order_id=o.id,user_id=o.user_id,gateway=method,authority='MANUAL-'+uuid.uuid4().hex,ref_id=reference,amount=o.total,status='PAID',message=note or ('وصول وجه هنگام تحویل' if method=='CASH_ON_DELIVERY' else 'واریز بانکی توسط مدیر تطبیق شد'),verified_at=datetime.utcnow())
    o.payment_status='PAID'
    if o.status in {'DELIVERED','COMPLETED'}:
        ledger_rows=(await db.scalars(select(MarketplaceLedger).where(MarketplaceLedger.order_id==o.id,MarketplaceLedger.status=='ON_HOLD').with_for_update())).all()
        for entry in ledger_rows: entry.status='REVIEW'
    if o.status=='PENDING': o.status='CONFIRMED'
    db.add(tx)
    db.add(OrderTrackingEvent(order_id=o.id,status=o.status,title='وصول وجه تأیید شد',description=tx.message))
    await db.commit()
    try:
        await send_sms_event(db,o.shipping_phone or '', 'payment_confirmed',{'name':o.shipping_name or 'کاربر','order_id':o.id,'amount':int(money(o.total))},f'پرداخت سفارش {o.id} در استاتور تأیید شد.')
    except Exception:
        pass
    return {'success':True,'order_id':o.id,'payment_status':o.payment_status,'transaction_id':tx.id}

@router.get('/payments')
async def payments(user=admin,db:AsyncSession=Depends(get_db)):
    rows=(await db.execute(select(PaymentTransaction,Order,User).join(Order,Order.id==PaymentTransaction.order_id).join(User,User.id==PaymentTransaction.user_id).order_by(PaymentTransaction.id.desc()).limit(500))).all()
    return [{'id':t.id,'order_id':o.id,'customer':u.full_name,'phone':u.phone,'gateway':t.gateway,'authority':t.authority,'ref_id':t.ref_id,'amount':money(t.amount),'status':t.status,'message':t.message,'created_at':t.created_at.isoformat() if t.created_at else None,'verified_at':t.verified_at.isoformat() if t.verified_at else None} for t,o,u in rows]

@router.get('/coupons')
async def coupons(user=admin,db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(StoreCoupon).order_by(StoreCoupon.id.desc()))).all()
    return [{'id':x.id,'code':x.code,'discount_type':x.discount_type,'discount_value':money(x.discount_value),'min_order_total':money(x.min_order_total),'max_uses':x.max_uses,'used_count':x.used_count,'is_active':x.is_active,'expires_at':x.expires_at.isoformat() if x.expires_at else None} for x in rows]

@router.post('/coupons')
async def create_coupon(payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    code=str(payload.get('code') or '').strip().upper()
    if not code or len(code)<3: raise HTTPException(422,'کد تخفیف باید حداقل ۳ نویسه باشد')
    kind=str(payload.get('discount_type') or 'PERCENT').upper()
    if kind not in {'PERCENT','FIXED'}: raise HTTPException(422,'نوع تخفیف معتبر نیست')
    value=float(payload.get('discount_value') or 0)
    if value<=0 or (kind=='PERCENT' and value>100): raise HTTPException(422,'مقدار تخفیف معتبر نیست')
    expiry=parse_expiry(payload.get('expires_at'))
    minimum=float(payload.get('min_order_total') or 0)
    if minimum<0: raise HTTPException(422,'حداقل مبلغ سفارش نمی‌تواند منفی باشد')
    row=StoreCoupon(code=code,discount_type=kind,discount_value=value,min_order_total=minimum,max_uses=max(0,int(payload.get('max_uses') or 0)),is_active=bool(payload.get('is_active',True)),expires_at=expiry)
    db.add(row)
    try: await db.commit()
    except Exception: await db.rollback(); raise HTTPException(409,'این کد تخفیف قبلاً ثبت شده است')
    await db.refresh(row)
    return {'id':row.id,'code':row.code}

@router.put('/coupons/{coupon_id}')
async def update_coupon(coupon_id:int,payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    row=await db.get(StoreCoupon,coupon_id)
    if not row: raise HTTPException(404,'کد تخفیف پیدا نشد')
    for key in ('code','discount_type','discount_value','min_order_total','max_uses','is_active'):
        if key in payload: setattr(row,key,str(payload[key]).upper() if key in {'code','discount_type'} else payload[key])
    if 'expires_at' in payload:
        row.expires_at=parse_expiry(payload['expires_at'])
    if row.discount_type not in {'PERCENT','FIXED'} or float(row.discount_value)<=0 or (row.discount_type=='PERCENT' and float(row.discount_value)>100) or float(row.min_order_total)<0 or int(row.max_uses)<0: raise HTTPException(422,'تنظیم تخفیف معتبر نیست')
    try: await db.commit()
    except Exception: await db.rollback(); raise HTTPException(409,'کد تخفیف تکراری است')
    return {'success':True}

@router.delete('/coupons/{coupon_id}')
async def disable_coupon(coupon_id:int,user=admin,db:AsyncSession=Depends(get_db)):
    row=await db.get(StoreCoupon,coupon_id)
    if not row: raise HTTPException(404,'کد تخفیف پیدا نشد')
    row.is_active=False;await db.commit()
    return {'success':True,'disabled':True}
