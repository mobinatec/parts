import json
import logging
import os
import re
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select, or_, and_
from sqlalchemy.ext.asyncio import AsyncSession
from ..core.deps import require_roles
from ..core.rate_limit import check_limit
from ..db import get_db
from ..models import VoicePartRequest, Part, Vehicle, VehiclePartFitment, MarketplaceOffer, MarketplaceStore, MarketplaceProduct, PluginConfiguration, MarketPrice
from ..integrations import encrypt_config, decrypt_config
from ..core.security import decode_access

router = APIRouter(prefix="/voice-search", tags=["Voice part assistant"])
ADMIN = ("ADMIN", "SUPER_ADMIN")
VOICE_DIR = Path(os.getenv("VOICE_UPLOAD_DIR", str(Path(__file__).resolve().parents[2] / "private_voice")))
VOICE_DIR.mkdir(parents=True, exist_ok=True)
MAX_AUDIO_BYTES = 12 * 1024 * 1024
ALLOWED_AUDIO = {"audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav", "audio/x-wav"}


LOCAL_SYNONYMS = {
    "دینام": ["آلترناتور", "alternator"], "استارت": ["استارتر", "starter"],
    "واترپمپ": ["پمپ آب", "water pump"], "ترموستات": ["thermostat"],
    "کمک فنر": ["کمک", "shock absorber"], "لنت": ["لنت ترمز", "brake pad"],
    "تسمه": ["تسمه تایم", "تسمه دینام", "belt"], "کلاچ": ["دیسک", "صفحه", "clutch"],
    "شمع": ["spark plug"], "سنسور": ["حسگر", "sensor"],
    "روغن موتور": ["روغن ماشین", "روغن خودرو", "engine oil", "motor oil", "روغن"],
    "فیلتر روغن": ["صافی روغن", "oil filter"], "روغن گیربکس": ["واسکازین", "gear oil", "روغن دنده"],
    "روغن ترمز": ["brake fluid", "مایع ترمز"], "روغن هیدرولیک": ["روغن فرمان", "power steering fluid"],
}
LOCAL_STOPWORDS = {"برای","خودرو","ماشین","میخوام","می‌خوام","میخواهم","می‌خواهم","بخرم","خرید","لازم","لازمه","قطعه","لطفا","لطفاً","دارم","نیاز","یک","یه","از","به","با","که","این","آن","صدای","صدا","مشکل","خراب","خرابی"}

def _normalize_fa(value):
    value = str(value or "").casefold().replace("ي","ی").replace("ك","ک").replace("ۀ","ه")
    return re.sub(r"\s+", " ", value).strip()

def _local_interpret(text):
    normalized = _normalize_fa(text).replace("روغن ماشین", "روغن موتور").replace("روغن خودرو", "روغن موتور")
    tokens = [x for x in re.findall(r"[\w\u0600-\u06FF-]{2,}", normalized) if x not in LOCAL_STOPWORDS]
    terms = list(tokens)
    for name, aliases in LOCAL_SYNONYMS.items():
        if name in normalized or any(_normalize_fa(alias) in normalized for alias in aliases):
            terms.extend([name] + aliases)
    models = [m for m in ("۲۰۶","206","۲۰۷","207","۴۰۵","405","پارس","سمند","دنا","تیبا","ساینا","کوییک","پراید","شاهین","ال۹۰","l90","مگان","ساندرو","پژو") if _normalize_fa(m) in normalized]
    years = re.findall(r"(?<!\d)(?:13|14)\d{2}(?!\d)|(?<!\d)(?:19|20)\d{2}(?!\d)", normalized)
    return {"search_terms": list(dict.fromkeys(terms))[:24], "vehicle_terms": models, "year": years[0] if years else None, "engine": "local"}

_LOCAL_WHISPER_MODEL = None
_LOCAL_WHISPER_MODEL_NAME = None


def _get_local_whisper_model():
    """Load and cache a CPU-only Persian-capable Whisper model; no API key required."""
    global _LOCAL_WHISPER_MODEL, _LOCAL_WHISPER_MODEL_NAME
    model_name = os.getenv("VOICE_LOCAL_MODEL", "small").strip() or "small"
    if _LOCAL_WHISPER_MODEL is None or _LOCAL_WHISPER_MODEL_NAME != model_name:
        from faster_whisper import WhisperModel
        _LOCAL_WHISPER_MODEL = WhisperModel(
            model_name,
            device="cpu",
            compute_type=os.getenv("VOICE_LOCAL_COMPUTE_TYPE", "int8"),
            download_root=os.getenv("HF_HOME", "/app/model_cache"),
            cpu_threads=max(1, min(8, os.cpu_count() or 2)),
        )
        _LOCAL_WHISPER_MODEL_NAME = model_name
    return _LOCAL_WHISPER_MODEL


