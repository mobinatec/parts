import json
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, File, UploadFile
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import get_db
from ..core.deps import current_user, require_roles
from ..models import Notification, User
from ..integrations import send_sms_event, get_plugin

router = APIRouter(tags=["Customer retention"])
admin = Depends(require_roles("ADMIN", "SUPER_ADMIN"))

@router.post("/admin/marketing/images")
async def upload_marketing_image(file: UploadFile = File(...), user=Depends(require_roles("ADMIN", "SUPER_ADMIN"))):
    """Store a validated campaign image in the public uploads area."""
    allowed = {
        "image/jpeg": (".jpg", lambda data: data.startswith(b"\xff\xd8\xff")),
        "image/png": (".png", lambda data: data.startswith(b"\x89PNG\r\n\x1a\n")),
        "image/webp": (".webp", lambda data: data.startswith(b"RIFF") and data[8:12] == b"WEBP"),
    }
    content_type = (file.content_type or "").lower()
    if content_type not in allowed:
        raise HTTPException(415, "فقط تصویرهای JPG، PNG و WebP پشتیبانی می‌شوند")
    data = await file.read(5 * 1024 * 1024 + 1)
    if not data or len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "حداکثر حجم مجاز تصویر ۵ مگابایت است")
    extension, validator = allowed[content_type]
    if not validator(data):
        raise HTTPException(415, "محتوای فایل با نوع تصویر اعلام‌شده مطابقت ندارد")
    upload_root = Path(os.getenv("UPLOAD_DIR", str(Path(__file__).resolve().parents[2] / "uploads")))
    target_dir = upload_root / "marketing"
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid4().hex}{extension}"
    (target_dir / filename).write_bytes(data)
    return {"url": f"/uploads/marketing/{filename}", "content_type": content_type, "size": len(data)}

@router.get("/marketing/preferences")
async def get_preferences(user=Depends(current_user), db: AsyncSession=Depends(get_db)):
    row = (await db.execute(text("""
        SELECT marketing_opt_in, push_opt_in, sms_opt_in, quiet_start, quiet_end
        FROM marketing_preferences WHERE user_id=:uid
    """), {"uid": user.id})).mappings().first()
    if not row:
        return {"marketing_opt_in": False, "push_opt_in": False, "sms_opt_in": False,
                "quiet_start": "21:00", "quiet_end": "09:00"}
    return dict(row)

@router.put("/marketing/preferences")
async def update_preferences(payload: dict, user=Depends(current_user), db: AsyncSession=Depends(get_db)):
    allowed = {"marketing_opt_in", "push_opt_in", "sms_opt_in", "quiet_start", "quiet_end"}
    values = {k: payload[k] for k in allowed if k in payload}
    if not values:
        raise HTTPException(422, "تنظیماتی برای ذخیره ارسال نشده است")
    if any(k in values and not isinstance(values[k], bool) for k in ("marketing_opt_in", "push_opt_in", "sms_opt_in")):
        raise HTTPException(422, "وضعیت رضایت باید روشن یا خاموش باشد")
    if values.get("marketing_opt_in") is False:
        values["push_opt_in"] = False
        values["sms_opt_in"] = False
    current = (await db.execute(text("SELECT user_id FROM marketing_preferences WHERE user_id=:uid"), {"uid": user.id})).first()
    defaults = {"marketing_opt_in": False, "push_opt_in": False, "sms_opt_in": False,
                "quiet_start": "21:00", "quiet_end": "09:00"}
    defaults.update(values)
    await db.execute(text("""
        INSERT INTO marketing_preferences(user_id, marketing_opt_in, push_opt_in, sms_opt_in, quiet_start, quiet_end, updated_at)
        VALUES (:uid, :marketing_opt_in, :push_opt_in, :sms_opt_in, :quiet_start, :quiet_end, NOW())
        ON CONFLICT(user_id) DO UPDATE SET marketing_opt_in=EXCLUDED.marketing_opt_in,
        push_opt_in=EXCLUDED.push_opt_in, sms_opt_in=EXCLUDED.sms_opt_in,
        quiet_start=EXCLUDED.quiet_start, quiet_end=EXCLUDED.quiet_end, updated_at=NOW()
    """), {"uid": user.id, **defaults})
    if not defaults["marketing_opt_in"] or not defaults["push_opt_in"]:
        await db.execute(text("UPDATE marketing_devices SET active=FALSE, updated_at=NOW() WHERE user_id=:uid"), {"uid": user.id})
    await db.commit()
    return {"ok": True, **defaults}

