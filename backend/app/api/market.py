import ipaddress
import json
import re
import socket
from datetime import datetime
from html import unescape
from urllib.parse import urlparse
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..core.deps import require_roles
from ..core.rate_limit import check_limit
from ..db import get_db
from ..models import MarketPrice, MarketPriceHistory, MissingPartRequest, Part

router = APIRouter(prefix="/market", tags=["Market intelligence"])
ADMIN = ("ADMIN", "SUPER_ADMIN")
STATUSES = {"NEW", "SEARCHING", "QUOTED", "AVAILABLE", "FULFILLED", "UNAVAILABLE"}

def _safe_public_url(value: str) -> str:
    raw = (value or "").strip()
    parsed = urlparse(raw)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise HTTPException(422, "فقط نشانی HTTPS معتبر مجاز است.")
    host = parsed.hostname.lower().rstrip(".")
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".local", ".internal")):
        raise HTTPException(422, "نشانی مقصد مجاز نیست.")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
        if not addresses or any(not ipaddress.ip_address(ip).is_global for ip in addresses):
            raise HTTPException(422, "مقصد به نشانی شبکه خصوصی یا غیرعمومی اشاره می‌کند.")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "دامنه مقصد قابل اعتبارسنجی نیست.")
    return raw

def _flatten_product(node):
    if isinstance(node, list):
        for item in node:
            found = _flatten_product(item)
            if found:
                return found
    if isinstance(node, dict):
        kind = node.get("@type", [])
        kinds = [kind] if isinstance(kind, str) else kind
        if any(str(x).lower().endswith("product") for x in kinds):
            return node
        for value in node.values():
            found = _flatten_product(value)
            if found:
                return found
    return None

def _extract(html: str, final_url: str):
    scripts = re.findall(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html, re.I | re.S)
    for script in scripts[:12]:
        try:
            product = _flatten_product(json.loads(unescape(script)))
            if product:
                offer = product.get("offers") or {}
                if isinstance(offer, list):
                    offer = offer[0] if offer else {}
                if isinstance(offer, dict):
                    price = offer.get("price") or (offer.get("priceSpecification") or {}).get("price")
                    currency = offer.get("priceCurrency") or ""
                    availability = str(offer.get("availability") or "").rsplit("/", 1)[-1]
                    name = product.get("name") or ""
                    if price is not None:
                        return {"title": str(name)[:300], "price": float(str(price).replace(",", "")), "currency": str(currency)[:12], "availability": availability[:40], "verified": True}
        except (ValueError, TypeError, AttributeError):
            continue
    title = re.search(r'<title[^>]*>(.*?)</title>', html, re.I | re.S)
    price = re.search(r'<meta[^>]+(?:property|name)=["\'](?:product:price:amount|og:price:amount|price)["\'][^>]+content=["\']([0-9۰-۹٠-٩.,]+)["\']', html, re.I)
    currency = re.search(r'<meta[^>]+(?:property|name)=["\'](?:product:price:currency|og:price:currency)["\'][^>]+content=["\']([^"\']+)', html, re.I)
    if price:
        digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
        value = unescape(price.group(1)).translate(digits).replace(",", "")
        try:
            return {"title": unescape(title.group(1)).strip()[:300] if title else "", "price": float(value), "currency": currency.group(1)[:12] if currency else "", "availability": "", "verified": False}
        except ValueError:
            pass
    return {"title": unescape(title.group(1)).strip()[:300] if title else "", "price": None, "currency": "", "availability": "", "verified": False}

async def _fetch_price(url: str):
    safe = _safe_public_url(url)
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(12.0), follow_redirects=False, headers={"User-Agent": "StatourPriceMonitor/1.0 (+https://parts.mobinatec.ir)"}) as client:
            response = await client.get(safe)
        if response.status_code in (301, 302, 303, 307, 308):
            raise HTTPException(422, "انتقال خودکار سایت مقصد دنبال نشد؛ نشانی نهایی را دستی ثبت کنید.")
        response.raise_for_status()
        if "text/html" not in response.headers.get("content-type", "").lower():
            raise HTTPException(422, "صفحه مقصد HTML قابل پردازش نیست.")
        if len(response.content) > 2_000_000:
            raise HTTPException(422, "حجم صفحه مقصد بیش از حد مجاز است.")
        return _extract(response.text[:2_000_000], safe)
    except HTTPException:
        raise
    except httpx.HTTPError:
        raise HTTPException(422, "دریافت اطلاعات از فروشگاه انجام نشد.")

def _price_out(row, part=None):
    return {"id": row.id, "part_id": row.part_id, "part_name": part.name if part else "", "part_oem": part.oem if part else "", "our_price": float(part.price or 0) if part else None, "store_name": row.store_name, "url": row.url, "title": row.title, "competitor_price": float(row.competitor_price) if row.competitor_price is not None else None, "currency": row.currency, "availability": row.availability, "verified": row.verified, "status": row.status, "checked_at": row.checked_at.isoformat() if row.checked_at else None}

