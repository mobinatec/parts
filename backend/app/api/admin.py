from fastapi import APIRouter, Depends, HTTPException, Request
import secrets
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from ..db import get_db
from ..models import User, Part, Supplier, RFQ, Order, OrderItem, AuditLog, MarketplaceStore, PaymentTransaction, FinanceOutboxEvent, PageView
from ..core.deps import require_roles
from ..core.security import hash_password

router = APIRouter(prefix='/admin', tags=['Admin'])

@router.get('/overview')
async def overview(user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession = Depends(get_db)):
    async def c(model):
        return await db.scalar(select(func.count()).select_from(model)) or 0
    return {
        'users': await c(User), 'parts': await c(Part), 'suppliers': await c(Supplier),
        'rfqs': await c(RFQ), 'orders': await c(Order), 'admin': user.full_name
    }

@router.get('/users')
async def users(user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(User).order_by(User.id.desc()))).all()
    out=[]
    for x in rows:
        rfqs=await db.scalar(select(func.count(RFQ.id)).where(RFQ.user_id==x.id)) or 0
        orders=await db.scalar(select(func.count(Order.id)).where(Order.user_id==x.id)) or 0
        out.append({'id':x.id,'full_name':x.full_name,'phone':x.phone,'email':x.email,
            'company_name':x.company_name,'city':x.city,'address':x.address,
            'postal_code':x.postal_code,'notes':x.notes,'role':x.role,
            'is_active':x.is_active,'account_status':getattr(x,'account_status','ACTIVE'),
            'status_reason':getattr(x,'status_reason',''),'status_updated_at':x.status_updated_at.isoformat() if x.status_updated_at else None,
            'created_at':x.created_at.isoformat() if x.created_at else None,'rfq_count':rfqs,'order_count':orders})
    return out

@router.post('/users')
async def create_user(data: dict, user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession = Depends(get_db)):
    phone=str(data.get('phone') or '').strip()
    full_name=str(data.get('full_name') or '').strip()
    password=str(data.get('password') or '')
    if not phone or not full_name or len(password)<8:
        raise HTTPException(status_code=422,detail='نام، موبایل و رمز حداقل ۸ کاراکتری الزامی است')
    if await db.scalar(select(User).where(User.phone==phone)):
        raise HTTPException(status_code=409,detail='این شماره موبایل قبلاً ثبت شده است')
    role=str(data.get('role') or 'SHOPKEEPER').upper()
    if role not in {'CUSTOMER','SHOPKEEPER','SUPPLIER','SUPPLIER_ADMIN','STAFF','DEVELOPER'}:
        raise HTTPException(status_code=422,detail='نقش کاربری معتبر نیست')
    if role == 'DEVELOPER' and user.role != 'SUPER_ADMIN':
        raise HTTPException(status_code=403,detail='ایجاد حساب توسعه‌دهنده فقط برای مدیر ارشد مجاز است')
    row=User(phone=phone[:20],full_name=full_name[:120],password_hash=hash_password(password),role=role,
        email=str(data.get('email') or '').strip().lower() or None,company_name=str(data.get('company_name') or '').strip(),
        city=str(data.get('city') or '').strip(),address=str(data.get('address') or '').strip(),
        postal_code=str(data.get('postal_code') or '').strip(),notes=str(data.get('notes') or '').strip(),
        is_active=True,account_status='ACTIVE')
    db.add(row); await db.flush()
    db.add(AuditLog(user_id=user.id,action='ADMIN_USER_CREATED',resource=f'USER:{row.id}'))
    await db.commit(); await db.refresh(row)
    return {'id':row.id,'full_name':row.full_name,'phone':row.phone,'role':row.role,'is_active':row.is_active,'account_status':row.account_status}