@router.post("/marketing/devices")
async def register_device(payload: dict, user=Depends(current_user), db: AsyncSession=Depends(get_db)):
    token = str(payload.get("token") or "").strip()
    platform = str(payload.get("platform") or "").upper()
    if len(token) < 20 or len(token) > 4096 or platform not in {"ANDROID", "WEB", "IOS"}:
        raise HTTPException(422, "شناسه دستگاه یا نوع پلتفرم معتبر نیست")
    pref = (await db.execute(text("SELECT marketing_opt_in, push_opt_in FROM marketing_preferences WHERE user_id=:uid"), {"uid": user.id})).first()
    if not pref or not pref[0] or not pref[1]:
        raise HTTPException(403, "برای فعال‌سازی اعلان تبلیغاتی، ابتدا رضایت ارسال اعلان را فعال کنید")
    await db.execute(text("""
        INSERT INTO marketing_devices(user_id, token, platform, active, updated_at)
        VALUES (:uid, :token, :platform, TRUE, NOW())
        ON CONFLICT(token) DO UPDATE SET user_id=EXCLUDED.user_id, platform=EXCLUDED.platform, active=TRUE, updated_at=NOW()
    """), {"uid": user.id, "token": token, "platform": platform})
    await db.commit()
    return {"ok": True}

@router.delete("/marketing/devices")
async def unregister_device(payload: dict, user=Depends(current_user), db: AsyncSession=Depends(get_db)):
    token = str(payload.get("token") or "").strip()
    await db.execute(text("UPDATE marketing_devices SET active=FALSE, updated_at=NOW() WHERE user_id=:uid AND token=:token"),
                     {"uid": user.id, "token": token})
    await db.commit()
    return {"ok": True}

@router.post("/marketing/events")
async def track_event(payload: dict, user=Depends(current_user), db: AsyncSession=Depends(get_db)):
    event = str(payload.get("event") or "").upper()
    if event not in {"PAGE_VIEW", "PRODUCT_VIEW", "SEARCH", "ADD_TO_CART", "REMOVE_FROM_CART", "CHECKOUT_STARTED", "PURCHASE", "FAVORITE"}:
        raise HTTPException(422, "نوع رویداد معتبر نیست")
    metadata = payload.get("metadata") or {}
    if not isinstance(metadata, dict):
        raise HTTPException(422, "اطلاعات رویداد معتبر نیست")
    await db.execute(text("""
        INSERT INTO customer_events(user_id, event, entity_id, metadata, created_at)
        VALUES (:uid, :event, :entity_id, CAST(:metadata AS JSONB), NOW())
    """), {"uid": user.id, "event": event, "entity_id": str(payload.get("entity_id") or "")[:100],
           "metadata": json.dumps(metadata, ensure_ascii=False)[:4000]})
    await db.commit()
    return {"ok": True}

@router.get("/admin/marketing/overview")
async def marketing_overview(user=admin, db: AsyncSession=Depends(get_db)):
    stats = (await db.execute(text("""
        SELECT (SELECT COUNT(*) FROM users WHERE role='CUSTOMER' AND is_active=TRUE) AS customers,
        (SELECT COUNT(*) FROM marketing_preferences WHERE marketing_opt_in=TRUE) AS opted_in,
        (SELECT COUNT(*) FROM marketing_devices WHERE active=TRUE) AS devices,
        (SELECT COUNT(*) FROM marketing_campaigns) AS campaigns,
        (SELECT COUNT(*) FROM customer_events WHERE created_at > NOW()-INTERVAL '30 days') AS events
    """))).mappings().one()
    return dict(stats)