async def _build_voice_vocabulary(db):
    """Build a compact Persian/Latin ASR hint from live catalog and vehicle records."""
    terms = [
        "قطعات خودرو", "روغن ترمز", "روغن موتور", "روغن گیربکس", "روغن هیدرولیک",
        "فیلتر روغن", "فیلتر هوا", "فیلتر کابین", "فیلتر بنزین", "لنت ترمز",
        "دیسک ترمز", "کاسه چرخ", "دیسک و صفحه", "کیت کلاچ", "بلبرینگ",
        "کمک فنر", "فنر لول", "سیبک", "طبق", "جعبه فرمان", "پمپ هیدرولیک",
        "واترپمپ", "ترموستات", "رادیاتور", "فن خنک کننده", "شمع موتور",
        "کوئل", "وایر شمع", "دینام", "استارت", "تسمه تایم", "تسمه دینام",
        "سنسور اکسیژن", "سنسور دور موتور", "چراغ جلو", "چراغ عقب",
        "سپر", "گلگیر", "آینه بغل", "پمپ بنزین", "انژکتور", "اویل پمپ",
        "واشر سرسیلندر", "پیستون", "میل لنگ", "میل سوپاپ", "اگزوز",
        "ECU", "ABS", "OEM", "روغن ترمز ال نود", "تندر ۹۰", "ال ۹۰", "L90",
        "پژو ۲۰۶", "پژو ۲۰۷", "پژو ۴۰۵", "پارس", "سمند", "دنا", "تیبا",
        "ساینا", "کوییک", "پراید", "شاهین", "مگان", "ساندرو", "رانا",
        "کوییک", "کاپرا", "مزدا", "تویوتا", "هیوندای", "کیا", "نیسان"
    ]
    try:
        rows = (await db.execute(select(Part.name, Part.category, Part.brand, Part.oem).where(Part.active == True).limit(350))).all()
        for row in rows:
            terms.extend(str(value).strip() for value in row if value and str(value).strip())
        products = (await db.execute(select(MarketplaceProduct.title, MarketplaceProduct.category, MarketplaceProduct.brand, MarketplaceProduct.oem).where(MarketplaceProduct.status == "ACTIVE").limit(200))).all()
        for row in products:
            terms.extend(str(value).strip() for value in row if value and str(value).strip())
        vehicles = (await db.execute(select(Vehicle.brand, Vehicle.model, Vehicle.brand_latin, Vehicle.model_latin, Vehicle.aliases).where(Vehicle.is_active == True).limit(250))).all()
        for row in vehicles:
            terms.extend(str(value).strip() for value in row if value and str(value).strip())
    except Exception:
        logging.getLogger(__name__).exception("Could not build dynamic automotive vocabulary")
    cleaned = []
    seen = set()
    for term in terms:
        term = re.sub(r"\s+", " ", str(term)).strip()
        key = _normalize_fa(term)
        if len(key) < 2 or key in seen:
            continue
        seen.add(key)
        cleaned.append(term[:100])
        if len(cleaned) >= 180:
            break
    return "واژگان تخصصی قطعات و خودرو: " + "، ".join(cleaned)


def _transcribe_local_sync(audio_path, prompt=""):
    model = _get_local_whisper_model()
    segments, _info = model.transcribe(
        audio_path,
        language="fa",
        task="transcribe",
        initial_prompt=prompt or None,
        beam_size=5,
        vad_filter=True,
        condition_on_previous_text=False,
    )
    return re.sub(r"\s+", " ", " ".join(segment.text.strip() for segment in segments)).strip()[:4000]


