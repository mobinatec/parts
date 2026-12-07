from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from ..db import get_db
from ..models import User, Notification
from ..core.deps import current_user
router=APIRouter(prefix='/sms',tags=['SMS'])
@router.post('/test')
async def test_sms(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    # Development-safe SMS gateway abstraction. Replace this endpoint's provider with a real Iranian SMS provider in production.
    db.add(Notification(user_id=user.id,title='پیامک آزمایشی',body=f'پیامک آزمایشی برای {user.phone} ثبت شد.',kind='SMS'))
    await db.commit()
    return {'ok':True,'provider':'mock','message':'در محیط توسعه، پیامک شبیه‌سازی شد. برای Production باید Provider واقعی متصل شود.'}