@router.get("/admin/marketing/campaigns")
async def list_campaigns(user=admin, db: AsyncSession=Depends(get_db)):
    rows = (await db.execute(text("""
        SELECT c.*, (SELECT COUNT(*) FROM marketing_deliveries d WHERE d.campaign_id=c.id) AS recipients,
        (SELECT COUNT(*) FROM marketing_deliveries d WHERE d.campaign_id=c.id AND d.status='SENT') AS sent
        FROM marketing_campaigns c ORDER BY c.created_at DESC LIMIT 100
    """))).mappings().all()
    return [dict(r) for r in rows]

@router.post("/admin/marketing/campaigns")
async def create_campaign(payload: dict, user=admin, db: AsyncSession=Depends(get_db)):
    title = str(payload.get("title") or "").strip()[:160]
    body = str(payload.get("body") or "").strip()[:20000]
    channel = str(payload.get("channel") or "IN_APP").upper()
    campaign_type = str(payload.get("campaign_type") or "PROMOTION").upper()
    channels = [str(x).upper() for x in (payload.get("channels") or ([channel] if channel != "ALL" else ["IN_APP","PUSH","SMS"]))]
    channels = list(dict.fromkeys(channels))
    delivery_mode = str(payload.get("delivery_mode") or "FALLBACK").upper()
    segment = str(payload.get("segment") or "ALL").upper()
    if not title or not body:
        raise HTTPException(422, "عنوان و متن کمپین الزامی است")
    if channel not in {"IN_APP", "SMS", "PUSH", "ALL"} or not channels or any(x not in {"IN_APP","SMS","PUSH"} for x in channels) or delivery_mode not in {"FALLBACK","ALL"} or campaign_type not in {"PROMOTION","PRODUCT","FESTIVAL","SPECIAL_OFFER","PRICE_DROP","BACK_IN_STOCK","CART_RECOVERY","WINBACK","ANNOUNCEMENT"}:
        raise HTTPException(422, "کانال ارسال معتبر نیست")
    if segment not in {"ALL", "NEW", "INACTIVE", "BUYERS", "CART_ABANDONED", "INTERESTED"}:
        raise HTTPException(422, "گروه مشتریان معتبر نیست")
    coupon_code = str(payload.get("coupon_code") or "").strip().upper()[:40]
    if coupon_code:
        coupon = (await db.execute(text("SELECT code FROM store_coupons WHERE code=:code AND is_active=TRUE AND (expires_at IS NULL OR expires_at>NOW())"),
                                   {"code": coupon_code})).first()
        if not coupon:
            raise HTTPException(422, "کد تخفیف فعال و معتبر پیدا نشد")
    await db.execute(text("ALTER TABLE marketing_campaigns ADD COLUMN IF NOT EXISTS campaign_type VARCHAR(32) NOT NULL DEFAULT 'PROMOTION'"))
    result = await db.execute(text("""
        INSERT INTO marketing_campaigns(title, body, campaign_type, channel, channels, delivery_mode, segment, target_url, coupon_code, status, created_by, created_at)
        VALUES (:title, :body, :campaign_type, :channel, CAST(:channels AS JSONB), :delivery_mode, :segment, :target_url, :coupon_code, 'DRAFT', :uid, NOW()) RETURNING id
    """), {"title": title, "body": body, "campaign_type": campaign_type, "channel": channel, "channels": json.dumps(channels), "delivery_mode": delivery_mode, "segment": segment,
           "target_url": str(payload.get("target_url") or "")[:500], "coupon_code": coupon_code, "uid": user.id})
    campaign_id = result.scalar_one()
    await db.commit()
    return {"id": campaign_id, "status": "DRAFT"}

