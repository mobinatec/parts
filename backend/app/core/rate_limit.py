from fastapi import Request, HTTPException
from ..config import settings
import redis.asyncio as redis
client=redis.from_url(settings.redis_url, decode_responses=True)
async def check_limit(request:Request, key_prefix='global', limit=60, window=60):
    ip=request.client.host if request.client else 'unknown'; key=f'rl:{key_prefix}:{ip}'
    count=await client.incr(key)
    if count==1: await client.expire(key,window)
    if count>limit: raise HTTPException(429, 'تعداد درخواست‌ها بیش از حد مجاز است')
