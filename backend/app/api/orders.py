from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import os
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import get_db
from ..models import Order, OrderItem, Part, SupplierInventory, User, PaymentTransaction, StoreCoupon, OrderTrackingEvent
from ..core.deps import current_user
from ..integrations import zarinpal_merchant, send_sms
from ..cart import cart_available

router=APIRouter(prefix='/orders',tags=['Orders'])
CENT=Decimal('0.01')

def dec(value):
    return Decimal(str(value or 0)).quantize(CENT,rounding=ROUND_HALF_UP)

@router.get('/payment/config')
async def payment_config(db:AsyncSession=Depends(get_db)):
    return {'zarinpal_configured':bool(await zarinpal_merchant(db)),'cash_on_delivery':True}

def order_out(o,items=None):
    result={'id':o.id,'user_id':o.user_id,'total':float(o.total or 0),'subtotal':float(o.subtotal or 0),'discount':float(o.discount or 0),'shipping_cost':float(o.shipping_cost or 0),'status':o.status,'payment_status':o.payment_status,'shipping_name':o.shipping_name,'shipping_phone':o.shipping_phone,'shipping_city':o.shipping_city,'shipping_address':o.shipping_address,'shipping_postal_code':o.shipping_postal_code,'shipping_method':o.shipping_method,'shipping_carrier':o.shipping_carrier,'tracking_code':o.tracking_code,'customer_note':o.customer_note,'coupon_code':o.coupon_code,'created_at':o.created_at.isoformat() if o.created_at else None}
    if items is not None: result['items']=items
    return result