@router.post("/missing")
async def create_missing(data: dict, request: Request, db: AsyncSession = Depends(get_db), _limit=Depends(check_limit)):
    name = str(data.get("part_name") or "").strip()
    contact = str(data.get("contact") or "").strip()
    phone = str(data.get("phone") or "").strip()
    if len(name) < 2 or len(name) > 180 or len(contact) < 2 or len(contact) > 120 or len(phone) < 8 or len(phone) > 24:
        raise HTTPException(422, "نام قطعه، نام تماس‌گیرنده و شماره تماس معتبر الزامی است.")
    if str(data.get("website") or "").strip():
        raise HTTPException(400, "درخواست قابل ثبت نیست.")
    row = MissingPartRequest(part_name=name, oem=str(data.get("oem") or "").strip()[:80], vehicle=str(data.get("vehicle") or "").strip()[:160], contact=contact, phone=phone, note=str(data.get("note") or "").strip()[:2000], status="NEW", ip=(request.client.host if request.client else "")[:64])
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {"ok": True, "id": row.id, "message": "درخواست تأمین قطعه ثبت شد؛ کارشناسان بررسی می‌کنند."}

@router.get("/admin/missing")
async def list_missing(user=Depends(require_roles(*ADMIN)), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(MissingPartRequest).order_by(MissingPartRequest.id.desc()).limit(500))).all()
    return [{"id":x.id,"part_name":x.part_name,"oem":x.oem,"vehicle":x.vehicle,"contact":x.contact,"phone":x.phone,"note":x.note,"status":x.status,"admin_note":x.admin_note,"created_at":x.created_at.isoformat() if x.created_at else None} for x in rows]

@router.patch("/admin/missing/{request_id}")
async def update_missing(request_id: int, data: dict, user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    row=await db.get(MissingPartRequest, request_id)
    if not row: raise HTTPException(404, "درخواست پیدا نشد.")
    status=str(data.get("status", row.status)).upper()
    if status not in STATUSES: raise HTTPException(422, "وضعیت درخواست معتبر نیست.")
    row.status=status
    if "admin_note" in data: row.admin_note=str(data["admin_note"] or "").strip()[:2000]
    await db.commit()
    return {"id":row.id,"status":row.status,"admin_note":row.admin_note}

@router.get("/admin/prices")
async def list_prices(user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    rows=(await db.execute(select(MarketPrice,Part).outerjoin(Part,Part.id==MarketPrice.part_id).order_by(MarketPrice.checked_at.desc().nullslast(),MarketPrice.id.desc()).limit(500))).all()
    return [_price_out(row, part) for row,part in rows]

@router.post("/admin/sources")
async def add_source(data: dict, user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    part_id=int(data.get("part_id") or 0)
    part=await db.get(Part,part_id)
    if not part: raise HTTPException(404,"قطعه کاتالوگ پیدا نشد.")
    url=_safe_public_url(str(data.get("url") or ""))
    store=str(data.get("store_name") or "").strip()[:180]
    if len(store)<2: raise HTTPException(422,"نام فروشگاه الزامی است.")
    row=MarketPrice(part_id=part.id,store_name=store,url=url,status="PENDING")
    db.add(row); await db.commit(); await db.refresh(row)
    return await refresh_source(row.id, user, db)

@router.post("/admin/sources/{source_id}/refresh")
async def refresh_source(source_id: int, user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    row=await db.get(MarketPrice,source_id)
    if not row: raise HTTPException(404,"منبع قیمت پیدا نشد.")
    result=await _fetch_price(row.url)
    row.title=result["title"]
    row.competitor_price=result["price"]
    row.currency=result["currency"]
    row.availability=result["availability"]
    row.verified=bool(result["verified"] and result["price"] is not None)
    row.status="VERIFIED" if row.verified else ("UNVERIFIED" if row.competitor_price is not None else "NO_PRICE")
    row.checked_at=datetime.utcnow()
    db.add(MarketPriceHistory(source_id=row.id,price=row.competitor_price,currency=row.currency,status=row.status))
    await db.commit(); await db.refresh(row)
    part=await db.get(Part,row.part_id)
    return _price_out(row,part)

@router.delete("/admin/sources/{source_id}")
async def delete_source(source_id:int,user=Depends(require_roles(*ADMIN)),db:AsyncSession=Depends(get_db)):
    row=await db.get(MarketPrice,source_id)
    if not row: raise HTTPException(404,"منبع قیمت پیدا نشد.")
    await db.delete(row); await db.commit()
    return {"ok":True}
