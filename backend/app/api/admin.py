from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from ..db import get_db
from ..models import User, Part, Supplier, RFQ, Order, AuditLog
from ..core.deps import require_roles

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
    return [{'id': x.id, 'full_name': x.full_name, 'phone': x.phone, 'role': x.role,
             'is_active': x.is_active, 'created_at': x.created_at.isoformat() if x.created_at else None} for x in rows]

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
