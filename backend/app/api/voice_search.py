import json
import os
import re
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession
from ..core.deps import require_roles
from ..core.rate_limit import check_limit
from ..db import get_db
from ..models import VoicePartRequest, Part, MarketplaceOffer, MarketplaceStore, PluginConfiguration, MarketPrice
from ..integrations import encrypt_config, decrypt_config
from ..core.security import decode_access

router = APIRouter(prefix="/voice-search", tags=["Voice part assistant"])
ADMIN = ("ADMIN", "SUPER_ADMIN")
VOICE_DIR = Path(os.getenv("VOICE_UPLOAD_DIR", str(Path(__file__).resolve().parents[2] / "private_voice")))
VOICE_DIR.mkdir(parents=True, exist_ok=True)
MAX_AUDIO_BYTES = 12 * 1024 * 1024
ALLOWED_AUDIO = {"audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav", "audio/x-wav"}

def _out(row):
    return {"tracking_code": row.tracking_code, "transcript": row.transcript, "vehicle": row.vehicle,
            "status": row.status, "results": json.loads(row.result_json or "[]"),
            "audio_saved": bool(row.audio_path), "audio_expires_at": row.audio_expires_at.isoformat() if row.audio_expires_at else None,
            "created_at": row.created_at.isoformat() if row.created_at else None}

@router.post("/requests")
async def create_voice_request(request: Request, transcript: str = Form(""), vehicle: str = Form(""), audio_duration_ms: int = Form(0),
                               audio: UploadFile | None = File(None), db: AsyncSession = Depends(get_db), _limit=Depends(check_limit)):
    text = re.sub(r"\s+", " ", (transcript or "").strip())[:4000]
    if len(text) < 3 and audio is None:
        raise HTTPException(422, "متن درخواست یا پیام صوتی را ارسال کنید.")
    guest_id = request.cookies.get("statour_guest_id") or str(uuid.uuid4())
    user_id = None
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        try: user_id = int(decode_access(authorization.split(" ", 1)[1])["sub"])
        except Exception: user_id = None
    retention_row = await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name == "voice_assistant"))
    retention_config = decrypt_config(retention_row.encrypted_config) if retention_row else {}
    retention_days = max(1, min(3650, int(retention_config.get("retention_days", 30))))
    tracking = str(uuid.uuid4())
    audio_path, audio_mime, duration = "", "", max(0, min(600000, int(audio_duration_ms or 0)))
    if audio is not None:
        mime = (audio.content_type or "").split(";")[0].lower()
        if mime not in ALLOWED_AUDIO:
            raise HTTPException(415, "قالب فایل صوتی پشتیبانی نمی‌شود.")
        payload = await audio.read(MAX_AUDIO_BYTES + 1)
        if not payload or len(payload) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "حجم پیام صوتی باید کمتر از ۱۲ مگابایت باشد.")
        ext = {"audio/webm":"webm","audio/ogg":"ogg","audio/mp4":"m4a","audio/mpeg":"mp3","audio/wav":"wav","audio/x-wav":"wav"}[mime]
        target = VOICE_DIR / f"{tracking}.{ext}"
        target.write_bytes(payload)
        audio_path, audio_mime = str(target), mime
    row = VoicePartRequest(tracking_code=tracking, guest_id=guest_id, user_id=user_id, transcript=text,
        vehicle=vehicle.strip()[:200], status="SEARCHING", audio_path=audio_path, audio_mime=audio_mime,
        audio_duration_ms=duration, audio_expires_at=datetime.utcnow()+timedelta(days=retention_days) if audio_path else None)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    # The request is durably stored before any catalog search begins.
    try:
        terms = [x for x in re.findall(r"[\w\u0600-\u06FF-]{2,}", text) if x not in {"برای","خودرو","ماشین","میخوام","می‌خوام","قطعه","لطفا","لطفاً"}][:8]
        predicates = []
        for term in terms:
            pattern = f"%{term}%"
            predicates.extend([Part.name.ilike(pattern), Part.oem.ilike(pattern), Part.brand.ilike(pattern), Part.category.ilike(pattern)])
        if vehicle.strip():
            predicates.extend([Part.description.ilike(f"%{vehicle.strip()[:80]}%")])
        found = []
        if predicates:
            parts = (await db.scalars(select(Part).where(Part.active == True, or_(*predicates)).order_by(Part.stock.desc(), Part.id.desc()).limit(30))).all()
            part_ids = [p.id for p in parts]
            offers = []
            stores = {}
            if part_ids:
                rows = (await db.execute(select(MarketplaceOffer, MarketplaceStore).join(MarketplaceStore, MarketplaceStore.id == MarketplaceOffer.store_id).where(
                    MarketplaceOffer.part_id.in_(part_ids), MarketplaceOffer.is_active == True, MarketplaceOffer.stock > 0,
                    MarketplaceStore.status == "APPROVED").limit(80))).all()
                offers = rows
            offer_map = {}
            for offer, store in offers:
                offer_map.setdefault(offer.part_id, []).append({"store_name":store.name,"city":store.city,
                    "price":float(offer.price) if offer.price and float(offer.price)>0 else None,"stock":offer.stock,"warranty":offer.warranty,"delivery_days":offer.delivery_days,
                    "offer_id":offer.id,"store_slug":store.slug,"source":"marketplace"})
            supplier_rows = (await db.scalars(select(MarketPrice).where(MarketPrice.part_id.in_(part_ids)).order_by(MarketPrice.checked_at.desc().nullslast()).limit(100))).all() if part_ids else []
            supplier_map = {}
            for source in supplier_rows:
                supplier_map.setdefault(source.part_id, []).append({"store_name":source.store_name,"url":source.url,
                    "price":float(source.competitor_price) if source.competitor_price is not None else None,
                    "currency":source.currency,"availability":source.availability,"verified":source.verified,
                    "checked_at":source.checked_at.isoformat() if source.checked_at else None,"status":source.status})
            for p in parts:
                found.append({"part_id":p.id,"name":p.name,"oem":p.oem,"brand":p.brand,"category":p.category,
                    "price":float(p.price) if p.price and float(p.price)>0 else None,"stock":p.stock,
                    "source":"statour_catalog","offers":offer_map.get(p.id,[]),"supplier_sources":supplier_map.get(p.id,[])})
        row.result_json = json.dumps(found, ensure_ascii=False)
        row.status = "FOUND" if found else "REFERRED"
        await db.commit()
    except Exception:
        await db.rollback()
        row = await db.get(VoicePartRequest, row.id)
        if row:
            row.status = "REVIEW"
            row.result_json = "[]"
            await db.commit()
    response = _out(row)
    from fastapi.responses import JSONResponse
    result = JSONResponse(response)
    result.set_cookie("statour_guest_id", guest_id, max_age=31536000, httponly=True, secure=not os.getenv("DEBUG","true").lower()=="true", samesite="lax")
    return result

