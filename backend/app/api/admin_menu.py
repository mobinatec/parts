from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
import re
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import get_db
from ..core.deps import require_roles

router = APIRouter(prefix="/admin/menu-config", tags=["Admin Menu"])

@router.get("")
async def get_menu_config(user=Depends(require_roles("ADMIN", "SUPER_ADMIN")), db: AsyncSession = Depends(get_db)):
    row = (await db.execute(text("SELECT config FROM admin_menu_config WHERE id=1"))).first()
    return {"items": row[0] if row and row[0] else [], "configured": bool(row)}

@router.put("")
async def save_menu_config(data: dict, user=Depends(require_roles("ADMIN", "SUPER_ADMIN")), db: AsyncSession = Depends(get_db)):
    items = data.get("items")
    if not isinstance(items, list) or len(items) > 100:
        raise HTTPException(status_code=422, detail="فهرست منو معتبر نیست")
    clean = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key") or "").strip()[:80]
        label = str(item.get("label") or "").strip()[:100]
        page_title = str(item.get("pageTitle") or label).strip()[:140]
        target = str(item.get("target") or "").strip()[:180]
        icon = str(item.get("icon") or "Circle").strip()[:40]
        if not key or not label or not target or key in seen:
            raise HTTPException(status_code=422, detail="شناسه، عنوان و مقصد هر منو الزامی و شناسه‌ها باید یکتا باشند")
        if not (re.fullmatch(r"[A-Za-z0-9_:-]{1,180}", target) or target.startswith("https://") or target.startswith("http://")):
            raise HTTPException(status_code=422, detail="مقصد منو باید مسیر پنل ادمین یا نشانی وب باشد")
        seen.add(key)
        clean.append({"key": key, "label": label, "pageTitle": page_title, "target": target, "icon": icon})
    if not any(item["target"].removeprefix("admin:") == "site_settings" for item in clean):
        raise HTTPException(status_code=422, detail="منوی تنظیمات سایت برای دسترسی دائمی قابل حذف نیست")
    await db.execute(text("""
        INSERT INTO admin_menu_config (id, config, updated_by, updated_at)
        VALUES (1, CAST(:config AS JSONB), :user_id, NOW())
        ON CONFLICT (id) DO UPDATE SET config=EXCLUDED.config, updated_by=EXCLUDED.updated_by, updated_at=NOW()
    """), {"config": __import__("json").dumps(clean, ensure_ascii=False), "user_id": user.id})
    await db.commit()
    return {"items": clean}


public_router = APIRouter(tags=["Public Site Menu"])
site_admin_router = APIRouter(prefix="/admin/site-menu-config", tags=["Admin Site Menu"])

@public_router.get("/site-menu-config")
async def get_site_menu_config(db: AsyncSession = Depends(get_db)):
    row = (await db.execute(text("SELECT config FROM site_menu_config WHERE id=1"))).first()
    return {"items": row[0] if row and row[0] else [], "configured": bool(row)}

@site_admin_router.get("")
async def get_site_menu_config_admin(user=Depends(require_roles("ADMIN", "SUPER_ADMIN")), db: AsyncSession = Depends(get_db)):
    row = (await db.execute(text("SELECT config FROM site_menu_config WHERE id=1"))).first()
    return {"items": row[0] if row and row[0] else [], "configured": bool(row)}

@site_admin_router.put("")
async def save_site_menu_config(data: dict, user=Depends(require_roles("ADMIN", "SUPER_ADMIN")), db: AsyncSession = Depends(get_db)):
    items = data.get("items")
    if not isinstance(items, list) or len(items) > 50:
        raise HTTPException(status_code=422, detail="فهرست منوهای سایت معتبر نیست")
    clean, seen = [], set()
    for item in items:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key") or "").strip()[:80]
        label = str(item.get("label") or "").strip()[:100]
        page_title = str(item.get("pageTitle") or label).strip()[:140]
        target = str(item.get("target") or "").strip()[:180]
        icon = str(item.get("icon") or "Circle").strip()[:40]
        if not key or not label or not target or key in seen:
            raise HTTPException(status_code=422, detail="شناسه، عنوان و مقصد هر منو الزامی و شناسه‌ها باید یکتا باشند")
        if not re.fullmatch(r"[A-Za-z0-9_/-]{1,180}", target) or target.startswith("/") or ".." in target:
            raise HTTPException(status_code=422, detail="مقصد منو باید مسیر داخلی معتبر سایت باشد")
        seen.add(key)
        clean.append({"key": key, "label": label, "pageTitle": page_title, "target": target, "icon": icon, "requiresAuth": bool(item.get("requiresAuth"))})
    await db.execute(text("""
        INSERT INTO site_menu_config (id, config, updated_by, updated_at)
        VALUES (1, CAST(:config AS JSONB), :user_id, NOW())
        ON CONFLICT (id) DO UPDATE SET config=EXCLUDED.config, updated_by=EXCLUDED.updated_by, updated_at=NOW()
    """), {"config": __import__("json").dumps(clean, ensure_ascii=False), "user_id": user.id})
    await db.commit()
    return {"items": clean, "configured": True}
