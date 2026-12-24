import asyncio
import ipaddress
import json
import re
import socket
import os
import secrets
import uuid
from pathlib import Path
from datetime import datetime
from html import unescape
from urllib.parse import urlparse, urljoin, urldefrag
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..core.deps import require_roles, current_user
from ..core.security import decode_access
from ..core.rate_limit import check_limit
from ..db import get_db
from ..models import MarketPrice, MarketPriceHistory, MissingPartRequest, Part, PluginConfiguration, User
from ..integrations import send_sms_event
from ..db import SessionLocal
from ..integrations import encrypt_config, decrypt_config

router = APIRouter(prefix="/market", tags=["Market intelligence"])
ADMIN = ("ADMIN", "SUPER_ADMIN")
STATUSES = {"NEW", "SEARCHING", "QUOTED", "AVAILABLE", "FULFILLED", "UNAVAILABLE"}

def _safe_public_url(value: str) -> str:
    raw = (value or "").strip()
    parsed = urlparse(raw)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.port not in (None, 443):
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
                    brand = product.get("brand") or ""
                    if isinstance(brand, dict): brand = brand.get("name") or ""
                    image = product.get("image") or ""
                    if isinstance(image, list): image = image[0] if image else ""
                    description = re.sub(r"\\s+", " ", str(product.get("description") or "")).strip()
                    sku = product.get("sku") or product.get("mpn") or product.get("gtin13") or ""
                    if price is not None or availability:
                        return {"title": str(name)[:300], "description": description[:4000], "brand": str(brand)[:180], "sku": str(sku)[:120], "image_url": str(image)[:1200], "price": float(str(price).replace(",", "")) if price is not None else None, "currency": str(currency)[:12], "availability": availability[:40], "verified": True}
        except (ValueError, TypeError, AttributeError):
            continue
    title = re.search(r'<title[^>]*>(.*?)</title>', html, re.I | re.S)
    price = re.search(r'<meta[^>]+(?:property|name)=["\'](?:product:price:amount|og:price:amount|price)["\'][^>]+content=["\']([0-9۰-۹٠-٩.,]+)["\']', html, re.I)
    currency = re.search(r'<meta[^>]+(?:property|name)=["\'](?:product:price:currency|og:price:currency)["\'][^>]+content=["\']([^"\']+)', html, re.I)
    if price:
        digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
        value = unescape(price.group(1)).translate(digits).replace(",", "")
        try:
            description = re.search(r"<meta[^>]+(?:name|property)=['\\\"](?:description|og:description)['\\\"][^>]+content=['\\\"]([^'\\\"]*)", html, re.I)
            brand = re.search(r"<meta[^>]+(?:name|property)=['\\\"]product:brand['\\\"][^>]+content=['\\\"]([^'\\\"]*)", html, re.I)
            sku = re.search(r"<meta[^>]+(?:name|property)=['\\\"]product:retailer_item_id['\\\"][^>]+content=['\\\"]([^'\\\"]*)", html, re.I)
            image = re.search(r"<meta[^>]+property=['\\\"]og:image['\\\"][^>]+content=['\\\"]([^'\\\"]*)", html, re.I)
            return {"title": unescape(title.group(1)).strip()[:300] if title else "", "description": unescape(description.group(1)).strip()[:4000] if description else "", "brand": unescape(brand.group(1)).strip()[:180] if brand else "", "sku": unescape(sku.group(1)).strip()[:120] if sku else "", "image_url": unescape(image.group(1)).strip()[:1200] if image else "", "price": float(value), "currency": currency.group(1)[:12] if currency else "", "availability": "", "verified": False}
        except ValueError:
            pass
    description = re.search(r"<meta[^>]+(?:name|property)=['\\\"](?:description|og:description)['\\\"][^>]+content=['\\\"]([^'\\\"]*)", html, re.I)
    image = re.search(r"<meta[^>]+property=['\\\"]og:image['\\\"][^>]+content=['\\\"]([^'\\\"]*)", html, re.I)
    return {"title": unescape(title.group(1)).strip()[:300] if title else "", "description": unescape(description.group(1)).strip()[:4000] if description else "", "brand": "", "sku": "", "image_url": unescape(image.group(1)).strip()[:1200] if image else "", "price": None, "currency": "", "availability": "", "verified": False}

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
    return {"id": row.id, "part_id": row.part_id, "part_name": part.name if part else "", "part_oem": part.oem if part else "", "our_price": float(part.price or 0) if part else None, "store_name": row.store_name, "url": row.url, "title": row.title, "description": row.description, "brand": row.brand, "sku": row.sku, "image_url": row.image_url, "competitor_price": float(row.competitor_price) if row.competitor_price is not None else None, "currency": row.currency, "availability": row.availability, "verified": row.verified, "status": row.status, "checked_at": row.checked_at.isoformat() if row.checked_at else None}