async def _transcribe_audio(audio_path, audio_mime, db):
    """Use configured hosted transcription when available, then local CPU Whisper as fallback."""
    plugin_row = await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name == "voice_assistant"))
    plugin_config = decrypt_config(plugin_row.encrypted_config) if plugin_row else {}
    key = str(plugin_config.get("api_key") or os.getenv("VOICE_AI_API_KEY", "")).strip()
    if not audio_path or not Path(audio_path).is_file():
        return ""
    prompt = await _build_voice_vocabulary(db)
    if key:
        import httpx
        base = str(plugin_config.get("base_url") or os.getenv("VOICE_AI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
        model = str(plugin_config.get("transcription_model") or "whisper-1").strip()
        try:
            with open(audio_path, "rb") as audio_file:
                async with httpx.AsyncClient(timeout=45) as client:
                    response = await client.post(base + "/audio/transcriptions",
                        headers={"Authorization": "Bearer " + key},
                        data={"model": model, "language": "fa", "prompt": prompt[:900]},
                        files={"file": (Path(audio_path).name, audio_file, audio_mime or "application/octet-stream")})
            response.raise_for_status()
            hosted_text = re.sub(r"\s+", " ", str(response.json().get("text") or "")).strip()[:4000]
            if hosted_text:
                return hosted_text
        except Exception:
            # Local Whisper is the fallback when the hosted API is unavailable or misconfigured.
            pass
    try:
        import asyncio
        text = await asyncio.to_thread(_transcribe_local_sync, str(audio_path), prompt)
        return re.sub(r"\s+", " ", str(text or "")).strip()[:4000]
    except Exception as exc:
        logging.getLogger(__name__).exception("Local Whisper transcription failed")
        raise RuntimeError(f"Local Whisper failed ({type(exc).__name__}).") from exc


async def _interpret_request(text, db):
    local = _local_interpret(text)
    plugin_row = await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name == "voice_assistant"))
    plugin_config = decrypt_config(plugin_row.encrypted_config) if plugin_row else {}
    key = str(plugin_config.get("api_key") or os.getenv("VOICE_AI_API_KEY", "")).strip()
    model = str(plugin_config.get("model") or os.getenv("VOICE_AI_MODEL", "")).strip()
    if not key or not model:
        return local
    import httpx
    base = str(plugin_config.get("base_url") or os.getenv("VOICE_AI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
    system = ("درخواست فارسی قطعه‌یابی را به JSON تبدیل کن. هیچ قیمت یا موجودی نساز. "
              "فقط فیلدهای search_terms و vehicle_terms به صورت آرایه و year به صورت رشته یا null بده. "
              "واژه‌های هم‌معنی و نام‌های احتمالی قطعه را استخراج کن.")
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.post(base + "/chat/completions",
                headers={"Authorization": "Bearer " + key},
                json={"model": model, "temperature": 0, "response_format": {"type":"json_object"},
                      "messages":[{"role":"system","content":system},{"role":"user","content":text}]})
            response.raise_for_status()
            parsed = json.loads(response.json()["choices"][0]["message"]["content"])
            terms = parsed.get("search_terms", [])
            vehicles = parsed.get("vehicle_terms", [])
            if not isinstance(terms,list) or not isinstance(vehicles,list): return local
            return {"search_terms":list(dict.fromkeys([str(x)[:80] for x in terms if str(x).strip()] + local["search_terms"]))[:32],
                    "vehicle_terms":list(dict.fromkeys([str(x)[:80] for x in vehicles if str(x).strip()] + local["vehicle_terms"]))[:12],
                    "year":str(parsed.get("year") or local["year"])[:8] if parsed.get("year") or local["year"] else None,
                    "engine":"api"}
    except Exception:
        return local



async def _publish_voice_transcription(tracking_code: str):
    """Publish a durable transcription task; the API never runs Whisper inline."""
    import aio_pika
    broker_url = os.getenv("RABBITMQ_URL", "").strip()
    if not broker_url:
        raise RuntimeError("RABBITMQ_URL is not configured")
    connection = await aio_pika.connect_robust(broker_url, timeout=5)
    try:
        channel = await connection.channel(publisher_confirms=True)
        queue = await channel.declare_queue("voice.transcription", durable=True)
        message = aio_pika.Message(
            body=tracking_code.encode("ascii"),
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            content_type="text/plain",
            message_id=tracking_code,
        )
        await channel.default_exchange.publish(message, routing_key=queue.name, mandatory=True)
    finally:
        await connection.close()


def _authenticated_user_id(request: Request):
    """Return the authenticated user id when a valid bearer token is supplied."""
    authorization = request.headers.get("authorization", "")
    if not authorization.lower().startswith("bearer "):
        return None
    try:
        return int(decode_access(authorization.split(" ", 1)[1])["sub"])
    except Exception:
        return None


def _owns_voice_request(request: Request, row: VoicePartRequest) -> bool:
    """Native apps authenticate by bearer token; guests use the browser cookie."""
    user_id = _authenticated_user_id(request)
    if row.user_id is not None:
        return user_id == row.user_id
    guest_id = request.cookies.get("statour_guest_id")
    return bool(guest_id and guest_id == row.guest_id)

def _out(row):
    return {"tracking_code": row.tracking_code, "transcript": row.transcript, "vehicle": row.vehicle,
            "status": row.status, "results": json.loads(row.result_json or "[]"),
            "transcription_error": row.transcription_error,
            "audio_saved": bool(row.audio_path), "audio_expires_at": row.audio_expires_at.isoformat() if row.audio_expires_at else None,
            "created_at": row.created_at.isoformat() if row.created_at else None}

@router.post("/requests/transcribe")
async def transcribe_voice_draft(request: Request, audio: UploadFile = File(...), db: AsyncSession = Depends(get_db), _limit=Depends(check_limit)):
    """Queue a voice-only draft and return immediately with a tracking code."""
    mime = (audio.content_type or "").split(";")[0].lower()
    if mime not in ALLOWED_AUDIO:
        raise HTTPException(415, "قالب فایل صوتی پشتیبانی نمی‌شود.")
    payload = await audio.read(MAX_AUDIO_BYTES + 1)
    if not payload or len(payload) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "حجم پیام صوتی باید کمتر از ۱۲ مگابایت باشد.")
    ext = {"audio/webm":"webm","audio/ogg":"ogg","audio/mp4":"m4a","audio/mpeg":"mp3","audio/wav":"wav","audio/x-wav":"wav"}[mime]
    guest_id = request.cookies.get("statour_guest_id") or str(uuid.uuid4())
    user_id = _authenticated_user_id(request)
    tracking = str(uuid.uuid4())
    draft_path = VOICE_DIR / (tracking + "." + ext)
    draft_path.write_bytes(payload)
    retention_row = await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name == "voice_assistant"))
    retention_config = decrypt_config(retention_row.encrypted_config) if retention_row else {}
    retention_days = max(1, min(3650, int(retention_config.get("retention_days", 30))))
    row = VoicePartRequest(
        tracking_code=tracking, guest_id=guest_id, user_id=user_id, transcript="", vehicle="", status="QUEUED",
        result_json="[]", audio_path=str(draft_path), audio_mime=mime,
        audio_expires_at=datetime.utcnow() + timedelta(days=retention_days),
    )
    db.add(row)
    await db.commit()
    try:
        await _publish_voice_transcription(tracking)
    except Exception as exc:
        logging.getLogger(__name__).exception("Could not enqueue voice draft transcription")
        row.status = "REVIEW"
        row.transcription_error = "صف پردازش صوت در دسترس نیست؛ لطفاً کمی بعد دوباره تلاش کنید."
        await db.commit()
        raise HTTPException(503, "صف پردازش صوت موقتاً در دسترس نیست.") from exc
    response = JSONResponse({"tracking_code": tracking, "status": "QUEUED"}, status_code=202)
    response.set_cookie("statour_guest_id", guest_id, max_age=31536000, httponly=True,
                        secure=not os.getenv("DEBUG", "true").lower() == "true", samesite="lax")
    return response