@router.post('')
async def create_order(data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    raw_items=data.get('items') or []
    if not isinstance(raw_items,list) or not raw_items or len(raw_items)>50:
        raise HTTPException(422,'سبد خرید خالی یا نامعتبر است')
    name=str(data.get('shipping_name') or user.full_name or '').strip()[:120]
    phone=str(data.get('shipping_phone') or user.phone or '').strip()[:24]
    city=str(data.get('shipping_city') or user.city or '').strip()[:100]
    address=str(data.get('shipping_address') or user.address or '').strip()[:2000]
    postal=str(data.get('shipping_postal_code') or user.postal_code or '').strip()[:20]
    if not name or not phone or not city or not address:
        raise HTTPException(422,'نام، تلفن، شهر و نشانی کامل برای ارسال الزامی است')
    quantities={}
    for entry in raw_items:
        try: part_id=int(entry.get('part_id')); qty=int(entry.get('quantity'))
        except (TypeError,ValueError,AttributeError): raise HTTPException(422,'اقلام سبد خرید معتبر نیستند')
        if qty<1: raise HTTPException(422,'تعداد کالا باید حداقل یک باشد')
        quantities[part_id]=quantities.get(part_id,0)+qty
        if quantities[part_id]>1000: raise HTTPException(422,'تعداد هر کالا نمی‌تواند بیشتر از ۱۰۰۰ باشد')
    subtotal=Decimal('0.00'); lines=[]
    from .pricing import resolve_part_pricing
    for part_id,qty in quantities.items():
        part=await db.scalar(select(Part).where(Part.id==part_id,Part.active.is_(True)).with_for_update())
        if not part: raise HTTPException(404,'یکی از کالاهای سبد دیگر موجود نیست')
        if not cart_available(part):
            raise HTTPException(409,part.cart_disabled_reason or f'خرید آنلاین {part.name} فعلاً غیرفعال است')
        pricing=await resolve_part_pricing(db,part)
        wholesale_min=max(1,int(part.wholesale_min_qty or 1))
        if part.sales_mode=='WHOLESALE_ONLY' and qty<wholesale_min:
            raise HTTPException(409,f'حداقل تعداد سفارش عمده برای {part.name}، {wholesale_min} عدد است')
        wholesale_order=(part.sales_mode=='WHOLESALE_ONLY' or (part.sales_mode=='BOTH' and part.wholesale_price is not None and qty>=wholesale_min))
        if part.sales_mode=='WHOLESALE_ONLY' and part.wholesale_price is None:
            raise HTTPException(409,f'قیمت عمده {part.name} هنوز تعیین نشده است')
        if wholesale_order:
            wholesale_amount=dec(part.wholesale_price)
            if wholesale_amount<=0: raise HTTPException(409,f'قیمت عمده {part.name} معتبر نیست')
            if int(part.stock or 0)>=qty:
                part.stock=int(part.stock or 0)-qty
            else:
                offer=await db.scalar(select(SupplierInventory).where(SupplierInventory.part_id==part_id,SupplierInventory.stock>=qty,SupplierInventory.unit_price>0).order_by(SupplierInventory.unit_price.asc(),SupplierInventory.id.asc()).with_for_update())
                if not offer: raise HTTPException(409,f'موجودی {part.name} کافی نیست')
                offer.stock=int(offer.stock)-qty
            lines.append((part,qty,wholesale_amount))
            subtotal+=wholesale_amount*qty
            continue
        if part.sales_mode=='RETAIL_ONLY' and part.wholesale_price is not None:
            pass
        if pricing['price_mode'] in {'CALL','UNANNOUNCED'} and dec(pricing['price'])<=0 and dec(part.wholesale_price)<=0:
            available_offer=await db.scalar(select(SupplierInventory.id).where(SupplierInventory.part_id==part_id,SupplierInventory.stock>=qty,SupplierInventory.unit_price>0).order_by(SupplierInventory.unit_price.asc(),SupplierInventory.id.asc()).limit(1))
            if not available_offer:
                message='برای خرید '+part.name+' ابتدا باید قیمت دریافت شود' if pricing['price_mode']=='CALL' else 'قیمت '+part.name+' هنوز اعلام نشده است'
                raise HTTPException(409,message)
        # An explicit site policy takes precedence over supplier inventory quotes.
        if pricing['policy_applied']:
            price=dec(pricing['price'])
            if price<=0: raise HTTPException(409,f'قیمت {part.name} برای خرید آنلاین معتبر نیست')
            if int(part.stock or 0)>=qty:
                part.stock=int(part.stock or 0)-qty
            else:
                offer=await db.scalar(select(SupplierInventory).where(SupplierInventory.part_id==part_id,SupplierInventory.stock>=qty,SupplierInventory.unit_price>0).order_by(SupplierInventory.unit_price.asc(),SupplierInventory.id.asc()).with_for_update())
                if not offer: raise HTTPException(409,f'موجودی {part.name} کافی نیست')
                offer.stock=int(offer.stock)-qty
            lines.append((part,qty,price))
        else:
            offer=await db.scalar(select(SupplierInventory).where(SupplierInventory.part_id==part_id,SupplierInventory.stock>=qty,SupplierInventory.unit_price>0).order_by(SupplierInventory.unit_price.asc(),SupplierInventory.id.asc()).with_for_update())
            if offer:
                price=dec(offer.unit_price)
                offer.stock=int(offer.stock)-qty
                lines.append((part,qty,price))
            else:
                if int(part.stock or 0)<qty: raise HTTPException(409,f'موجودی {part.name} کافی نیست')
                price=dec(pricing['price'])
                if price<=0: raise HTTPException(409,f'قیمت {part.name} برای خرید آنلاین معتبر نیست')
                part.stock=int(part.stock or 0)-qty
                lines.append((part,qty,price))
        subtotal+=price*qty
    discount=Decimal('0.00'); coupon_code=str(data.get('coupon_code') or '').strip().upper()[:40]
    coupon=None
    if coupon_code:
        coupon=await db.scalar(select(StoreCoupon).where(StoreCoupon.code==coupon_code,StoreCoupon.is_active.is_(True)).with_for_update())
        if not coupon: raise HTTPException(422,'کد تخفیف معتبر نیست')
        if coupon.expires_at and coupon.expires_at<datetime.utcnow(): raise HTTPException(422,'مهلت استفاده از کد تخفیف به پایان رسیده است')
        if coupon.max_uses>0 and coupon.used_count>=coupon.max_uses: raise HTTPException(422,'ظرفیت استفاده از کد تخفیف تکمیل شده است')
        if subtotal<dec(coupon.min_order_total): raise HTTPException(422,'حداقل مبلغ سفارش برای این کد تخفیف رعایت نشده است')
        if coupon.discount_type=='PERCENT': discount=(subtotal*dec(coupon.discount_value)/Decimal('100')).quantize(CENT,rounding=ROUND_HALF_UP)
        else: discount=dec(coupon.discount_value)
        discount=min(discount,subtotal)
    shipping=Decimal('0.00')
    total=max(Decimal('0.00'),subtotal-discount+shipping)
    shipping_method=str(data.get('shipping_method') or 'STANDARD').upper()
    if shipping_method not in {'STANDARD','EXPRESS','PICKUP'}: raise HTTPException(422,'روش ارسال معتبر نیست')
    o=Order(user_id=user.id,total=total,subtotal=subtotal,discount=discount,shipping_cost=shipping,status='PENDING',payment_status='UNPAID',shipping_name=name,shipping_phone=phone,shipping_city=city,shipping_address=address,shipping_postal_code=postal,shipping_method=shipping_method,customer_note=str(data.get('customer_note') or '')[:2000],coupon_code=coupon_code)
    db.add(o);await db.flush()
    for part,qty,price in lines:
        db.add(OrderItem(order_id=o.id,part_id=part.id,quantity=qty,unit_price=price,product_name=part.name,product_oem=part.oem))
    if coupon: coupon.used_count+=1
    db.add(OrderTrackingEvent(order_id=o.id,status='PENDING',title='سفارش ثبت شد',description='سفارش با موفقیت در استاتور ثبت شد.'))
    await db.commit();await db.refresh(o)
    try: await send_sms(db,phone,f'سفارش شما در استاتور ثبت شد. شماره سفارش: {o.id}')
    except Exception: pass
    return order_out(o,[{'part_id':p.id,'name':p.name,'oem':p.oem,'quantity':q,'unit_price':float(price),'line_total':float(price*q)} for p,q,price in lines])

@router.get('/mine')
async def mine(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(Order).where(Order.user_id==user.id).order_by(Order.id.desc()))).all()
    result=[]
    for o in rows:
        items=(await db.scalars(select(OrderItem).where(OrderItem.order_id==o.id))).all()
        result.append(order_out(o,[{'part_id':i.part_id,'name':i.product_name,'oem':i.product_oem,'quantity':i.quantity,'unit_price':float(i.unit_price or 0)} for i in items]))
    return result