SEARCH_PLUGIN = "market_search"
SEARCH_DEFAULT_INTERVAL_HOURS = 12
SEARCH_RUN_LOCK = asyncio.Lock()

async def _search_settings(db):
    row = await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name == SEARCH_PLUGIN))
    config = decrypt_config(row.encrypted_config) if row else {}
    return row, config

def _search_status(row, config):
    return {"enabled": bool(row.enabled) if row else False, "configured": bool(config.get("api_key")), "masked_key": ("••••••" + config["api_key"][-4:]) if config.get("api_key") else "", "interval_hours": int(config.get("interval_hours") or SEARCH_DEFAULT_INTERVAL_HOURS), "last_search_at": config.get("last_search_at")}

@router.get("/admin/search/config")
async def get_search_config(user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    row, config = await _search_settings(db)
    return _search_status(row, config)

@router.put("/admin/search/config")
async def save_search_config(data: dict, user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    row, config = await _search_settings(db)
    key = str(data.get("api_key") or "").strip()
    if key:
        if len(key) < 12 or len(key) > 300:
            raise HTTPException(422, "کلید جست‌وجو معتبر نیست.")
        config["api_key"] = key
    interval = int(data.get("interval_hours") or config.get("interval_hours") or SEARCH_DEFAULT_INTERVAL_HOURS)
    if interval not in {6, 12, 24}:
        raise HTTPException(422, "بازه پایش باید ۶، ۱۲ یا ۲۴ ساعت باشد.")
    config["interval_hours"] = interval
    enabled = bool(data.get("enabled", row.enabled if row else False))
    if enabled and not config.get("api_key"):
        raise HTTPException(422, "برای فعال‌سازی جست‌وجوی خودکار، کلید API سرویس جست‌وجو را وارد کنید.")
    if row:
        row.encrypted_config = encrypt_config(config)
        row.enabled = enabled
        row.updated_by = user.id
    else:
        row = PluginConfiguration(name=SEARCH_PLUGIN, encrypted_config=encrypt_config(config), enabled=enabled, updated_by=user.id)
        db.add(row)
    await db.commit()
    return _search_status(row, config)

def _matches_part(part, title):
    normalized = re.sub(r"[^\w\u0600-\u06FF]+", " ", (title or "").lower())
    if part.oem and len(part.oem.strip()) >= 4:
        return part.oem.strip().lower() in normalized
    tokens = [x for x in re.sub(r"[^\w\u0600-\u06FF]+", " ", (part.name or "").lower()).split() if len(x) > 2 and x not in {"برای", "مناسب", "اصلی", "قطعه"}]
    if not tokens:
        return False
    return sum(1 for token in set(tokens) if token in normalized) >= min(2, len(set(tokens)))

async def _tavily_search(client, api_key, query):
    response = await client.post("https://api.tavily.com/search", json={"api_key": api_key, "query": query, "search_depth": "basic", "topic": "general", "max_results": 6, "include_answer": False})
    response.raise_for_status()
    payload = response.json()
    return payload.get("results") or []

async def run_automatic_market_search(db: AsyncSession):
    row, config = await _search_settings(db)
    if not row or not row.enabled or not config.get("api_key"):
        return {"searched_parts": 0, "added_sources": 0, "refreshed_sources": 0, "skipped": "جست‌وجوی خودکار فعال یا پیکربندی نشده است."}
    cursor = int(config.get("search_cursor") or 0)
    parts = (await db.scalars(select(Part).where(Part.active == True, Part.id > cursor).order_by(Part.id).limit(30))).all()
    if not parts and cursor:
        parts = (await db.scalars(select(Part).where(Part.active == True).order_by(Part.id).limit(30))).all()
    added = refreshed = 0
    async with httpx.AsyncClient(timeout=httpx.Timeout(20.0), follow_redirects=False, headers={"User-Agent": "StatourMarketSearch/1.0"}) as client:
        for part in parts:
            query = f"{part.oem} {part.name} قیمت تومان فروشگاه لوازم یدکی ایران" if part.oem else f"{part.name} قیمت تومان فروش قطعه خودرو ایران"
            try:
                results = await _tavily_search(client, config["api_key"], query)
            except (httpx.HTTPError, ValueError):
                continue
            for result in results[:6]:
                url = str(result.get("url") or "").strip()
                title = str(result.get("title") or "").strip()
                if not url or not _matches_part(part, title):
                    continue
                try:
                    safe_url = _safe_public_url(url)
                except HTTPException:
                    continue
                record = await db.scalar(select(MarketPrice).where(MarketPrice.url == safe_url, MarketPrice.part_id == part.id))
                is_new = record is None
                if is_new:
                    host = (urlparse(safe_url).hostname or "فروشگاه").lower()
                    store = host.removeprefix("www.")[:180]
                    record = MarketPrice(part_id=part.id, store_name=store, url=safe_url, title=title[:300], status="PENDING")
                    db.add(record)
                    await db.flush()
                try:
                    extracted = await _fetch_price(safe_url)
                    record.title = extracted["title"] or title[:300]
                    record.description = extracted.get("description", "")
                    record.brand = extracted.get("brand", "")
                    record.sku = extracted.get("sku", "")
                    record.image_url = extracted.get("image_url", "")
                    record.competitor_price = extracted["price"]
                    record.currency = extracted["currency"]
                    record.availability = extracted["availability"]
                    record.verified = bool(extracted["verified"] and extracted["price"] is not None)
                    record.status = "VERIFIED" if record.verified else ("UNVERIFIED" if record.competitor_price is not None else "NO_PRICE")
                    record.checked_at = datetime.utcnow()
                    db.add(MarketPriceHistory(source_id=record.id, price=record.competitor_price, currency=record.currency, status=record.status))
                    if is_new:
                        added += 1
                    else:
                        refreshed += 1
                except HTTPException:
                    record.status = "SEARCH_RESULT"
                    record.checked_at = datetime.utcnow()
                    if is_new:
                        added += 1
                    else:
                        refreshed += 1
                await db.commit()
    config["last_search_at"] = datetime.utcnow().isoformat()
    if parts:
        config["search_cursor"] = parts[-1].id
    row.encrypted_config = encrypt_config(config)
    await db.commit()
    return {"searched_parts": len(parts), "added_sources": added, "refreshed_sources": refreshed, "last_search_at": config["last_search_at"]}

async def market_search_scheduler():
    while True:
        try:
            async with SessionLocal() as db:
                row, config = await _search_settings(db)
                if row and row.enabled and config.get("api_key"):
                    interval = max(6, min(24, int(config.get("interval_hours") or SEARCH_DEFAULT_INTERVAL_HOURS)))
                    last = config.get("last_search_at")
                    due = True
                    if last:
                        try:
                            due = (datetime.utcnow() - datetime.fromisoformat(last)).total_seconds() >= interval * 3600
                        except ValueError:
                            due = True
                    if due:
                        async with SEARCH_RUN_LOCK:
                            await run_automatic_market_search(db)
        except Exception:
            pass
        await asyncio.sleep(900)

@router.post("/admin/search/run")
async def run_market_search_now(user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    async with SEARCH_RUN_LOCK:
        result = await run_automatic_market_search(db)
    if result.get("skipped"):
        raise HTTPException(409, result["skipped"])
    return result

STORE_PLUGIN = "market_stores"
STORE_RUN_LOCK = asyncio.Lock()
STORE_DEFAULT_INTERVAL_MINUTES = 360
STORE_DEFAULT_MAX_PAGES = 120

def _store_public_url(value: str) -> str:
    raw = (value or "").strip()
    if raw and "://" not in raw:
        raw = "https://" + raw
    return _safe_public_url(raw)

async def _fetch_store_page(client, url):
    safe = _safe_public_url(url)
    response = await client.get(safe)
    if response.status_code in (301, 302, 303, 307, 308):
        return None, []
    if response.status_code >= 400 or "text/html" not in response.headers.get("content-type", "").lower() or len(response.content) > 2_000_000:
        return None, []
    html = response.text[:2_000_000]
    links = []
    for raw in re.findall(r'''href\s*=\s*["']([^"'#]+)["']''', html, re.I):
        candidate = urldefrag(urljoin(safe, unescape(raw)))[0]
        try:
            parsed = urlparse(candidate)
            if parsed.scheme != "https" or parsed.hostname != urlparse(safe).hostname:
                continue
            links.append(_safe_public_url(candidate))
        except (HTTPException, ValueError):
            continue
        if len(links) >= 300:
            break
    return (safe, html), links

async def _crawl_store(db, store, search_config):
    root = str(store.get("url") or "").strip()
    if not root:
        if not search_config.get("api_key"):
            raise HTTPException(409, "برای یافتن سایت با نام فروشگاه، ابتدا کلید Tavily را تنظیم کنید؛ یا نشانی سایت را وارد کنید.")
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0), follow_redirects=False, headers={"User-Agent":"StatourStoreCrawler/1.0"}) as search_client:
            results = await _tavily_search(search_client, search_config["api_key"], f"{store['name']} وب‌سایت رسمی فروشگاه قطعات خودرو")
        root = next((str(x.get("url") or "") for x in results if str(x.get("url") or "").startswith("https://")), "")
        if not root:
            raise HTTPException(422, "نشانی سایت فروشگاه از روی نام پیدا نشد؛ URL را مستقیماً وارد کنید.")
    root = _store_public_url(root)
    host = (urlparse(root).hostname or "").lower().removeprefix("www.")
    max_pages = max(1, min(2000, int(store.get("max_pages") or STORE_DEFAULT_MAX_PAGES)))
    queue, seen = [root], set()
    added = refreshed = matched = crawled = 0
    parts = (await db.scalars(select(Part).where(Part.active == True).order_by(Part.id))).all()
    async with httpx.AsyncClient(timeout=httpx.Timeout(18.0), follow_redirects=False, headers={"User-Agent":"StatourStoreCrawler/1.0 (+https://parts.mobinatec.ir)"}) as client:
        while queue and crawled < max_pages:
            url = queue.pop(0)
            if url in seen:
                continue
            seen.add(url)
            try:
                page, links = await _fetch_store_page(client, url)
            except (HTTPException, httpx.HTTPError, ValueError):
                continue
            if not page:
                continue
            final_url, html = page
            crawled += 1
            for link in links:
                if (urlparse(link).hostname or "").lower().removeprefix("www.") == host and link not in seen and len(queue) < max_pages * 4:
                    queue.append(link)
            extracted = _extract(html, final_url)
            title = str(extracted.get("title") or "").strip()
            if not title or (extracted.get("price") is None and not extracted.get("availability")):
                continue
            part = next((p for p in parts if _matches_part(p, title) or (p.oem and p.oem.casefold() in title.casefold())), None)
            if not part:
                continue
            record = await db.scalar(select(MarketPrice).where(MarketPrice.part_id == part.id, MarketPrice.url == final_url))
            is_new = record is None
            if is_new:
                record = MarketPrice(part_id=part.id, store_name=store["name"], url=final_url, status="PENDING")
                db.add(record)
                await db.flush()
            record.store_name = store["name"]
            record.title = title[:300]
            record.description = extracted.get("description", "")
            record.brand = extracted.get("brand", "")
            record.sku = extracted.get("sku", "")
            record.image_url = extracted.get("image_url", "")
            record.competitor_price = extracted.get("price")
            record.currency = extracted.get("currency", "")
            record.availability = extracted.get("availability", "")
            record.verified = bool(extracted.get("verified") and extracted.get("price") is not None)
            record.status = "VERIFIED" if record.verified else ("UNVERIFIED" if record.competitor_price is not None else "STOCK_ONLY")
            record.checked_at = datetime.utcnow()
            db.add(MarketPriceHistory(source_id=record.id, price=record.competitor_price, currency=record.currency, status=record.status))
            await db.commit()
            matched += 1
            if is_new: added += 1
            else: refreshed += 1
    store["url"] = root
    store["last_crawl_at"] = datetime.utcnow().isoformat()
    return {"store":store["name"],"crawled_pages":crawled,"matched_products":matched,"added_sources":added,"refreshed_sources":refreshed}

async def _store_settings(db):
    row = await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name == STORE_PLUGIN))
    return row, (decrypt_config(row.encrypted_config) if row else {})

