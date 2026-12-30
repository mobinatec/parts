from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import os
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import get_db
from ..models import Order, OrderItem, Part, SupplierInventory, User, PaymentTransaction, StoreCoupon, OrderTrackingEvent, MarketplaceOffer, MarketplaceStore, MarketplaceLedger, FinanceOutboxEvent
from ..core.deps import current_user
from ..integrations import zarinpal_merchant, send_sms_event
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
    erp_inventory_enabled = os.getenv('ERP_INVENTORY_RESERVATIONS_ENABLED', 'false').strip().lower() in {'1','true','yes','on'}
    erp_inventory_tenant = os.getenv('ERP_INVENTORY_TENANT_ID', '').strip()
    erp_inventory_warehouse = os.getenv('ERP_INVENTORY_WAREHOUSE_CODE', '').strip()
    erp_inventory_url = os.getenv('ERP_INVENTORY_INTEGRATION_URL', '').strip()
    erp_inventory_secret = os.getenv('STATOUR_FINANCE_INTEGRATION_SECRET', '').strip()
    if erp_inventory_enabled and not all((erp_inventory_tenant, erp_inventory_warehouse, erp_inventory_url, erp_inventory_secret)):
        raise HTTPException(503, 'اتصال رزرو موجودی ERP کامل پیکربندی نشده است؛ سفارش جدید موقتاً قابل ثبت نیست.')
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
        try:
            part_id=int(entry.get('part_id'));qty=int(entry.get('quantity'));offer_id=int(entry.get('offer_id')) if entry.get('offer_id') else None
        except (TypeError,ValueError,AttributeError): raise HTTPException(422,'اقلام سبد خرید معتبر نیستند')
        if qty<1: raise HTTPException(422,'تعداد کالا باید حداقل یک باشد')
        key=('offer',offer_id) if offer_id else ('part',part_id)
        quantities[key]=quantities.get(key,0)+qty
        if quantities[key]>1000: raise HTTPException(422,'تعداد هر کالا نمی‌تواند بیشتر از ۱۰۰۰ باشد')
    subtotal=Decimal('0.00');lines=[]
    from .pricing import resolve_part_pricing
    for (kind,key),qty in quantities.items():
        part_id=key if kind=='part' else None
        offer=None;store=None
        if kind=='offer':
            offer=await db.scalar(select(MarketplaceOffer).where(MarketplaceOffer.id==key,MarketplaceOffer.is_active.is_(True),MarketplaceOffer.stock>=qty,MarketplaceOffer.price>0).with_for_update())
            if not offer: raise HTTPException(409,'پیشنهاد فروش انتخاب‌شده دیگر موجود نیست')
            store=await db.scalar(select(MarketplaceStore).where(MarketplaceStore.id==offer.store_id,MarketplaceStore.status=='APPROVED'))
            if not store: raise HTTPException(409,'فروشگاه این پیشنهاد در حال حاضر فعال نیست')
            part_id=offer.part_id
        part=await db.scalar(select(Part).where(Part.id==part_id,Part.active.is_(True)).with_for_update())
        if not part: raise HTTPException(404,'یکی از کالاهای سبد دیگر موجود نیست')
        if offer:
            if erp_inventory_enabled:
                raise HTTPException(409, 'رزرو ERP فعلاً برای پیشنهادهای بازار فروشندگان فعال نشده است؛ از کالای اصلی استفاده کنید.')
            if not cart_available(part): raise HTTPException(409,part.cart_disabled_reason or f'خرید آنلاین {part.name} فعلاً غیرفعال است')
            price=dec(offer.price)
            if price<=0: raise HTTPException(409,'قیمت پیشنهاد فروش معتبر نیست')
            offer.stock=int(offer.stock)-qty
            gross=price*qty
            commission=(gross*dec(store.commission_rate)/Decimal('100')).quantize(CENT,rounding=ROUND_HALF_UP)
            seller_net=gross-commission
            lines.append((part,qty,price,offer,store,commission,seller_net))
            subtotal+=gross
            continue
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
            if not erp_inventory_enabled:
                if int(part.stock or 0)>=qty:
                    part.stock=int(part.stock or 0)-qty
                else:
                    offer_inventory=await db.scalar(select(SupplierInventory).where(SupplierInventory.part_id==part_id,SupplierInventory.stock>=qty,SupplierInventory.unit_price>0).order_by(SupplierInventory.unit_price.asc(),SupplierInventory.id.asc()).with_for_update())
                    if not offer_inventory: raise HTTPException(409,f'موجودی {part.name} کافی نیست')
                    offer_inventory.stock=int(offer_inventory.stock)-qty
            lines.append((part,qty,wholesale_amount,None,None,Decimal('0.00'),Decimal('0.00')))
            subtotal+=wholesale_amount*qty
            continue
        if part.sales_mode=='RETAIL_ONLY' and part.wholesale_price is not None:
            pass
        if pricing['price_mode'] in {'CALL','UNANNOUNCED'}:
            message='برای خرید '+part.name+' ابتدا باید قیمت دریافت شود' if pricing['price_mode']=='CALL' else 'قیمت '+part.name+' هنوز اعلام نشده است'
            raise HTTPException(409,message)
        if pricing['policy_applied']:
            price=dec(pricing['price'])
            if price<=0: raise HTTPException(409,f'قیمت {part.name} برای خرید آنلاین معتبر نیست')
            if not erp_inventory_enabled:
                if int(part.stock or 0)>=qty:
                    part.stock=int(part.stock or 0)-qty
                else:
                    offer_inventory=await db.scalar(select(SupplierInventory).where(SupplierInventory.part_id==part_id,SupplierInventory.stock>=qty,SupplierInventory.unit_price>0).order_by(SupplierInventory.unit_price.asc(),SupplierInventory.id.asc()).with_for_update())
                    if not offer_inventory: raise HTTPException(409,f'موجودی {part.name} کافی نیست')
                    offer_inventory.stock=int(offer_inventory.stock)-qty
            lines.append((part,qty,price,None,None,Decimal('0.00'),Decimal('0.00')))
        else:
            if erp_inventory_enabled:
                price=dec(pricing['price'])
                if price<=0: raise HTTPException(409,f'قیمت {part.name} برای خرید آنلاین معتبر نیست')
                lines.append((part,qty,price,None,None,Decimal('0.00'),Decimal('0.00')))
            else:
                offer_inventory=await db.scalar(select(SupplierInventory).where(SupplierInventory.part_id==part_id,SupplierInventory.stock>=qty,SupplierInventory.unit_price>0).order_by(SupplierInventory.unit_price.asc(),SupplierInventory.id.asc()).with_for_update())
                if offer_inventory:
                    price=dec(offer_inventory.unit_price)
                    offer_inventory.stock=int(offer_inventory.stock)-qty
                    lines.append((part,qty,price,None,None,Decimal('0.00'),Decimal('0.00')))
                else:
                    if int(part.stock or 0)<qty: raise HTTPException(409,f'موجودی {part.name} کافی نیست')
                    price=dec(pricing['price'])
                    if price<=0: raise HTTPException(409,f'قیمت {part.name} برای خرید آنلاین معتبر نیست')
                    part.stock=int(part.stock or 0)-qty
                    lines.append((part,qty,price,None,None,Decimal('0.00'),Decimal('0.00')))
        subtotal+=price*qty
    discount=Decimal('0.00'); coupon_code=str(data.get('coupon_code') or '').strip().upper()[:40]
    if coupon_code and any(line[3] is not None for line in lines):
        raise HTTPException(409,'کد تخفیف عمومی فعلاً برای سفارش‌های بازار فروشندگان قابل استفاده نیست؛ برای حفظ سهم قطعی فروشنده، تخفیف فروشنده باید جداگانه تعریف شود.')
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
    for part,qty,price,market_offer,market_store,commission,seller_net in lines:
        item=OrderItem(order_id=o.id,part_id=part.id,quantity=qty,unit_price=price,product_name=part.name,product_oem=part.oem,seller_store_id=market_store.id if market_store else None,marketplace_offer_id=market_offer.id if market_offer else None,platform_commission=commission,seller_net=seller_net)
        db.add(item);await db.flush()
        if erp_inventory_enabled:
            reservation_event_id=f'parts-reserve-{o.id}-{item.id}'
            reservation_payload={
                'tenant_id':erp_inventory_tenant,
                'event_id':reservation_event_id,
                'order_id':str(o.id),
                'order_line_id':str(item.id),
                'sku':str(part.oem or '').strip(),
                'quantity':str(qty),
                'warehouse_code':erp_inventory_warehouse,
            }
            if not reservation_payload['sku']:
                raise HTTPException(409, f'کد SKU کالای {part.name} برای رزرو در ERP ثبت نشده است.')
            db.add(FinanceOutboxEvent(
                event_id=reservation_event_id,
                event_type='inventory.reservation.requested',
                tenant_id=erp_inventory_tenant,
                payload=reservation_payload,
                status='PENDING',
            ))
        if market_store:
            db.add(MarketplaceLedger(store_id=market_store.id,order_id=o.id,order_item_id=item.id,entry_type='SALE',gross_amount=price*qty,commission_amount=commission,net_amount=seller_net,status='ON_HOLD',note='سهم فروشنده تا پرداخت و تحویل سفارش در انتظار می‌ماند.'))
    if coupon: coupon.used_count+=1
    db.add(OrderTrackingEvent(order_id=o.id,status='PENDING',title='سفارش ثبت شد',description='سفارش با موفقیت در استاتور ثبت شد.'))
    await db.commit();await db.refresh(o)
    try: await send_sms_event(db,phone,'order_created',{'name':name,'order_id':o.id,'amount':int(total)},f'سفارش شما در استاتور ثبت شد. شماره سفارش: {o.id}')
    except Exception: pass
    return order_out(o,[{'part_id':p.id,'name':p.name,'oem':p.oem,'quantity':q,'unit_price':float(price),'line_total':float(price*q)} for p,q,price,market_offer,market_store,commission,seller_net in lines])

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