async def _push_fcm(tokens: list[str], title: str, body: str, url: str):
    raw = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
    if not raw:
        encoded = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON_B64", "").strip()
        if encoded:
            import base64
            try:
                raw = base64.b64decode(encoded).decode("utf-8")
            except Exception:
                raw = ""
    if not raw or not tokens:
        return {"sent": 0, "configured": bool(raw)}
    try:
        import firebase_admin
        from firebase_admin import credentials, messaging
        if not firebase_admin._apps:
            credentials_obj = credentials.Certificate(json.loads(raw))
            firebase_admin.initialize_app(credentials_obj)
        message = messaging.MulticastMessage(
            notification=messaging.Notification(title=title, body=body),
            data={"url": url or "/"},
            tokens=tokens[:500]
        )
        result = messaging.send_each_for_multicast(message)
        successful_tokens = [token for token, response in zip(tokens[:500], result.responses) if response.success]
        return {"sent": result.success_count, "failed": result.failure_count, "configured": True, "success_tokens": successful_tokens}
    except Exception as exc:
        return {"sent": 0, "failed": len(tokens), "configured": True, "success_tokens": [], "error": str(exc)[:300]}

@router.put("/admin/marketing/campaigns/{campaign_id}")
async def update_campaign(campaign_id: int, payload: dict, user=admin, db: AsyncSession=Depends(get_db)):
    """Update all editable campaign fields while preserving its delivery history."""
    existing = (await db.execute(text("SELECT id, status FROM marketing_campaigns WHERE id=:id"), {"id": campaign_id})).mappings().first()
    if not existing:
        raise HTTPException(404, "کمپین پیدا نشد")
    title = str(payload.get("title") or "").strip()[:160]
    body = str(payload.get("body") or "").strip()[:20000]
    channel = str(payload.get("channel") or "IN_APP").upper()
    campaign_type = str(payload.get("campaign_type") or "PROMOTION").upper()
    channels = [str(x).upper() for x in (payload.get("channels") or ([channel] if channel != "ALL" else ["IN_APP", "PUSH", "SMS"]))]
    channels = list(dict.fromkeys(channels))
    delivery_mode = str(payload.get("delivery_mode") or "FALLBACK").upper()
    segment = str(payload.get("segment") or "ALL").upper()
    if not title or not body:
        raise HTTPException(422, "عنوان و متن کمپین الزامی است")
    if channel not in {"IN_APP", "SMS", "PUSH", "ALL"} or not channels or any(x not in {"IN_APP", "SMS", "PUSH"} for x in channels) or delivery_mode not in {"FALLBACK", "ALL"} or campaign_type not in {"PROMOTION", "PRODUCT", "FESTIVAL", "SPECIAL_OFFER", "PRICE_DROP", "BACK_IN_STOCK", "CART_RECOVERY", "WINBACK", "ANNOUNCEMENT"}:
        raise HTTPException(422, "اطلاعات کانال یا نوع کمپین معتبر نیست")
    if segment not in {"ALL", "NEW", "INACTIVE", "BUYERS", "CART_ABANDONED", "INTERESTED"}:
        raise HTTPException(422, "گروه مشتریان معتبر نیست")
    coupon_code = str(payload.get("coupon_code") or "").strip().upper()[:40]
    if coupon_code:
        coupon = (await db.execute(text("SELECT code FROM store_coupons WHERE code=:code AND is_active=TRUE AND (expires_at IS NULL OR expires_at>NOW())"), {"code": coupon_code})).first()
        if not coupon:
            raise HTTPException(422, "کد تخفیف فعال و معتبر پیدا نشد")
    await db.execute(text("""
        UPDATE marketing_campaigns
        SET title=:title, body=:body, campaign_type=:campaign_type, channel=:channel,
            channels=CAST(:channels AS JSONB), delivery_mode=:delivery_mode, segment=:segment,
            target_url=:target_url, coupon_code=:coupon_code
        WHERE id=:id
    """), {"id": campaign_id, "title": title, "body": body, "campaign_type": campaign_type,
           "channel": channel, "channels": json.dumps(channels), "delivery_mode": delivery_mode,
           "segment": segment, "target_url": str(payload.get("target_url") or "")[:500],
           "coupon_code": coupon_code})
    await db.commit()
    return {"id": campaign_id, "status": existing["status"], "updated": True}