def _search_term_groups(text):
    """Return ANDed concept groups; synonyms are ORed only inside their own group."""
    normalized = _normalize_fa(text)
    normalized = re.sub(r"[،,؛;.!؟?]", " ", normalized)
    groups = []
    consumed = []
    for canonical, aliases in LOCAL_SYNONYMS.items():
        variants = [canonical] + [a for a in aliases if _normalize_fa(a) not in {"روغن", "کمک", "صفحه", "دیسک", "belt", "sensor"}]
        matched = [v for v in variants if _normalize_fa(v) in normalized]
        if matched:
            groups.append(list(dict.fromkeys(_normalize_fa(v) for v in variants if len(_normalize_fa(v)) >= 2)))
            consumed.extend(matched)
    model_words = {"ال", "نود", "l90", "۹۰", "90", "۲۰۶", "206", "۲۰۷", "207", "۴۰۵", "405",
                   "پژو", "پارس", "سمند", "دنا", "تیبا", "ساینا", "کوییک", "پراید", "شاهین",
                   "مگان", "ساندرو", "رانا", "تندر", "تندر۹۰", "تندر ۹۰"}
    tokens = [x for x in re.findall(r"[\w\u0600-\u06FF-]{2,}", normalized)
              if x not in LOCAL_STOPWORDS and x not in model_words]
    for token in tokens:
        if any(token in _normalize_fa(v).split() for v in consumed):
            continue
        if any(token in group for group in groups):
            continue
        groups.append([token])
    return groups