@router.post('/{order_id}/inventory/retry')
async def retry_inventory_events(order_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    if os.getenv('ERP_INVENTORY_RESERVATIONS_ENABLED','false').strip().lower() not in {'1','true','yes','on'}:
        raise HTTPException(409,'اتصال موجودی ERP در حال حاضر فعال نیست.')
    if user.role not in {'ADMIN','SUPER_ADMIN','STAFF'}:
        raise HTTPException(403,'فقط کاربران مجاز می‌توانند همگام‌سازی موجودی را دوباره اجرا کنند.')
    tenant_id=os.getenv('ERP_INVENTORY_TENANT_ID','').strip()
    if not tenant_id:
        raise HTTPException(503,'شناسه مستأجر ERP پیکربندی نشده است.')
    order=await db.scalar(select(Order).where(Order.id==order_id).with_for_update())
    if not order:
        raise HTTPException(404,'سفارش پیدا نشد')
    rows=(await db.scalars(select(FinanceOutboxEvent).where(
        FinanceOutboxEvent.tenant_id==tenant_id,
        FinanceOutboxEvent.event_type.like('inventory.%'),
        FinanceOutboxEvent.status=='FAILED',
    ))).all()
    failed=[row for row in rows if str((row.payload or {}).get('order_id'))==str(order.id)]
    if not failed:
        return {'order_id':order.id,'retried':0,'status':order.status}
    now=datetime.utcnow()
    for row in failed:
        row.status='PENDING'
        row.attempts=0
        row.available_at=now
        row.locked_at=None
        row.last_error=''
    event_types={row.event_type for row in failed}
    if 'inventory.reservation.requested' in event_types and order.status=='STOCK_REVIEW':
        order.status='PENDING'
    if 'inventory.reservation.fulfill_requested' in event_types and order.status=='FULFILLMENT_REVIEW':
        order.status='FULFILLMENT_PENDING'
    db.add(OrderTrackingEvent(
        order_id=order.id,
        status='INVENTORY_RETRY_QUEUED',
        title='ارسال مجدد رویدادهای موجودی ERP',
        description=f'{len(failed)} رویداد ناموفق برای ارسال مجدد در صف قرار گرفت.',
    ))
    await db.commit()
    return {'order_id':order.id,'retried':len(failed),'status':order.status}


@router.post('/{order_id}/fulfill')
async def fulfill_order(order_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    if user.role not in {'ADMIN','SUPER_ADMIN','STAFF'}:
        raise HTTPException(403,'فقط کاربران مجاز انبار می‌توانند تحویل سفارش را ثبت کنند.')
    inventory_enabled=os.getenv('ERP_INVENTORY_RESERVATIONS_ENABLED','false').strip().lower() in {'1','true','yes','on'}
    if not inventory_enabled:
        raise HTTPException(409,'ثبت تحویل ERP تا زمان فعال‌سازی امن اتصال موجودی در دسترس نیست.')
    tenant_id=os.getenv('ERP_INVENTORY_TENANT_ID','').strip()
    endpoint=os.getenv('ERP_INVENTORY_INTEGRATION_URL','').strip()
    secret=os.getenv('STATOUR_FINANCE_INTEGRATION_SECRET','').strip()
    if not all((tenant_id,endpoint,secret)):
        raise HTTPException(503,'پیکربندی اتصال موجودی ERP کامل نیست.')
    order=await db.scalar(select(Order).where(Order.id==order_id).with_for_update())
    if not order:
        raise HTTPException(404,'سفارش پیدا نشد')
    if order.status=='FULFILLED':
        return {'order_id':order.id,'status':order.status,'replayed':True}
    if order.status=='FULFILLMENT_PENDING':
        return {'order_id':order.id,'status':order.status,'replayed':True}
    if order.payment_status!='PAID' or order.status!='CONFIRMED':
        raise HTTPException(409,'فقط سفارش پرداخت‌شده و تأییدشده قابل تحویل است.')
    items=(await db.scalars(select(OrderItem).where(OrderItem.order_id==order.id).order_by(OrderItem.id))).all()
    if not items:
        raise HTTPException(409,'سفارش فاقد اقلام قابل تحویل است.')
    for item in items:
        reservation_event_id=f'parts-reserve-{order.id}-{item.id}'
        fulfillment_event_id=f'parts-fulfill-{order.id}-{item.id}'
        db.add(FinanceOutboxEvent(
            event_id=fulfillment_event_id,
            event_type='inventory.reservation.fulfill_requested',
            tenant_id=tenant_id,
            payload={
                'tenant_id':tenant_id,
                'order_id':str(order.id),
                'order_line_id':str(item.id),
                'reservation_event_id':reservation_event_id,
            },
            status='PENDING',
        ))
    order.status='FULFILLMENT_PENDING'
    db.add(OrderTrackingEvent(
        order_id=order.id,
        status='FULFILLMENT_PENDING',
        title='درخواست حواله خروج در ERP ثبت شد',
        description='پس از تأیید حواله خروج تمام اقلام در ERP، وضعیت سفارش به تحویل‌شده تغییر می‌کند.',
    ))
    await db.commit()
    return {'order_id':order.id,'status':order.status,'fulfillment_events_created':len(items),'replayed':False}


@router.post('/{order_id}/cancel')
async def cancel_order(order_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    inventory_enabled=os.getenv('ERP_INVENTORY_RESERVATIONS_ENABLED','false').strip().lower() in {'1','true','yes','on'}
    if not inventory_enabled:
        raise HTTPException(409,'لغو خودکار سفارش تا زمان فعال‌سازی امن اتصال موجودی ERP در دسترس نیست.')
    tenant_id=os.getenv('ERP_INVENTORY_TENANT_ID','').strip()
    endpoint=os.getenv('ERP_INVENTORY_INTEGRATION_URL','').strip()
    secret=os.getenv('STATOUR_FINANCE_INTEGRATION_SECRET','').strip()
    if not all((tenant_id,endpoint,secret)):
        raise HTTPException(503,'پیکربندی اتصال موجودی ERP کامل نیست.')
    order=await db.scalar(select(Order).where(Order.id==order_id).with_for_update())
    if not order or (order.user_id!=user.id and user.role not in {'ADMIN','SUPER_ADMIN','STAFF'}):
        raise HTTPException(404,'سفارش پیدا نشد')
    if order.status=='CANCELLED':
        return {'order_id':order.id,'status':order.status,'replayed':True}
    if order.payment_status in {'PENDING','PAID'}:
        raise HTTPException(409,'سفارش دارای تراکنش پرداخت فعال یا موفق است و از این مسیر قابل لغو نیست.')
    if order.status in {'FULFILLED','SHIPPED','FULFILLMENT_PENDING'}:
        raise HTTPException(409,'سفارش ارسال‌شده یا در حال تحویل از این مسیر قابل لغو نیست.')
    items=(await db.scalars(select(OrderItem).where(OrderItem.order_id==order.id).order_by(OrderItem.id))).all()
    for item in items:
        reservation_event_id=f'parts-reserve-{order.id}-{item.id}'
        release_event_id=f'parts-release-{order.id}-{item.id}'
        db.add(FinanceOutboxEvent(
            event_id=release_event_id,
            event_type='inventory.reservation.release_requested',
            tenant_id=tenant_id,
            payload={
                'tenant_id':tenant_id,
                'order_id':str(order.id),
                'order_line_id':str(item.id),
                'reservation_event_id':reservation_event_id,
            },
            status='PENDING',
        ))
    order.status='CANCELLED'
    db.add(OrderTrackingEvent(
        order_id=order.id,
        status='CANCELLED',
        title='سفارش لغو شد',
        description='درخواست آزادسازی رزرو اقلام در ERP ثبت شد؛ آزادسازی به‌صورت امن در صف همگام‌سازی انجام می‌شود.',
    ))
    await db.commit()
    return {'order_id':order.id,'status':order.status,'release_events_created':len(items),'replayed':False}


@router.post('/{order_id}/pay')
async def start_payment(order_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    order=await db.scalar(select(Order).where(Order.id==order_id).with_for_update())
    if not order or order.user_id!=user.id: raise HTTPException(404,'سفارش پیدا نشد')
    if order.payment_status=='PAID': return {'paid':True,'order_id':order.id}
    if order.status=='CANCELLED': raise HTTPException(409,'سفارش لغو شده و امکان پرداخت ندارد.')
    if order.status == 'STOCK_REVIEW':
        raise HTTPException(409, 'رزرو موجودی سفارش در ERP نیازمند بررسی است؛ پرداخت تا رفع مغایرت مسدود شده است.')
    if os.getenv('ERP_INVENTORY_RESERVATIONS_ENABLED', 'false').strip().lower() in {'1','true','yes','on'}:
        inventory_tenant=os.getenv('ERP_INVENTORY_TENANT_ID','').strip()
        if not inventory_tenant:
            raise HTTPException(503, 'شناسه مستأجر ERP پیکربندی نشده است.')
        reservation_events=(await db.scalars(select(FinanceOutboxEvent).where(
            FinanceOutboxEvent.event_type=='inventory.reservation.requested',
            FinanceOutboxEvent.tenant_id==inventory_tenant,
        ))).all()
        order_events=[event for event in reservation_events if str((event.payload or {}).get('order_id'))==str(order.id)]
        order_lines=(await db.scalars(select(OrderItem).where(OrderItem.order_id==order.id))).all()
        if len(order_events) != len(order_lines):
            raise HTTPException(503, 'درخواست رزرو ERP هنوز برای تمام اقلام سفارش ثبت نشده است؛ کمی بعد دوباره تلاش کنید.')
        if any(event.status=='FAILED' for event in order_events):
            raise HTTPException(409, 'رزرو یک یا چند قلم در ERP ناموفق بوده است؛ سفارش نیازمند بررسی موجودی است.')
        if any(event.status!='SENT' for event in order_events):
            raise HTTPException(409, 'در حال دریافت تأیید رزرو موجودی از ERP هستیم؛ پرداخت پس از تأیید فعال می‌شود.')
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
    tx=await db.scalar(select(PaymentTransaction).where(PaymentTransaction.authority==Authority).with_for_update())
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
        # Persist the ERP event in the same transaction as the verified payment state.
        # The dispatcher enriches tenant_id from deployment config if it was not set here.
        outbox_tenant_id=os.getenv('ERP_FINANCE_TENANT_ID','').strip() or None
        order_items=(await db.scalars(select(OrderItem).where(OrderItem.order_id==order.id).order_by(OrderItem.id))).all()
        event_id=f'parts-payment-{tx.id}'
        event_payload={
            'event_id':event_id,
            'event_type':'commerce.payment.confirmed',
            'schema_version':1,
            'producer':'parts-commerce',
            'tenant_id':outbox_tenant_id,
            'occurred_at':datetime.utcnow().isoformat()+'Z',
            'correlation_id':f'order-{order.id}',
            'data':{
                'order_id':order.id,
                'payment_transaction_id':tx.id,
                'gateway':tx.gateway,
                'gateway_reference':tx.ref_id,
                'currency':'IRR',
                'amount_minor':int(dec(tx.amount)*10),
                'order_total_toman':int(dec(order.total)),
                'subtotal_toman':int(dec(order.subtotal)),
                'discount_toman':int(dec(order.discount)),
                'shipping_cost_toman':int(dec(order.shipping_cost)),
                'customer_id':order.user_id,
                'items':[
                    {
                        'order_item_id':item.id,
                        'part_id':item.part_id,
                        'seller_store_id':item.seller_store_id,
                        'quantity':int(item.quantity),
                        'gross_minor':int(dec(item.unit_price)*int(item.quantity)*10),
                        'platform_commission_minor':int(dec(item.platform_commission)*10),
                        'seller_net_minor':int(dec(item.seller_net)*10),
                    } for item in order_items
                ],
            },
        }
        db.add(FinanceOutboxEvent(
            event_id=event_id,
            event_type='commerce.payment.confirmed',
            tenant_id=outbox_tenant_id,
            payload=event_payload,
            status='PENDING',
        ))
        await db.commit()
        try: await send_sms_event(db,order.shipping_phone or '', 'payment_confirmed',{'name':order.shipping_name or 'کاربر','order_id':order.id,'amount':int(dec(order.total))},f'پرداخت سفارش {order.id} در استاتور با موفقیت تأیید شد.')
        except Exception: pass
        return RedirectResponse(base+f'/#/payment-result?status=success&order_id={order.id}')
    tx.status='FAILED';tx.message=str((body.get('errors') or {}).get('message') or block.get('message') or 'تراکنش تأیید نشد')
    order.payment_status='FAILED';await db.commit()
    return RedirectResponse(base+f'/#/payment-result?status=failed&order_id={order.id}')