@router.delete('/users/{user_id}')
async def archive_user(user_id:int,user=Depends(require_roles('ADMIN','SUPER_ADMIN')),db:AsyncSession=Depends(get_db)):
    row=await db.get(User,user_id)
    if not row: raise HTTPException(status_code=404,detail='کاربر پیدا نشد')
    if row.role in {'ADMIN','SUPER_ADMIN'}: raise HTTPException(status_code=403,detail='حذف حساب مدیر سیستم مجاز نیست')
    row.is_active=False; row.account_status='DELETED'; row.status_reason='حذف نرم‌افزاری توسط مدیر'
    row.status_updated_at=datetime.utcnow()
    db.add(AuditLog(user_id=user.id,action='ADMIN_USER_ARCHIVED',resource=f'USER:{row.id}'))
    await db.commit()
    return {'ok':True,'id':row.id,'account_status':row.account_status}

@router.get('/suppliers')
async def admin_suppliers(user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession = Depends(get_db)):
    rows=(await db.scalars(select(Supplier).order_by(Supplier.id.desc()))).all()
    out=[]
    for x in rows:
        owner=await db.get(User,x.owner_user_id) if x.owner_user_id else None
        out.append({'id':x.id,'name':x.name,'city':x.city,'phone':x.phone,'description':x.description,'verified':x.verified,'rating':float(x.rating or 0),'delivery_days':x.delivery_days,'owner_user_id':x.owner_user_id,'account_is_active':bool(owner.is_active) if owner else False})
    return out


@router.get('/supplier-users')
async def admin_supplier_users(user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession = Depends(get_db)):
    rows=(await db.scalars(select(User).where(User.role.in_(['SUPPLIER','SUPPLIER_ADMIN'])).order_by(User.id.asc()))).all()
    return [{'id':x.id,'full_name':x.full_name,'phone':x.phone,'role':x.role,'is_active':bool(x.is_active)} for x in rows]

@router.get('/rfqs')
async def rfqs(user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(RFQ).order_by(RFQ.id.desc()))).all()
    return [{'id': x.id, 'user_id': x.user_id, 'part_id': x.part_id, 'quantity': x.quantity,
             'note': x.note, 'status': x.status, 'created_at': x.created_at.isoformat() if x.created_at else None} for x in rows]

@router.get('/orders')
async def orders(user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(Order).order_by(Order.id.desc()))).all()
    return [{'id': x.id, 'user_id': x.user_id, 'total': float(x.total), 'status': x.status,
             'payment_status': x.payment_status, 'created_at': x.created_at.isoformat() if x.created_at else None} for x in rows]

@router.get('/audit')
async def audit(user=Depends(require_roles('ADMIN','SUPER_ADMIN','DEVELOPER')), db: AsyncSession = Depends(get_db),
                q: str = '', severity: str = '', method: str = '', limit: int = 500, offset: int = 0):
    query = select(AuditLog).order_by(AuditLog.id.desc())
    if severity.upper() in {'INFO','WARNING','ERROR'}:
        query = query.where(AuditLog.severity == severity.upper())
    if method.upper() in {'GET','POST','PUT','PATCH','DELETE'}:
        query = query.where(AuditLog.method == method.upper())
    if q.strip():
        term = '%' + q.strip()[:100] + '%'
        query = query.where((AuditLog.actor_name.ilike(term)) | (AuditLog.path.ilike(term)) |
                            (AuditLog.action.ilike(term)) | (AuditLog.ip.ilike(term)))
    rows = (await db.scalars(query.offset(max(0, offset)).limit(min(max(limit, 1), 1000)))).all()
    return [{'id': x.id, 'user_id': x.user_id, 'actor_name': x.actor_name or (f'کاربر #{x.user_id}' if x.user_id else 'کاربر ناشناس'),
             'actor_role': x.actor_role, 'action': x.action, 'resource': x.resource, 'path': x.path or x.resource,
             'method': x.method, 'status_code': x.status_code, 'duration_ms': x.duration_ms,
             'severity': x.severity or 'INFO', 'ip': x.ip, 'user_agent': x.user_agent,
             'created_at': x.created_at.isoformat() if x.created_at else None} for x in rows]


