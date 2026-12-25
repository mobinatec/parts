from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timezone
import os, platform, sys
from ..db import get_db, engine
from ..models import AuditLog, User
from ..core.deps import require_roles

router = APIRouter(prefix='/developer', tags=['Developer tools'])
ALLOWED = ('DEVELOPER', 'ADMIN', 'SUPER_ADMIN')

@router.get('/diagnostics')
async def diagnostics(user=Depends(require_roles(*ALLOWED)), db: AsyncSession = Depends(get_db)):
    checks = {}
    try:
        await db.execute(text('SELECT 1'))
        checks['database'] = {'status':'ok','message':'اتصال پایگاه داده برقرار است'}
    except Exception:
        checks['database'] = {'status':'error','message':'اتصال پایگاه داده برقرار نیست'}
    checks['api'] = {'status':'ok','message':'API پاسخ‌گو است'}
    return {
        'checked_at': datetime.now(timezone.utc).isoformat(),
        'overall': 'ok' if all(x['status']=='ok' for x in checks.values()) else 'degraded',
        'checks': checks,
        'application': {'python': platform.python_version(), 'platform': sys.platform},
    }

@router.get('/runtime')
async def runtime(user=Depends(require_roles(*ALLOWED))):
    return {'environment': 'production' if not os.getenv('DEBUG','').lower() in {'1','true','yes'} else 'development',
            'python': platform.python_version(), 'platform': platform.platform(),
            'service': 'Statour API', 'checked_at': datetime.now(timezone.utc).isoformat()}

@router.get('/events')
async def events(limit: int = 100, db: AsyncSession = Depends(get_db), user=Depends(require_roles(*ALLOWED))):
    rows = (await db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(min(max(limit,1),200)))).all()
    return [{'id':x.id,'actor_name':getattr(x,'actor_name','') or ('کاربر #'+str(x.user_id) if x.user_id else 'کاربر ناشناس'),
             'actor_role':getattr(x,'actor_role',''),'action':x.action,'path':getattr(x,'path','') or x.resource,
             'method':getattr(x,'method',''),'status_code':getattr(x,'status_code',0),
             'severity':getattr(x,'severity','INFO'),'created_at':x.created_at.isoformat() if x.created_at else None}
            for x in rows]