@router.post("/admin/marketing/campaigns/{campaign_id}/send")
async def send_campaign(campaign_id: int, user=admin, db: AsyncSession=Depends(get_db)):
    campaign = (await db.execute(text("SELECT * FROM marketing_campaigns WHERE id=:id FOR UPDATE"), {"id": campaign_id})).mappings().first()
    if not campaign: raise HTTPException(404, "کمپین پیدا نشد")
    if campaign["status"] == "SENT": raise HTTPException(409, "این کمپین قبلاً ارسال شده است")
    segment = campaign["segment"]
    filters = ["u.role='CUSTOMER'", "u.is_active=TRUE", "COALESCE(p.marketing_opt_in,FALSE)=TRUE"]
    filters.append("u.id NOT IN (SELECT user_id FROM marketing_deliveries WHERE status='SENT' AND created_at > NOW()-INTERVAL '7 days' GROUP BY user_id HAVING COUNT(*) >= 2)")
    if segment == "NEW": filters.append("u.created_at > NOW()-INTERVAL '30 days'")
    elif segment == "INACTIVE": filters.append("u.id NOT IN (SELECT user_id FROM customer_events WHERE created_at > NOW()-INTERVAL '30 days')")
    elif segment == "BUYERS": filters.append("u.id IN (SELECT user_id FROM orders WHERE payment_status='PAID')")
    elif segment == "CART_ABANDONED":
        filters.append("u.id IN (SELECT user_id FROM customer_events WHERE event='ADD_TO_CART' AND created_at > NOW()-INTERVAL '24 hours') AND u.id NOT IN (SELECT user_id FROM orders WHERE payment_status='PAID' AND created_at > NOW()-INTERVAL '24 hours')")
    elif segment == "INTERESTED": filters.append("u.id IN (SELECT user_id FROM customer_events WHERE event='PRODUCT_VIEW' AND created_at > NOW()-INTERVAL '30 days')")
    users = (await db.execute(text("""
        SELECT u.id, u.phone, COALESCE(p.sms_opt_in,FALSE) AS sms_opt_in,
        COALESCE(p.push_opt_in,FALSE) AS push_opt_in
        FROM users u LEFT JOIN marketing_preferences p ON p.user_id=u.id
        WHERE """ + " AND ".join(filters)
    ))).mappings().all()
    try:
        channels = campaign.get("channels") or (["IN_APP","PUSH","SMS"] if campaign["channel"]=="ALL" else [campaign["channel"]])
        if isinstance(channels, str): channels = json.loads(channels)
        # Admin chooses allowed channels; delivery order is selected automatically.
        # Try push first, SMS second, and the in-app inbox as the final fallback.
        priority = {"PUSH": 0, "SMS": 1, "IN_APP": 2}
        channels = sorted(dict.fromkeys(channels), key=lambda item: priority.get(item, 99))
    except Exception: channels = [campaign["channel"]]
    message_body = campaign["body"]
    if campaign.get("coupon_code"): message_body += "\\nکد تخفیف: " + campaign["coupon_code"]
    import re
    plain_message_body = re.sub(r"!\[([^\]]*)\]\(/uploads/marketing/[^)]+\)", r"\1", message_body)
    plain_message_body = re.sub(r"\[([^\]]+)\]\((?:https?://|/)[^)]+\)", r"\1", plain_message_body)
    plain_message_body = plain_message_body.replace("**", "").replace("*", "").replace("~~", "").replace("### ", "").replace("## ", "").replace("# ", "").replace("> ", "").replace(chr(96), "")
    sent_count = 0
    by_channel = {"IN_APP":0,"PUSH":0,"SMS":0}
    failed = 0
    for customer in users:
        delivered = False
        for channel in channels:
            try:
                if channel == "IN_APP":
                    db.add(Notification(user_id=customer["id"], title=campaign["title"], body=message_body, kind="PROMOTION"))
                    await db.flush()
                    by_channel["IN_APP"] += 1
                    delivered = True
                elif channel == "SMS" and customer["sms_opt_in"] and customer["phone"]:
                    active_sms = await get_plugin(db, "sms_active")
                    selected_provider = str(active_sms["config"].get("provider") or "").lower() if active_sms["enabled"] else "melipayamak"
                    sms_provider = await get_plugin(db, selected_provider)
                    if selected_provider == "smsir" and sms_provider["config"].get("sandbox_mode", True):
                        raise RuntimeError("SMS.ir در حالت Sandbox فقط برای کد تأیید است.")
                    await send_sms_event(db, customer["phone"], "marketing_campaign",
                        {"title": campaign["title"], "body": plain_message_body, "url": campaign["target_url"], "coupon_code": campaign.get("coupon_code") or ""},
                        campaign["title"] + "\\n" + plain_message_body)
                    by_channel["SMS"] += 1
                    delivered = True
                elif channel == "PUSH" and customer["push_opt_in"]:
                    tokens = (await db.execute(text("SELECT token FROM marketing_devices WHERE user_id=:uid AND active=TRUE"), {"uid": customer["id"]})).scalars().all()
                    if tokens:
                        result = await _push_fcm(tokens, campaign["title"], plain_message_body, campaign["target_url"])
                        if result.get("sent",0):
                            by_channel["PUSH"] += 1
                            delivered = True
                if delivered and campaign.get("delivery_mode","FALLBACK") != "ALL": break
            except Exception:
                continue
        status = "SENT" if delivered else "FAILED"
        if delivered: sent_count += 1
        else: failed += 1
        await db.execute(text("""
            INSERT INTO marketing_deliveries(campaign_id,user_id,status,created_at)
            VALUES (:cid,:uid,:status,NOW()) ON CONFLICT(campaign_id,user_id) DO NOTHING
        """), {"cid": campaign_id, "uid": customer["id"], "status": status})
    await db.execute(text("UPDATE marketing_campaigns SET status='SENT', sent_at=NOW() WHERE id=:id"), {"id": campaign_id})
    await db.commit()
    return {"campaign_id": campaign_id, "audience": len(users), "sent": sent_count, "failed": failed, "by_channel": by_channel,
            "push": {"configured": bool(os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON") or os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON_B64"))}}