@router.get("/requests/{tracking_code}")
async def get_voice_request(tracking_code: str, request: Request, db: AsyncSession = Depends(get_db)):
    row = await db.scalar(select(VoicePartRequest).where(VoicePartRequest.tracking_code == tracking_code))
    if not row: raise HTTPException(404, "درخواست پیدا نشد.")
    if request.cookies.get("statour_guest_id") != row.guest_id:
        raise HTTPException(404, "درخواست پیدا نشد.")
    return _out(row)

@router.get("/requests/{tracking_code}/audio")
async def play_voice_request(tracking_code: str, request: Request, db: AsyncSession = Depends(get_db)):
    row = await db.scalar(select(VoicePartRequest).where(VoicePartRequest.tracking_code == tracking_code))
    if not row or request.cookies.get("statour_guest_id") != row.guest_id or not row.audio_path or not Path(row.audio_path).is_file():
        raise HTTPException(404, "فایل صوتی در دسترس نیست.")
    return FileResponse(row.audio_path, media_type=row.audio_mime)

@router.get("/admin/config")
async def voice_admin_config(user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    row = await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name == "voice_assistant"))
    config = decrypt_config(row.encrypted_config) if row else {}
    return {"retention_days": int(config.get("retention_days",30))}

@router.put("/admin/config")
async def save_voice_admin_config(data: dict, user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    try: days = int(data.get("retention_days",30))
    except (TypeError,ValueError): raise HTTPException(422,"مدت بایگانی معتبر نیست.")
    if days < 1 or days > 3650: raise HTTPException(422,"مدت بایگانی باید بین ۱ تا ۳۶۵۰ روز باشد.")
    row = await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name == "voice_assistant"))
    config = {"retention_days":days}
    if row: row.encrypted_config = encrypt_config(config); row.updated_by = user.id; row.enabled = True
    else: db.add(PluginConfiguration(name="voice_assistant",encrypted_config=encrypt_config(config),enabled=True,updated_by=user.id))
    rows = (await db.scalars(select(VoicePartRequest).where(VoicePartRequest.audio_path != ""))).all()
    for item in rows:
        item.audio_expires_at = item.created_at + timedelta(days=days)
    await db.commit()
    return {"retention_days":days}