def _group_predicate(group, fields):
    return or_(*(field.ilike(f"%{term}%") for term in group for field in fields))


async def _match_vehicle_mentions(text, db):
    """Resolve spoken vehicle names against every active vehicle in the catalog."""
    digit_map = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    normalized = _normalize_fa(text).translate(digit_map)
    rows = (await db.scalars(select(Vehicle).where(Vehicle.is_active.is_(True)))).all()
    matches = {}
    for vehicle in rows:
        brand = _normalize_fa(vehicle.brand)
        model = _normalize_fa(vehicle.model)
        candidates = [f"{brand} {model}"] if brand and model else []
        if model and len(model) >= 2:
            candidates.append(model)
        aliases = re.split(r"[,،;؛|/\n]+", str(vehicle.aliases or ""))
        candidates.extend(_normalize_fa(alias) for alias in aliases if len(_normalize_fa(alias)) >= 2)
        for candidate in candidates:
            candidate = candidate.translate(digit_map)
            if candidate and re.search(r"(?<![\w])" + re.escape(candidate) + r"(?![\w])", normalized):
                matches[vehicle.id] = vehicle
                break
    return list(matches.values())


def _remove_vehicle_mentions(text, vehicles):
    """Remove recognized vehicle labels so they don't become fake part-name filters."""
    digit_map = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    cleaned = _normalize_fa(text).translate(digit_map)
    for vehicle in vehicles:
        labels = [f"{vehicle.brand} {vehicle.model}", vehicle.model]
        labels.extend(re.split(r"[,،;؛|/\n]+", str(vehicle.aliases or "")))
        for label in sorted((str(x).strip() for x in labels if str(x).strip()), key=len, reverse=True):
            normalized_label = _normalize_fa(label).translate(digit_map)
            if len(normalized_label) >= 2:
                cleaned = re.sub(re.escape(normalized_label), " ", cleaned, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", cleaned).strip()


async def _execute_voice_search(row, text, db):
    try:
        matched_vehicles = await _match_vehicle_mentions(" ".join(filter(None, [text, row.vehicle])), db)
        part_search_text = _remove_vehicle_mentions(text, matched_vehicles)
        groups = _search_term_groups(part_search_text)
        if not groups:
            row.result_json = "[]"
            row.status = "NO_RESULTS"
            await db.commit()
            return row

        part_fields = (Part.name, Part.oem, Part.brand, Part.category, Part.description, Part.technical_specs)
        part_filter = and_(*(_group_predicate(group, part_fields) for group in groups))
        vehicle_fitment_verified = {}
        if matched_vehicles:
            fitment_rows = (await db.execute(
                select(VehiclePartFitment.part_id, VehiclePartFitment.verified)
                .where(VehiclePartFitment.vehicle_id.in_([vehicle.id for vehicle in matched_vehicles]))
            )).all()
            for fitment_part_id, is_verified in fitment_rows:
                vehicle_fitment_verified[int(fitment_part_id)] = bool(is_verified)
            # Apply vehicle compatibility when the catalog has fitment records.
            # If none are recorded, preserve the normal search rather than hiding all parts.
            if vehicle_fitment_verified:
                part_filter = and_(part_filter, Part.id.in_(list(vehicle_fitment_verified)))
        if matched_vehicles and not row.vehicle:
            row.vehicle = "، ".join(dict.fromkeys(f"{v.brand} {v.model}".strip() for v in matched_vehicles))[:200]
        parts = (await db.scalars(
            select(Part).where(Part.active == True, part_filter)
            .order_by(Part.stock.desc(), Part.id.desc()).limit(60)
        )).all()

        part_ids = [p.id for p in parts]
        offer_map, supplier_map = {}, {}
        if part_ids:
            offer_rows = (await db.execute(
                select(MarketplaceOffer, MarketplaceStore)
                .join(MarketplaceStore, MarketplaceStore.id == MarketplaceOffer.store_id)
                .where(MarketplaceOffer.part_id.in_(part_ids), MarketplaceOffer.is_active == True,
                       MarketplaceOffer.stock > 0, MarketplaceStore.status == "APPROVED").limit(80)
            )).all()
            for offer, store in offer_rows:
                offer_map.setdefault(offer.part_id, []).append({
                    "store_name": store.name, "city": store.city,
                    "price": float(offer.price) if offer.price and float(offer.price) > 0 else None,
                    "stock": offer.stock, "warranty": offer.warranty, "delivery_days": offer.delivery_days,
                    "offer_id": offer.id, "store_slug": store.slug, "source": "marketplace"
                })
            supplier_rows = (await db.scalars(
                select(MarketPrice).where(MarketPrice.part_id.in_(part_ids))
                .order_by(MarketPrice.checked_at.desc().nullslast()).limit(100)
            )).all()
            for source in supplier_rows:
                supplier_map.setdefault(source.part_id, []).append({
                    "store_name": source.store_name, "url": source.url,
                    "price": float(source.competitor_price) if source.competitor_price is not None else None,
                    "currency": source.currency, "availability": source.availability,
                    "verified": source.verified,
                    "checked_at": source.checked_at.isoformat() if source.checked_at else None,
                    "status": source.status
                })

        def relevance(item, fields):
            values = [_normalize_fa(value) for value in fields if value]
            score = 0
            for group in groups:
                matches = [term for term in group if any(term in value for value in values)]
                if not matches:
                    return 0
                score += max(12 if term == values[0] else 8 for term in matches)
            return score

        found = []
        for part in parts:
            score = relevance(part, (part.name, part.oem, part.brand, part.category,
                                     part.description, part.technical_specs))
            if score:
                found.append({
                    "part_id": part.id, "name": part.name, "oem": part.oem, "brand": part.brand,
                    "category": part.category,
                    "price": float(part.price) if part.price and float(part.price) > 0 else None,
                    "stock": part.stock, "source": "statour_catalog", "match_score": score,
                    "offers": offer_map.get(part.id, []), "supplier_sources": supplier_map.get(part.id, []),
                    "vehicle_matches": [f"{v.brand} {v.model}".strip() for v in matched_vehicles],
                    "vehicle_compatibility_verified": vehicle_fitment_verified.get(part.id)
                })

        product_fields = (MarketplaceProduct.title, MarketplaceProduct.category, MarketplaceProduct.brand,
                          MarketplaceProduct.oem, MarketplaceProduct.description)
        product_filter = and_(*(_group_predicate(group, product_fields) for group in groups))
        product_rows = (await db.execute(
            select(MarketplaceProduct, MarketplaceStore)
            .join(MarketplaceStore, MarketplaceStore.id == MarketplaceProduct.store_id)
            .where(MarketplaceProduct.status == "ACTIVE", MarketplaceProduct.stock > 0,
                   MarketplaceStore.status == "APPROVED", product_filter)
            .order_by(MarketplaceProduct.updated_at.desc()).limit(40)
        )).all()
        existing = {str(item["name"]).casefold() for item in found}
        for product, store in product_rows:
            if product.title.casefold() in existing:
                continue
            score = relevance(product, (product.title, product.category, product.brand,
                                        product.oem, product.description))
            if not score:
                continue
            found.append({
                "part_id": -product.id, "name": product.title, "oem": product.oem,
                "brand": product.brand, "category": product.category,
                "price": float(product.price) if product.price and float(product.price) > 0 else None,
                "stock": product.stock, "source": "marketplace_product", "match_score": score,
                "offers": [{"offer_id": product.id, "store_name": store.name, "city": store.city,
                            "price": float(product.price) if product.price and float(product.price) > 0 else None,
                            "stock": product.stock, "warranty": product.warranty,
                            "store_slug": store.slug, "source": "marketplace_product"}],
                "supplier_sources": [],
                "vehicle_matches": [f"{v.brand} {v.model}".strip() for v in matched_vehicles],
                "vehicle_compatibility_verified": None
            })
            existing.add(product.title.casefold())

        found.sort(key=lambda item: (item["match_score"], int(item.get("stock") or 0)), reverse=True)
        row.result_json = json.dumps(found[:40], ensure_ascii=False)
        row.status = "FOUND" if found else "NO_RESULTS"
        row.transcription_error = None
        await db.commit()
    except Exception as exc:
        await db.rollback()
        row = await db.get(VoicePartRequest, row.id)
        if row:
            row.status = "REVIEW"
            row.result_json = "[]"
            row.transcription_error = f"جست‌وجوی قطعات با خطا روبه‌رو شد ({type(exc).__name__})."
            await db.commit()
    return row

@router.post("/requests")
async def create_voice_request(request: Request, transcript: str = Form(""), vehicle: str = Form(""), audio_duration_ms: int = Form(0),
                               audio: UploadFile | None = File(None), db: AsyncSession = Depends(get_db), _limit=Depends(check_limit)):
    """Create a pending voice request. Catalog search waits for explicit customer confirmation."""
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
    initial_status = "QUEUED" if len(text) < 3 and audio_path else "REVIEW"
    row = VoicePartRequest(tracking_code=tracking, guest_id=guest_id, user_id=user_id, transcript=text,
        vehicle=vehicle.strip()[:200], status=initial_status, result_json="[]", audio_path=audio_path, audio_mime=audio_mime,
        audio_duration_ms=duration, audio_expires_at=datetime.utcnow()+timedelta(days=retention_days) if audio_path else None)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    if initial_status == "QUEUED":
        try:
            await _publish_voice_transcription(tracking)
        except Exception as exc:
            logging.getLogger(__name__).exception("Could not enqueue voice transcription")
            row.status = "REVIEW"
            row.transcription_error = "صف پردازش صوت در دسترس نیست؛ لطفاً کمی بعد دوباره تلاش کنید."
            await db.commit()
            raise HTTPException(503, "صف پردازش صوت موقتاً در دسترس نیست.") from exc
    response = JSONResponse(_out(row), status_code=202 if initial_status == "QUEUED" else 200)
    response.set_cookie("statour_guest_id", guest_id, max_age=31536000, httponly=True, secure=not os.getenv("DEBUG","true").lower()=="true", samesite="lax")
    return response


@router.patch("/requests/{tracking_code}")
async def edit_voice_request(tracking_code: str, request: Request, data: dict, db: AsyncSession = Depends(get_db)):
    row = await db.scalar(select(VoicePartRequest).where(VoicePartRequest.tracking_code == tracking_code))
    if not row or not _owns_voice_request(request, row):
        raise HTTPException(404, "درخواست پیدا نشد.")
    if row.status != "REVIEW":
        raise HTTPException(409, "ویرایش فقط پیش از تأیید جست‌وجو امکان‌پذیر است.")
    text = re.sub(r"\s+", " ", str(data.get("transcript") or "").strip())[:4000]
    if len(text) < 3:
        raise HTTPException(422, "متن درخواست باید حداقل ۳ نویسه باشد.")
    row.transcript = text
    row.transcription_error = None
    await db.commit()
    return _out(row)


@router.post("/requests/{tracking_code}/confirm")
async def confirm_voice_request(tracking_code: str, request: Request, data: dict, db: AsyncSession = Depends(get_db)):
    row = await db.scalar(select(VoicePartRequest).where(VoicePartRequest.tracking_code == tracking_code))
    if not row or not _owns_voice_request(request, row):
        raise HTTPException(404, "درخواست پیدا نشد.")
    if row.status != "REVIEW":
        raise HTTPException(409, "این درخواست قبلاً تأیید یا پردازش شده است.")
    text = re.sub(r"\s+", " ", str(data.get("transcript") or row.transcript or "").strip())[:4000]
    if len(text) < 3:
        raise HTTPException(422, "ابتدا متن درخواست را اصلاح کنید.")
    row.transcript = text
    row.transcription_error = None
    row.status = "SEARCHING"
    await db.commit()
    row = await _execute_voice_search(row, text, db)
    return _out(row)

@router.get("/requests/{tracking_code}")
async def get_voice_request(tracking_code: str, request: Request, db: AsyncSession = Depends(get_db)):
    row = await db.scalar(select(VoicePartRequest).where(VoicePartRequest.tracking_code == tracking_code))
    if not row: raise HTTPException(404, "درخواست پیدا نشد.")
    if not _owns_voice_request(request, row):
        raise HTTPException(404, "درخواست پیدا نشد.")
    return _out(row)

@router.post("/requests/{tracking_code}/refer")
async def refer_voice_request(tracking_code: str, request: Request, db: AsyncSession = Depends(get_db)):
    row = await db.scalar(select(VoicePartRequest).where(VoicePartRequest.tracking_code == tracking_code))
    if not row or not _owns_voice_request(request, row):
        raise HTTPException(404, "درخواست پیدا نشد.")
    if row.status != "NO_RESULTS":
        raise HTTPException(409, "ارجاع فقط پس از جست‌وجوی بدون نتیجه امکان‌پذیر است.")
    row.status = "REFERRED"
    await db.commit()
    return _out(row)


@router.get("/requests/{tracking_code}/audio")
async def play_voice_request(tracking_code: str, request: Request, db: AsyncSession = Depends(get_db)):
    row = await db.scalar(select(VoicePartRequest).where(VoicePartRequest.tracking_code == tracking_code))
    if not row or not _owns_voice_request(request, row) or not row.audio_path or not Path(row.audio_path).is_file():
        raise HTTPException(404, "فایل صوتی در دسترس نیست.")
    return FileResponse(row.audio_path, media_type=row.audio_mime)

@router.get("/admin/config")
async def voice_admin_config(user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    row = await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name == "voice_assistant"))
    config = decrypt_config(row.encrypted_config) if row else {}
    return {"retention_days": int(config.get("retention_days",30)), "ai_enabled": bool(config.get("api_key") and config.get("model")), "ai_model": config.get("model", ""), "ai_vision_model": config.get("vision_model", ""), "ai_base_url": config.get("base_url", "https://api.openai.com/v1")}