@router.get("/admin/stores")
async def get_scraper_stores(user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    _, config = await _store_settings(db)
    return config.get("stores", [])

@router.put("/admin/stores")
async def save_scraper_stores(data: dict, user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    row, config = await _store_settings(db)
    name = str(data.get("name") or "").strip()[:180]
    raw_url = str(data.get("url") or "").strip()
    url = ""
    if raw_url:
        parsed = urlparse(_store_public_url(raw_url))
        url = f"https://{parsed.hostname}/"
        if not name: name = (parsed.hostname or "").removeprefix("www.")[:180]
    if len(name) < 2: raise HTTPException(422, "نام فروشگاه یا نشانی سایت را وارد کنید.")
    try:
        interval = int(data.get("interval_minutes") or STORE_DEFAULT_INTERVAL_MINUTES)
        max_pages = int(data.get("max_pages") or STORE_DEFAULT_MAX_PAGES)
    except (TypeError, ValueError):
        raise HTTPException(422, "بازه زمانی و تعداد صفحات باید عددی باشند.")
    if interval < 1 or interval > 43200: raise HTTPException(422, "فاصله خزش باید بین ۱ دقیقه تا ۳۰ روز باشد.")
    if max_pages < 1 or max_pages > 2000: raise HTTPException(422, "حداکثر صفحات خزش باید بین ۱ تا ۲۰۰۰ باشد.")
    stores = config.get("stores", [])
    existing = next((x for x in stores if x.get("name","").casefold() == name.casefold() or (url and x.get("url") == url)), None)
    if existing:
        existing.update({"name": name, "url": url or existing.get("url", ""), "interval_minutes": interval, "max_pages": max_pages, "enabled": bool(data.get("enabled", existing.get("enabled", True)))})
    else:
        stores.append({"id": max([int(x.get("id",0)) for x in stores] or [0]) + 1, "name": name, "url": url, "interval_minutes": interval, "max_pages": max_pages, "enabled": bool(data.get("enabled", True)), "last_crawl_at": None})
    config["stores"] = stores
    if row:
        row.encrypted_config = encrypt_config(config); row.updated_by = user.id
    else:
        row = PluginConfiguration(name=STORE_PLUGIN, encrypted_config=encrypt_config(config), enabled=True, updated_by=user.id); db.add(row)
    await db.commit()
    return config["stores"]

@router.delete("/admin/stores/{store_id}")
async def delete_scraper_store(store_id: int, user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    row, config = await _store_settings(db)
    stores = config.get("stores", [])
    filtered = [x for x in stores if int(x.get("id",0)) != store_id]
    if len(filtered) == len(stores): raise HTTPException(404, "فروشگاه پیدا نشد.")
    config["stores"] = filtered; row.encrypted_config = encrypt_config(config); row.updated_by = user.id
    await db.commit()
    return filtered

@router.post("/admin/stores/{store_id}/scrape")
async def scrape_store(store_id: int, user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    async with STORE_RUN_LOCK:
        store_row, store_config = await _store_settings(db)
        store = next((x for x in store_config.get("stores", []) if int(x.get("id",0)) == store_id), None)
        if not store: raise HTTPException(404, "فروشگاه پیدا نشد.")
        _, search_config = await _search_settings(db)
        result = await _crawl_store(db, store, search_config)
        store_row.encrypted_config = encrypt_config(store_config)
        store_row.updated_by = user.id
        await db.commit()
        return result

async def market_store_scheduler():
    while True:
        try:
            async with SessionLocal() as db:
                row, config = await _store_settings(db)
                stores = config.get("stores", []) if row else []
                changed = False
                for store in stores:
                    if not store.get("enabled", True):
                        continue
                    interval = max(1, min(43200, int(store.get("interval_minutes") or STORE_DEFAULT_INTERVAL_MINUTES)))
                    last = store.get("last_crawl_at")
                    due = True
                    if last:
                        try:
                            due = (datetime.utcnow() - datetime.fromisoformat(last)).total_seconds() >= interval * 60
                        except ValueError:
                            due = True
                    if not due:
                        continue
                    async with STORE_RUN_LOCK:
                        try:
                            _, search_config = await _search_settings(db)
                            await _crawl_store(db, store, search_config)
                            changed = True
                        except Exception:
                            store["last_error_at"] = datetime.utcnow().isoformat()
                            changed = True
                    await db.commit()
                if changed and row:
                    row.encrypted_config = encrypt_config(config)
                    await db.commit()
        except Exception:
            pass
        await asyncio.sleep(60)

@router.post("/missing")
async def create_missing(request: Request, db: AsyncSession = Depends(get_db), _limit=Depends(check_limit)):
    if "application/json" in (request.headers.get("content-type") or ""):
        data = await request.json()
        photo = None
    else:
        form = await request.form()
        data = dict(form)
        photo = form.get("photo")
    name = str(data.get("part_name") or "").strip()
    contact = str(data.get("contact") or "").strip()
    phone = str(data.get("phone") or "").strip()
    if len(name) < 2 or len(name) > 180:
        raise HTTPException(422, "نام قطعه را به‌درستی وارد کنید.")
    if str(data.get("website") or "").strip():
        raise HTTPException(400, "درخواست قابل ثبت نیست.")
    authorization = request.headers.get("authorization", "")
    account = None
    if authorization.lower().startswith("bearer "):
        try:
            token_data = decode_access(authorization.split(" ", 1)[1])
            account = await db.scalar(select(User).where(User.id == int(token_data["sub"]), User.is_active.is_(True), User.account_status == "ACTIVE"))
        except Exception:
            account = None
    if account:
        contact = contact or account.full_name
        phone = phone or account.phone
    if len(contact) < 2 or len(contact) > 120 or len(phone) < 8 or len(phone) > 24:
        raise HTTPException(422, "نام و شماره تماس معتبر الزامی است.")
    try:
        quantity = max(1, min(999, int(data.get("quantity") or 1)))
    except (TypeError, ValueError):
        raise HTTPException(422, "تعداد درخواستی معتبر نیست.")
    guest_id = request.cookies.get("statour_guest_id") or str(uuid.uuid4())
    tracking = "ST-" + secrets.token_hex(8).upper()
    image_url = ""
    if photo is not None and hasattr(photo, "read") and getattr(photo, "filename", ""):
        mime = (getattr(photo, "content_type", "") or "").split(";")[0].lower()
        extensions = {"image/jpeg":"jpg", "image/png":"png", "image/webp":"webp"}
        if mime not in extensions:
            raise HTTPException(415, "فرمت تصویر باید JPG، PNG یا WEBP باشد.")
        payload = await photo.read(5 * 1024 * 1024 + 1)
        if not payload or len(payload) > 5 * 1024 * 1024:
            raise HTTPException(413, "حجم تصویر باید حداکثر ۵ مگابایت باشد.")
        upload_root = Path(os.getenv("UPLOAD_DIR", str(Path(__file__).resolve().parents[2] / "uploads")))
        target_dir = upload_root / "missing_parts"
        target_dir.mkdir(parents=True, exist_ok=True)
        filename = uuid.uuid4().hex + "." + extensions[mime]
        (target_dir / filename).write_bytes(payload)
        image_url = "/uploads/missing_parts/" + filename
    row = MissingPartRequest(
        tracking_code=tracking, guest_id=guest_id, user_id=account.id if account else None,
        part_name=name, oem=str(data.get("oem") or "").strip()[:80],
        vehicle=str(data.get("vehicle") or "").strip()[:160], contact=contact, phone=phone,
        quantity=quantity, image_url=image_url, note=str(data.get("note") or "").strip()[:2000],
        status="NEW", ip=(request.client.host if request.client else "")[:64]
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    try:
        await send_sms_event(db,phone,'missing_part',{'name':contact,'part_name':name,'request_id':row.id},
            f'درخواست تأمین قطعه {name} با کد پیگیری {row.tracking_code} در استاتور ثبت شد.')
    except Exception:
        pass
    response = JSONResponse({"ok": True, "id": row.id, "tracking_code": row.tracking_code,
        "message": "درخواست شما ثبت شد. کد رهگیری را برای پیگیری نگه دارید."})
    response.set_cookie("statour_guest_id", guest_id, max_age=31536000, httponly=True,
        secure=not os.getenv("DEBUG", "true").lower() == "true", samesite="lax")
    return response

def _missing_out(x, include_private=False):
    result = {"id":x.id,"tracking_code":x.tracking_code,"part_name":x.part_name,"oem":x.oem,
        "vehicle":x.vehicle,"quantity":x.quantity,
        "image_url":x.image_url,"note":x.note,"status":x.status,
        "response_note":getattr(x,"response_note",""),"quoted_price":float(x.quoted_price) if getattr(x,"quoted_price",None) is not None else None,
        "created_at":x.created_at.isoformat() if x.created_at else None}
    if include_private:
        result.update({"contact":x.contact,"phone":x.phone,"admin_note":x.admin_note,"assigned_to":getattr(x,"assigned_to",""),"user_id":x.user_id,"guest_id":x.guest_id,"ip":x.ip})
    return result

@router.get("/missing/mine")
async def my_missing(user=Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(MissingPartRequest).where(MissingPartRequest.user_id == user.id).order_by(MissingPartRequest.id.desc()).limit(200))).all()
    return [_missing_out(x) for x in rows]

@router.get("/missing/track/{tracking_code}")
async def track_missing(tracking_code: str, db: AsyncSession = Depends(get_db), _limit=Depends(check_limit)):
    row = await db.scalar(select(MissingPartRequest).where(MissingPartRequest.tracking_code == tracking_code.strip().upper()))
    if not row:
        raise HTTPException(404, "درخواستی با این کد رهگیری پیدا نشد.")
    return _missing_out(row)

@router.get("/admin/missing")
async def list_missing(user=Depends(require_roles(*ADMIN)), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(MissingPartRequest).order_by(MissingPartRequest.id.desc()).limit(500))).all()
    return [_missing_out(x, include_private=True) for x in rows]

@router.patch("/admin/missing/{request_id}")
async def update_missing(request_id: int, data: dict, user=Depends(require_roles(*ADMIN)), db: AsyncSession=Depends(get_db)):
    row = await db.get(MissingPartRequest, request_id)
    if not row: raise HTTPException(404, "درخواست پیدا نشد.")
    status = str(data.get("status", row.status)).upper()
    if status not in STATUSES: raise HTTPException(422, "وضعیت درخواست معتبر نیست.")
    row.status = status
    if "admin_note" in data: row.admin_note = str(data["admin_note"] or "").strip()[:2000]
    if "response_note" in data: row.response_note = str(data["response_note"] or "").strip()[:2000]
    if "assigned_to" in data: row.assigned_to = str(data["assigned_to"] or "").strip()[:120]
    if "quoted_price" in data:
        try: row.quoted_price = max(0, float(data["quoted_price"])) if data["quoted_price"] not in (None, "") else None
        except (TypeError, ValueError): raise HTTPException(422, "قیمت پیشنهادی معتبر نیست.")
    await db.commit()
    return _missing_out(row, include_private=True)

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
    row.description=result.get("description", "")
    row.brand=result.get("brand", "")
    row.sku=result.get("sku", "")
    row.image_url=result.get("image_url", "")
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