@router.put('/users/{user_id}')
async def update_user(user_id: int, data: dict, user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession = Depends(get_db)):
    row = await db.get(User, user_id)
    if not row:
        raise HTTPException(status_code=404, detail='کاربر پیدا نشد')
    if 'full_name' in data:
        row.full_name = str(data['full_name']).strip()[:120]
    if 'phone' in data:
        phone = str(data['phone'] or '').strip()
        if not phone:
            raise HTTPException(status_code=422, detail='شماره موبایل نمی‌تواند خالی باشد')
        duplicate = await db.scalar(select(User).where(User.phone == phone, User.id != user_id))
        if duplicate:
            raise HTTPException(status_code=409, detail='این شماره موبایل برای کاربر دیگری ثبت شده است')
        row.phone = phone[:20]
    for key in ('email','company_name','city','address','postal_code','notes'):
        if key in data:
            value = str(data[key] or '').strip()
            setattr(row, key, (value.lower() or None) if key == 'email' else value)
    if 'role' in data:
        role = str(data['role']).upper()
        if role not in {'CUSTOMER','SHOPKEEPER','SUPPLIER','SUPPLIER_ADMIN','STAFF','DEVELOPER','ADMIN','SUPER_ADMIN'}:
            raise HTTPException(status_code=422, detail='نقش کاربری معتبر نیست')
        if role in {'SUPER_ADMIN','DEVELOPER'} and user.role != 'SUPER_ADMIN':
            raise HTTPException(status_code=403, detail='تغییر نقش‌های حساس فقط برای مدیر ارشد مجاز است')
        row.role = role
    if 'account_status' in data:
        status = str(data['account_status'] or '').upper()
        if status not in {'ACTIVE','INACTIVE','SUSPENDED'}:
            raise HTTPException(status_code=422, detail='وضعیت حساب معتبر نیست')
        row.account_status = status
        row.is_active = status == 'ACTIVE'
        row.status_reason = str(data.get('status_reason') or '').strip()[:2000]
        row.status_updated_at = datetime.utcnow()
    elif 'is_active' in data:
        row.is_active = bool(data['is_active'])
        row.account_status = 'ACTIVE' if row.is_active else 'INACTIVE'
        row.status_reason = str(data.get('status_reason') or row.status_reason or '').strip()[:2000]
        row.status_updated_at = datetime.utcnow()
    elif 'status_reason' in data:
        row.status_reason = str(data.get('status_reason') or '').strip()[:2000]
    if 'password' in data and str(data.get('password') or ''):
        new_password = str(data['password'])
        if len(new_password) < 8:
            raise HTTPException(status_code=422, detail='رمز عبور باید حداقل ۸ نویسه باشد')
        if row.role == 'SUPER_ADMIN' and user.role != 'SUPER_ADMIN':
            raise HTTPException(status_code=403, detail='تغییر رمز مدیر ارشد فقط برای مدیر ارشد مجاز است')
        row.password_hash = hash_password(new_password)
        db.add(AuditLog(user_id=user.id, action='ADMIN_PASSWORD_CHANGED', resource=f'USER:{row.id}'))
    db.add(AuditLog(user_id=user.id, action='ADMIN_USER_UPDATED', resource=f'USER:{row.id}'))
    await db.commit()
    await db.refresh(row)
    return {'id':row.id,'full_name':row.full_name,'phone':row.phone,'email':row.email,
            'company_name':row.company_name,'city':row.city,'address':row.address,
            'postal_code':row.postal_code,'notes':row.notes,'role':row.role,'is_active':row.is_active,'account_status':row.account_status,'status_reason':row.status_reason,'status_updated_at':row.status_updated_at.isoformat() if row.status_updated_at else None}

@router.post('/users/{user_id}/reset-password')
async def reset_user_password(user_id: int, user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession = Depends(get_db)):
    row = await db.get(User, user_id)
    if not row:
        raise HTTPException(status_code=404, detail='کاربر پیدا نشد')
    if row.role == 'SUPER_ADMIN' and user.role != 'SUPER_ADMIN':
        raise HTTPException(status_code=403, detail='بازنشانی رمز مدیر ارشد فقط برای مدیر ارشد مجاز است')
    temporary_password = secrets.token_urlsafe(10)
    row.password_hash = hash_password(temporary_password)
    db.add(AuditLog(user_id=user.id, action='ADMIN_PASSWORD_RESET', resource=f'USER:{row.id}'))
    await db.commit()
    return {'ok': True, 'temporary_password': temporary_password}