@router.put("/admin/config")
async def save_voice_admin_config(data: dict, user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    try: days = int(data.get("retention_days",30))
    except (TypeError,ValueError): raise HTTPException(422,"مدت بایگانی معتبر نیست.")
    if days < 1 or days > 3650: raise HTTPException(422,"مدت بایگانی باید بین ۱ تا ۳۶۵۰ روز باشد.")
    row = await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name == "voice_assistant"))
    config = decrypt_config(row.encrypted_config) if row else {}
    api_key = data.get("api_key")
    if api_key is not None and str(api_key).strip():
        config["api_key"] = str(api_key).strip()[:500]
    model = data.get("model")
    if model is not None: config["model"] = str(model).strip()[:120]
    vision_model = data.get("vision_model")
    if vision_model is not None: config["vision_model"] = str(vision_model).strip()[:120]
    base_url = data.get("base_url")
    if base_url is not None: config["base_url"] = str(base_url).strip()[:300]
    config["retention_days"] = days
    if row: row.encrypted_config = encrypt_config(config); row.updated_by = user.id; row.enabled = True
    else: db.add(PluginConfiguration(name="voice_assistant",encrypted_config=encrypt_config(config),enabled=True,updated_by=user.id))
    rows = (await db.scalars(select(VoicePartRequest).where(VoicePartRequest.audio_path != ""))).all()
    for item in rows:
        item.audio_expires_at = item.created_at + timedelta(days=days)
    await db.commit()
    return {"retention_days":days, "ai_enabled": bool(config.get("api_key") and config.get("model"))}


