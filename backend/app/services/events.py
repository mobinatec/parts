import aio_pika
from ..config import settings
async def publish(event:str, payload:dict):
    try:
        conn=await aio_pika.connect_robust(settings.rabbitmq_url)
        async with conn:
            ch=await conn.channel(); q=await ch.declare_queue('domain.events', durable=True)
            msg=aio_pika.Message(__import__('json').dumps({'event':event,'payload':payload},ensure_ascii=False).encode())
            await ch.default_exchange.publish(msg, routing_key=q.name)
    except Exception:
        pass