@router.get('/{order_id}/tracking')
async def tracking(order_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    order=await db.get(Order,order_id)
    if not order or (order.user_id!=user.id and user.role not in {'ADMIN','SUPER_ADMIN','STAFF'}): raise HTTPException(404,'سفارش پیدا نشد')
    rows=(await db.scalars(select(OrderTrackingEvent).where(OrderTrackingEvent.order_id==order_id).order_by(OrderTrackingEvent.id))).all()
    return [{'id':x.id,'status':x.status,'title':x.title,'description':x.description,'carrier':x.carrier,'tracking_code':x.tracking_code,'created_at':x.created_at.isoformat() if x.created_at else None} for x in rows]

@router.post('/{order_id}/pay')
async def start_payment(order_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    order=await db.get(Order,order_id)
    if not order or order.user_id!=user.id: raise HTTPException(404,'سفارش پیدا نشد')
    if order.payment_status=='PAID': return {'paid':True,'order_id':order.id}
    merchant=await zarinpal_merchant(db)
    if not merchant: raise HTTPException(503,'درگاه زرین‌پال هنوز در تنظیمات امن سرور فعال نشده است؛ متغیر ZARINPAL_MERCHANT_ID باید تنظیم شود.')
    base=os.getenv('PUBLIC_BASE_URL','https://parts.mobinatec.ir').rstrip('/')
    callback=base+'/api/v1/orders/payment/callback'
    amount_rial=int(dec(order.total)*10)
    if amount_rial<1000: raise HTTPException(422,'مبلغ سفارش برای پرداخت آنلاین معتبر نیست')
    payload={'merchant_id':merchant,'amount':amount_rial,'currency':'IRR','description':f'پرداخت سفارش استاتور شماره {order.id}','callback_url':callback,'metadata':{'mobile':user.phone,'email':user.email or ''}}
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response=await client.post('https://payment.zarinpal.com/pg/v4/payment/request.json',json=payload)
            response.raise_for_status();body=response.json()
    except Exception: raise HTTPException(502,'ارتباط با درگاه پرداخت برقرار نشد؛ دوباره تلاش کنید')
    data_block=body.get('data') or {}
    if int(data_block.get('code') or 0)!=100 or not data_block.get('authority'):
        errors=body.get('errors') or {}
        raise HTTPException(502,'درگاه درخواست پرداخت را نپذیرفت: '+str(errors.get('message') or data_block.get('message') or 'خطای نامشخص'))
    authority=str(data_block['authority'])
    tx=PaymentTransaction(order_id=order.id,user_id=user.id,gateway='ZARINPAL',authority=authority,amount=order.total,status='PENDING',message='درخواست پرداخت ایجاد شد')
    order.payment_status='PENDING';db.add(tx);await db.commit()
    return {'order_id':order.id,'authority':authority,'payment_url':'https://www.zarinpal.com/pg/StartPay/'+authority}

@router.get('/payment/callback')
async def payment_callback(Authority:str='',Status:str='',db:AsyncSession=Depends(get_db)):
    tx=await db.scalar(select(PaymentTransaction).where(PaymentTransaction.authority==Authority))
    base=os.getenv('PUBLIC_BASE_URL','https://parts.mobinatec.ir').rstrip('/')
    if not tx: return RedirectResponse(base+'/#/payment-result?status=notfound')
    order=await db.get(Order,tx.order_id)
    if tx.status=='PAID': return RedirectResponse(base+f'/#/payment-result?status=success&order_id={order.id}')
    if Status.upper()!='OK':
        tx.status='CANCELLED';tx.message='پرداخت توسط کاربر لغو شد'
        if order.payment_status!='PAID': order.payment_status='FAILED'
        await db.commit()
        return RedirectResponse(base+f'/#/payment-result?status=cancelled&order_id={order.id}')
    merchant=os.getenv('ZARINPAL_MERCHANT_ID','').strip()
    if not merchant: return RedirectResponse(base+f'/#/payment-result?status=configuration_error&order_id={order.id}')
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response=await client.post('https://payment.zarinpal.com/pg/v4/payment/verify.json',json={'merchant_id':merchant,'amount':int(dec(tx.amount)*10),'authority':Authority})
            response.raise_for_status();body=response.json()
        block=body.get('data') or {};code=int(block.get('code') or 0)
    except Exception:
        tx.message='خطا در ارتباط با سرویس تأیید تراکنش'
        await db.commit()
        return RedirectResponse(base+f'/#/payment-result?status=verify_error&order_id={order.id}')
    if code in (100,101):
        tx.status='PAID';tx.ref_id=str(block.get('ref_id') or '');tx.message='پرداخت با موفقیت تأیید شد';tx.verified_at=datetime.utcnow()
        order.payment_status='PAID';order.status='CONFIRMED'
        db.add(OrderTrackingEvent(order_id=order.id,status='CONFIRMED',title='پرداخت تأیید شد',description='پرداخت سفارش با موفقیت از درگاه زرین‌پال تأیید شد.'))
        await db.commit()
        try: await send_sms(db,order.shipping_phone or '',f'پرداخت سفارش {order.id} در استاتور با موفقیت تأیید شد.')
        except Exception: pass
        return RedirectResponse(base+f'/#/payment-result?status=success&order_id={order.id}')
    tx.status='FAILED';tx.message=str((body.get('errors') or {}).get('message') or block.get('message') or 'تراکنش تأیید نشد')
    order.payment_status='FAILED';await db.commit()
    return RedirectResponse(base+f'/#/payment-result?status=failed&order_id={order.id}')