@router.patch("/admin/requests/{request_id}")
async def update_voice_request(request_id: int, data: dict, user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    row = await db.get(VoicePartRequest, request_id)
    if not row: raise HTTPException(404, "درخواست پیدا نشد.")
    status = str(data.get("status", row.status)).upper()
    if status not in {"SEARCHING","FOUND","REFERRED","REVIEW","RESOLVED","NO_RESULTS"}:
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
    if status not in {"SEARCHING","FOUND","REFERRED","REVIEW","RESOLVED","NO_RESULTS"}:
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

@router.delete("/admin/requests/{request_id}")
async def delete_voice_request(request_id: int, user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    row = await db.get(VoicePartRequest, request_id)
    if not row:
        raise HTTPException(404, "درخواست پیدا نشد.")
    audio_deleted = bool(row.audio_path)
    # Only delete files inside the configured private voice directory.
    if row.audio_path:
        audio_path = Path(row.audio_path)
        try:
            resolved_path = audio_path.resolve(strict=False)
            voice_root = VOICE_DIR.resolve()
            if resolved_path != voice_root and voice_root not in resolved_path.parents:
                raise HTTPException(409, "مسیر فایل صوتی خارج از فضای مجاز بایگانی است؛ رکورد حذف نشد.")
            resolved_path.unlink(missing_ok=True)
        except HTTPException:
            raise
        except OSError:
            raise HTTPException(500, "حذف فایل صوتی انجام نشد؛ رکورد برای جلوگیری از حذف ناقص نگه داشته شد.")
    await db.delete(row)
    await db.commit()
    return {"deleted": True, "id": request_id, "audio_deleted": audio_deleted}



async def cleanup_voice_audio():
    from ..db import SessionLocal
    async with SessionLocal() as db:
        rows = (await db.scalars(select(VoicePartRequest).where(VoicePartRequest.audio_path != "", VoicePartRequest.audio_expires_at <= datetime.utcnow()))).all()
        for row in rows:
            try: Path(row.audio_path).unlink(missing_ok=True)
            except OSError: continue
            row.audio_path = ""
        await db.commit()



def warmup_voice_model():
    """Compatibility hook used by the application startup scheduler."""
    try:
        _get_local_whisper_model()
    except Exception:
        logging.getLogger(__name__).exception("Whisper background warmup failed")