@router.patch("/admin/requests/{request_id}")
async def update_voice_request(request_id: int, data: dict, user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    row = await db.get(VoicePartRequest, request_id)
    if not row: raise HTTPException(404, "درخواست پیدا نشد.")
    status = str(data.get("status", row.status)).upper()
    if status not in {"SEARCHING","FOUND","REFERRED","REVIEW","RESOLVED"}:
        raise HTTPException(422, "وضعیت درخواست معتبر نیست.")
    row.status = status
    await db.commit()
    return {"id":row.id,"status":row.status}

@router.get("/admin/requests/{request_id}/audio")
async def play_admin_voice_request(request_id: int, user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    row = await db.get(VoicePartRequest, request_id)
    if not row or not row.audio_path or not Path(row.audio_path).is_file():
        raise HTTPException(404, "فایل صوتی در دسترس نیست.")
    return FileResponse(row.audio_path, media_type=row.audio_mime)


EXPERT_ROLES = ("ADMIN", "SUPER_ADMIN", "STAFF")

@router.get("/expert/requests")
async def expert_voice_requests(user=Depends(require_roles(*EXPERT_ROLES)), db: AsyncSession=Depends(get_db)):
    rows = (await db.scalars(select(VoicePartRequest).order_by(VoicePartRequest.created_at.desc()).limit(500))).all()
    return [{"id":x.id,**_out(x),"guest_id":x.guest_id,"user_id":x.user_id,"audio_path":bool(x.audio_path)} for x in rows]

@router.patch("/expert/requests/{request_id}")
async def expert_update_voice_request(request_id: int, data: dict, user=Depends(require_roles(*EXPERT_ROLES)), db: AsyncSession=Depends(get_db)):
    row = await db.get(VoicePartRequest, request_id)
    if not row: raise HTTPException(404, "درخواست پیدا نشد.")
    status = str(data.get("status", row.status)).upper()
    if status not in {"SEARCHING","FOUND","REFERRED","REVIEW","RESOLVED"}:
        raise HTTPException(422, "وضعیت درخواست معتبر نیست.")
    row.status = status
    await db.commit()
    return {"id":row.id,"status":row.status}

@router.get("/expert/requests/{request_id}/audio")
async def expert_play_voice_request(request_id: int, user=Depends(require_roles(*EXPERT_ROLES)), db: AsyncSession=Depends(get_db)):
    row = await db.get(VoicePartRequest, request_id)
    if not row or not row.audio_path or not Path(row.audio_path).is_file():
        raise HTTPException(404, "فایل صوتی در دسترس نیست.")
    return FileResponse(row.audio_path, media_type=row.audio_mime)

@router.get("/admin/requests")
async def voice_admin_requests(user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    rows = (await db.scalars(select(VoicePartRequest).order_by(VoicePartRequest.created_at.desc()).limit(500))).all()
    return [{"id":x.id,**_out(x),"guest_id":x.guest_id,"audio_path":bool(x.audio_path)} for x in rows]

async def cleanup_voice_audio():
    from ..db import SessionLocal
    async with SessionLocal() as db:
        rows = (await db.scalars(select(VoicePartRequest).where(VoicePartRequest.audio_path != "", VoicePartRequest.audio_expires_at <= datetime.utcnow()))).all()
        for row in rows:
            try: Path(row.audio_path).unlink(missing_ok=True)
            except OSError: continue
            row.audio_path = ""
        await db.commit()
