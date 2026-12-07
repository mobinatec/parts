from fastapi import APIRouter,Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select,delete
from ..db import get_db
from ..models import Favorite,Part
from ..schemas import FavoriteIn
from ..core.deps import current_user
router=APIRouter(prefix='/favorites',tags=['Favorites'])
@router.get('')
async def mine(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    rows=(await db.execute(select(Favorite,Part).join(Part,Part.id==Favorite.part_id).where(Favorite.user_id==user.id))).all()
    return [{'id':p.id,'name':p.name,'oem':p.oem,'price':float(p.price),'brand':p.brand} for _,p in rows]
@router.post('')
async def add(data:FavoriteIn,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    if not await db.get(Part,data.part_id): return {'ok':False,'message':'قطعه وجود ندارد'}
    if not await db.scalar(select(Favorite).where(Favorite.user_id==user.id,Favorite.part_id==data.part_id)):
        db.add(Favorite(user_id=user.id,part_id=data.part_id));await db.commit()
    return {'ok':True}
@router.delete('/{part_id}')
async def remove(part_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    await db.execute(delete(Favorite).where(Favorite.user_id==user.id,Favorite.part_id==part_id));await db.commit();return {'ok':True}
