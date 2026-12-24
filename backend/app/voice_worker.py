"""Durable RabbitMQ consumer for CPU/network-heavy voice transcription."""
import asyncio
import logging
import os

import aio_pika
from sqlalchemy import select

from .db import SessionLocal
from .models import VoicePartRequest
from .api.voice_search import _transcribe_audio

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
log = logging.getLogger("voice-worker")


async def process_message(message):
    tracking = message.body.decode("ascii", errors="ignore")
    async with SessionLocal() as db:
        row = await db.scalar(select(VoicePartRequest).where(VoicePartRequest.tracking_code == tracking))
        if row is None:
            log.warning("Voice request %s no longer exists; acknowledging", tracking)
            return
        if row.status not in {"QUEUED", "TRANSCRIBING"}:
            return
        row.status = "TRANSCRIBING"
        await db.commit()
        try:
            transcript = await _transcribe_audio(row.audio_path, row.audio_mime, db)
            row.transcript = transcript
            row.transcription_error = None if transcript else "گفتار قابل تشخیصی در فایل صوتی پیدا نشد."
            row.status = "REVIEW"
        except Exception as exc:
            log.exception("Transcription failed for %s", tracking)
            row.status = "REVIEW"
            row.transcription_error = f"موتور تبدیل صوت با خطا روبه‌رو شد ({type(exc).__name__})."
        await db.commit()


async def main():
    url = os.getenv("RABBITMQ_URL", "").strip()
    if not url:
        raise RuntimeError("RABBITMQ_URL is required for voice worker")
    connection = await aio_pika.connect_robust(url)
    channel = await connection.channel()
    await channel.set_qos(prefetch_count=1)
    queue = await channel.declare_queue("voice.transcription", durable=True)
    log.info("Voice worker ready; queue=%s prefetch=1", queue.name)
    async with queue.iterator() as messages:
        async for message in messages:
            async with message.process(requeue=False):
                await process_message(message)


if __name__ == "__main__":
    asyncio.run(main())
