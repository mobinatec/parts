from fastapi import APIRouter, Depends, HTTPException
import secrets
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from datetime import datetime
from ..db import get_db
from ..models import User, Part, Supplier, RFQ, Order, AuditLog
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
    if role not in {'CUSTOMER','SHOPKEEPER','SUPPLIER','SUPPLIER_ADMIN','STAFF'}:
        raise HTTPException(status_code=422,detail='نقش کاربری معتبر نیست')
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
async def audit(user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(200))).all()
    return [{'id': x.id, 'user_id': x.user_id, 'action': x.action, 'resource': x.resource,
             'ip': x.ip, 'user_agent': x.user_agent, 'created_at': x.created_at.isoformat() if x.created_at else None} for x in rows]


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
        if role not in {'CUSTOMER','SHOPKEEPER','SUPPLIER','SUPPLIER_ADMIN','STAFF','ADMIN','SUPER_ADMIN'}:
            raise HTTPException(status_code=422, detail='نقش کاربری معتبر نیست')
        if role == 'SUPER_ADMIN' and user.role != 'SUPER_ADMIN':
            raise HTTPException(status_code=403, detail='تغییر نقش مدیر ارشد فقط برای مدیر ارشد مجاز است')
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
    if 'status' in data:
        status = str(data['status']).upper()
        if status not in {'PENDING','CONFIRMED','PROCESSING','SHIPPED','DELIVERED','CANCELLED','COMPLETED'}:
            raise HTTPException(status_code=422, detail='وضعیت سفارش معتبر نیست')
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