@router.put('/suppliers/{supplier_id}')
async def update_supplier(supplier_id: int, data: dict, user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession = Depends(get_db)):
    row = await db.get(Supplier, supplier_id)
    if not row:
        raise HTTPException(status_code=404, detail='تأمین‌کننده پیدا نشد')
    for key in ('name','city','phone','description'):
        if key in data:
            setattr(row, key, str(data[key] or '').strip())
    if 'owner_user_id' in data:
        owner_id=data['owner_user_id']
        if owner_id in ('',None): row.owner_user_id=None
        else:
            owner=await db.get(User,int(owner_id))
            if not owner or owner.role not in {'SUPPLIER','SUPPLIER_ADMIN'}:
                raise HTTPException(status_code=422,detail='حساب کاربری باید از نوع تأمین‌کننده باشد')
            duplicate=await db.scalar(select(Supplier).where(Supplier.owner_user_id==owner.id,Supplier.id!=supplier_id))
            if duplicate: raise HTTPException(status_code=409,detail='این حساب به تأمین‌کننده دیگری متصل است')
            row.owner_user_id=owner.id
    if 'verified' in data:
        row.verified = bool(data['verified'])
    if 'is_active' in data:
        if not row.owner_user_id:
            raise HTTPException(status_code=422, detail='ابتدا حساب کاربری تأمین‌کننده را به پروفایل متصل کنید')
        owner=await db.get(User,row.owner_user_id)
        if not owner or owner.role not in {'SUPPLIER','SUPPLIER_ADMIN'}:
            raise HTTPException(status_code=422, detail='حساب متصل‌شده معتبر نیست')
        owner.is_active=bool(data['is_active'])
    if 'rating' in data:
        row.rating = max(0, min(5, float(data['rating'] or 0)))
    if 'delivery_days' in data:
        row.delivery_days = max(0, int(data['delivery_days'] or 0))
    await db.commit()
    await db.refresh(row)
    owner=await db.get(User,row.owner_user_id) if row.owner_user_id else None
    return {'id':row.id,'name':row.name,'city':row.city,'phone':row.phone,'description':row.description,'verified':row.verified,'rating':float(row.rating),'delivery_days':row.delivery_days,'owner_user_id':row.owner_user_id,'account_is_active':bool(owner.is_active) if owner else False}

@router.put('/rfqs/{rfq_id}')
async def update_rfq(rfq_id: int, data: dict, user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession = Depends(get_db)):
    row = await db.get(RFQ, rfq_id)
    if not row:
        raise HTTPException(status_code=404, detail='استعلام پیدا نشد')
    if 'status' in data:
        status = str(data['status']).upper()
        if status not in {'OPEN','IN_PROGRESS','QUOTED','CLOSED','CANCELLED','REJECTED'}:
            raise HTTPException(status_code=422, detail='وضعیت استعلام معتبر نیست')
        row.status = status
    await db.commit()
    await db.refresh(row)
    return {'id':row.id,'status':row.status}

