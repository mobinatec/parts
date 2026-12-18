from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from ..db import get_db
from ..models import User
from .security import decode_access
bearer=HTTPBearer(auto_error=False)
async def current_user(creds: HTTPAuthorizationCredentials=Depends(bearer), db: AsyncSession=Depends(get_db)):
    if not creds: raise HTTPException(status_code=401, detail='احراز هویت لازم است')
    try: data=decode_access(creds.credentials)
    except Exception: raise HTTPException(status_code=401, detail='توکن نامعتبر یا منقضی شده است')
    user=await db.scalar(select(User).where(User.id==int(data['sub']),User.is_active==True,User.account_status=='ACTIVE'))
    if not user: raise HTTPException(status_code=401, detail='کاربر فعال نیست')
    return user
def require_roles(*roles):
    async def dep(user=Depends(current_user)):
        if user.role not in roles: raise HTTPException(status_code=403, detail='دسترسی کافی ندارید')
        return user
    return dep
