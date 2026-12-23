from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from ..db import get_db
from ..models import Notification
from ..core.deps import current_user
router=APIRouter(prefix='/notifications',tags=['Notifications'])
@router.get('')
async def notifications(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(Notification).where(Notification.user_id==user.id).order_by(Notification.created_at.desc()).limit(50))).all()
    return [{'id':r.id,'title':r.title,'body':r.body,'kind':r.kind,'is_read':r.is_read,'created_at':r.created_at.isoformat()} for r in rows]
@router.get('/unread-count')
async def unread(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    n=await db.scalar(select(func.count(Notification.id)).where(Notification.user_id==user.id,Notification.is_read==False)) or 0
    return {'count':n}
@router.post('/{notification_id}/read')
async def read(notification_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    n=await db.get(Notification,notification_id)
    if n and n.user_id==user.id:n.is_read=True;await db.commit()
    return {'ok':True}
\n@router.post('/read-all')\nasync def read_all(user=Depends(current_user),db:AsyncSession=Depends(get_db)):\n    await db.execute(\n        __import__('sqlalchemy').update(Notification)\n        .where(Notification.user_id==user.id,Notification.is_read.is_(False))\n        .values(is_read=True)\n    )\n    await db.commit()\n    return {'ok':True}\n