@router.get("/marketing/stock-alerts/{part_id}")
async def get_stock_watch(part_id: int, user=Depends(current_user), db: AsyncSession=Depends(get_db)):
    active = await db.execute(text("SELECT active FROM stock_watches WHERE user_id=:uid AND part_id=:pid"),
                              {"uid": user.id, "pid": part_id})
    row = active.first()
    return {"watching": bool(row and row[0])}

@router.post("/marketing/stock-alerts/{part_id}")
async def create_stock_watch(part_id: int, user=Depends(current_user), db: AsyncSession=Depends(get_db)):
    from ..models import Part
    part = await db.get(Part, part_id)
    if not part or not part.active:
        raise HTTPException(404, "کالا پیدا نشد")
    await db.execute(text("""
        INSERT INTO stock_watches(user_id, part_id, active, created_at)
        VALUES (:uid, :pid, TRUE, NOW())
        ON CONFLICT(user_id, part_id) DO UPDATE SET active=TRUE, created_at=NOW()
    """), {"uid": user.id, "pid": part_id})
    await db.commit()
    return {"ok": True, "watching": True}

@router.delete("/marketing/stock-alerts/{part_id}")
async def remove_stock_watch(part_id: int, user=Depends(current_user), db: AsyncSession=Depends(get_db)):
    await db.execute(text("UPDATE stock_watches SET active=FALSE WHERE user_id=:uid AND part_id=:pid"),
                     {"uid": user.id, "pid": part_id})
    await db.commit()
    return {"ok": True, "watching": False}