@router.put('/orders/{order_id}')
async def update_order(order_id: int, data: dict, user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession = Depends(get_db)):
    row = await db.get(Order, order_id)
    if not row:
        raise HTTPException(status_code=404, detail='سفارش پیدا نشد')
    previous_status = row.status
    if 'status' in data:
        status = str(data['status']).upper()
        if status not in {'PENDING','CONFIRMED','PROCESSING','SHIPPED','DELIVERED','CANCELLED','COMPLETED'}:
            raise HTTPException(status_code=422, detail='وضعیت سفارش معتبر نیست')
        if status == 'CANCELLED' and previous_status in {'SHIPPED', 'DELIVERED', 'COMPLETED'}:
            raise HTTPException(status_code=409, detail='سفارش ارسال‌شده قابل لغو نیست؛ ابتدا باید فرایند مرجوعی ثبت شود')
        # Physical stock leaves the warehouse at dispatch, not at delivery confirmation.
        if status in {'SHIPPED', 'DELIVERED', 'COMPLETED'} and previous_status not in {'SHIPPED', 'DELIVERED', 'COMPLETED'}:
            dispatch_items = (await db.scalars(select(OrderItem).where(OrderItem.order_id == row.id).order_by(OrderItem.id))).all()
            for item in dispatch_items:
                reservation_event_id = f'parts-reserve-{row.id}-{item.id}'
                reservation_event = await db.scalar(select(FinanceOutboxEvent).where(
                    FinanceOutboxEvent.event_id == reservation_event_id,
                    FinanceOutboxEvent.event_type == 'inventory.reservation.requested',
                ))
                if reservation_event:
                    if reservation_event.status == 'FAILED':
                        raise HTTPException(status_code=409, detail='رزرو موجودی ERP ناموفق است؛ ارسال سفارش تا رفع مغایرت مسدود شد')
                    if reservation_event.status != 'SENT':
                        raise HTTPException(status_code=409, detail='تأیید رزرو موجودی ERP هنوز دریافت نشده است؛ ارسال سفارش مجاز نیست')
                    transition_event_id = f'parts-fulfill-{row.id}-{item.id}'
                    existing_transition = await db.scalar(select(FinanceOutboxEvent).where(
                        FinanceOutboxEvent.event_id == transition_event_id))
                    if not existing_transition:
                        db.add(FinanceOutboxEvent(
                            event_id=transition_event_id,
                            event_type='inventory.reservation.fulfill_requested',
                            tenant_id=reservation_event.tenant_id,
                            payload={
                                'event_id': transition_event_id,
                                'reservation_event_id': reservation_event_id,
                                'tenant_id': reservation_event.tenant_id,
                                'order_id': str(row.id),
                                'order_line_id': str(item.id),
                            },
                            status='PENDING',
                        ))
        if status in {'DELIVERED','COMPLETED'} and previous_status not in {'DELIVERED','COMPLETED'}:
            if row.payment_status != 'PAID':
                raise HTTPException(status_code=409, detail='ثبت تحویل مالی فقط پس از تأیید پرداخت مجاز است')
            payment_tx = await db.scalar(select(PaymentTransaction).where(
                PaymentTransaction.order_id == row.id, PaymentTransaction.status == 'PAID'
            ).order_by(PaymentTransaction.id.desc()))
            if not payment_tx:
                raise HTTPException(status_code=409, detail='تراکنش پرداخت تأییدشده برای این سفارش پیدا نشد')
            order_items = (await db.scalars(select(OrderItem).where(OrderItem.order_id == row.id).order_by(OrderItem.id))).all()
            to_minor = lambda value: int((Decimal(str(value or 0)) * 10).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
            event_id = f'parts-fulfillment-order-{row.id}'
            tenant_id = __import__('os').getenv('ERP_FINANCE_TENANT_ID', '').strip() or None
            event_payload = {
                'event_id': event_id, 'event_type': 'commerce.order.fulfilled',
                'schema_version': 1, 'producer': 'parts-commerce', 'tenant_id': tenant_id,
                'occurred_at': datetime.utcnow().isoformat() + 'Z', 'correlation_id': f'order-{row.id}',
                'data': {
                    'order_id': row.id, 'payment_event_id': f'parts-payment-{payment_tx.id}',
                    'currency': 'IRR', 'amount_minor': to_minor(row.total),
                    'subtotal_minor': to_minor(row.subtotal), 'discount_minor': to_minor(row.discount),
                    'shipping_cost_minor': to_minor(row.shipping_cost),
                    'items': [{
                        'order_item_id': item.id, 'seller_store_id': item.seller_store_id,
                        'gross_minor': to_minor(Decimal(str(item.unit_price or 0)) * int(item.quantity)),
                        'platform_commission_minor': to_minor(item.platform_commission),
                        'seller_net_minor': to_minor(item.seller_net),
                    } for item in order_items],
                },
            }
            existing_outbox = await db.scalar(select(FinanceOutboxEvent).where(FinanceOutboxEvent.event_id == event_id))
            if not existing_outbox:
                db.add(FinanceOutboxEvent(event_id=event_id, event_type='commerce.order.fulfilled',
                    tenant_id=tenant_id, payload=event_payload, status='PENDING'))

        if status == 'CANCELLED' and previous_status != 'CANCELLED':
            order_items = (await db.scalars(select(OrderItem).where(OrderItem.order_id == row.id).order_by(OrderItem.id))).all()
            for item in order_items:
                reservation_event_id = f'parts-reserve-{row.id}-{item.id}'
                reservation_event = await db.scalar(select(FinanceOutboxEvent).where(
                    FinanceOutboxEvent.event_id == reservation_event_id,
                    FinanceOutboxEvent.event_type == 'inventory.reservation.requested',
                ))
                if reservation_event:
                    transition_event_id = f'parts-release-{row.id}-{item.id}'
                    existing_transition = await db.scalar(select(FinanceOutboxEvent).where(
                        FinanceOutboxEvent.event_id == transition_event_id))
                    if not existing_transition:
                        db.add(FinanceOutboxEvent(
                            event_id=transition_event_id,
                            event_type='inventory.reservation.release_requested',
                            tenant_id=reservation_event.tenant_id,
                            payload={
                                'event_id': transition_event_id,
                                'reservation_event_id': reservation_event_id,
                                'tenant_id': reservation_event.tenant_id,
                                'order_id': str(row.id),
                                'order_line_id': str(item.id),
                            },
                            status='PENDING',
                        ))
        row.status = status
    if 'payment_status' in data:
        payment = str(data['payment_status']).upper()
        if payment not in {'UNPAID','PENDING','PAID','FAILED','REFUNDED'}:
            raise HTTPException(status_code=422, detail='وضعیت پرداخت معتبر نیست')
        if payment in {'PAID','REFUNDED'} and payment != row.payment_status:
            raise HTTPException(status_code=409, detail='وضعیت پرداخت موفق یا مستردشده باید بر اساس تراکنش تأییدشده در درگاه ثبت شود')
        row.payment_status = payment
    await db.commit()
    await db.refresh(row)
    return {'id':row.id,'status':row.status,'payment_status':row.payment_status}


@router.post('/analytics/pageview')
async def record_page_view(data: dict, request: Request, db: AsyncSession = Depends(get_db)):
    path=str(data.get('path') or '').strip()[:300]
    if not path or not path.startswith('/') or path.startswith('//'):
        raise HTTPException(status_code=422, detail='مسیر صفحه معتبر نیست')
    # Ignore API, auth callback and static asset requests.
    if path.startswith(('/api/', '/uploads/', '/assets/')):
        return {'ok': True, 'ignored': True}
    token_user=None
    try:
        from ..core.deps import current_user
        from ..core.security import decode_access
        authorization=request.headers.get('authorization','')
        if authorization.lower().startswith('bearer '):
            payload=decode_access(authorization.split(' ',1)[1])
            token_user=await db.get(User,int(payload.get('sub'))) if payload.get('sub') else None
    except Exception:
        token_user=None
    session_id=str(data.get('session_id') or '')[:80]
    row=PageView(user_id=token_user.id if token_user else None,session_id=session_id,path=path,
                 title=str(data.get('title') or '')[:180])
    db.add(row)
    await db.commit()
    return {'ok': True}


@router.get('/analytics')
async def admin_analytics(user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession = Depends(get_db)):
    now=datetime.utcnow()
    since_30=now-timedelta(days=30)
    since_14=now-timedelta(days=13)
    async def count(model, *conditions):
        query=select(func.count()).select_from(model)
        if conditions: query=query.where(*conditions)
        return int(await db.scalar(query) or 0)
    users_total=await count(User)
    shopkeeper_accounts=await count(User,User.role=='SHOPKEEPER')
    active_shopkeeper_accounts=await count(User,User.role=='SHOPKEEPER',User.is_active.is_(True))
    stores_total=await count(MarketplaceStore)
    stores_active=await count(MarketplaceStore,MarketplaceStore.status=='APPROVED')
    stores_pending=await count(MarketplaceStore,MarketplaceStore.status=='PENDING')
    orders_total=await count(Order)
    orders_final=await count(Order,Order.status.in_(['DELIVERED','COMPLETED']))
    orders_cancelled=await count(Order,Order.status.in_(['CANCELLED','REJECTED','REFUNDED']))
    orders_in_progress=await count(Order,Order.status.notin_(['DELIVERED','COMPLETED','CANCELLED','REJECTED','REFUNDED']))
    paid_statuses=['PAID','SUCCESS','VERIFIED','COMPLETED']
    paid_sales=float(await db.scalar(select(func.coalesce(func.sum(Order.total),0)).where(Order.payment_status.in_(paid_statuses))) or 0)
    paid_sales_30=float(await db.scalar(select(func.coalesce(func.sum(Order.total),0)).where(Order.payment_status.in_(paid_statuses),Order.created_at>=since_30)) or 0)
    all_order_value=float(await db.scalar(select(func.coalesce(func.sum(Order.total),0))) or 0)
    paid_orders=await count(Order,Order.payment_status.in_(paid_statuses))
    status_rows=(await db.execute(select(Order.status,func.count(Order.id)).group_by(Order.status))).all()
    order_statuses=[{'status':str(status or 'UNKNOWN'),'count':int(total)} for status,total in status_rows]
    views_total=await count(PageView)
    views_30=await count(PageView,PageView.created_at>=since_30)
    views_7=await count(PageView,PageView.created_at>=now-timedelta(days=7))
    unique_sessions_30=int(await db.scalar(select(func.count(func.distinct(PageView.session_id))).where(PageView.created_at>=since_30,PageView.session_id!='')) or 0)
    top_rows=(await db.execute(select(PageView.path,PageView.title,func.count(PageView.id).label('views')).where(PageView.created_at>=since_30).group_by(PageView.path,PageView.title).order_by(func.count(PageView.id).desc()).limit(12))).all()
    top_pages=[{'path':path,'title':title or path,'views':int(views)} for path,title,views in top_rows]
    daily_views_rows=(await db.execute(select(func.date(PageView.created_at),func.count(PageView.id)).where(PageView.created_at>=since_14).group_by(func.date(PageView.created_at)).order_by(func.date(PageView.created_at)))).all()
    daily_orders_rows=(await db.execute(select(func.date(Order.created_at),func.count(Order.id),func.coalesce(func.sum(Order.total),0)).where(Order.created_at>=since_14).group_by(func.date(Order.created_at)).order_by(func.date(Order.created_at)))).all()
    daily_views={str(day):int(total) for day,total in daily_views_rows}
    daily_orders={str(day):{'orders':int(total),'value':float(value or 0)} for day,total,value in daily_orders_rows}
    daily=[]
    for offset in range(14):
        day=(since_14+timedelta(days=offset)).date().isoformat()
        daily.append({'date':day,'views':daily_views.get(day,0),'orders':daily_orders.get(day,{}).get('orders',0),'order_value':daily_orders.get(day,{}).get('value',0)})
    return {
        'generated_at':now.isoformat()+'Z',
        'users':{'total':users_total,'shopkeepers':shopkeeper_accounts,'active_shopkeepers':active_shopkeeper_accounts},
        'stores':{'total':stores_total,'active':stores_active,'pending':stores_pending},
        'orders':{'total':orders_total,'final':orders_final,'in_progress':orders_in_progress,'cancelled':orders_cancelled,'paid':paid_orders,'by_status':order_statuses},
        'sales':{'paid_total':paid_sales,'paid_last_30_days':paid_sales_30,'all_order_value':all_order_value},
        'traffic':{'all_time_views':views_total,'last_30_days':views_30,'last_7_days':views_7,'unique_sessions_30_days':unique_sessions_30,'top_pages':top_pages},
        'daily':daily
    }
