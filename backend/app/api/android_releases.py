from __future__ import annotations

import asyncio
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from ..core.deps import require_roles
from ..models import AuditLog
from ..db import get_db
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(tags=["Android app releases"])
admin = Depends(require_roles("ADMIN", "SUPER_ADMIN"))
UPLOAD_ROOT = Path(os.getenv("UPLOAD_DIR", "/app/uploads")) / "android-releases"
MANIFEST = UPLOAD_ROOT / "releases.json"
_lock = asyncio.Lock()
MAX_APK_SIZE = 150 * 1024 * 1024


def _read_releases() -> list[dict]:
    try:
        value = json.loads(MANIFEST.read_text("utf-8"))
        return value if isinstance(value, list) else []
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return []


def _write_releases(rows: list[dict]) -> None:
    UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
    temporary = MANIFEST.with_suffix(".tmp")
    temporary.write_text(json.dumps(rows, ensure_ascii=False, indent=2), "utf-8")
    temporary.replace(MANIFEST)


@router.get("/android-releases/latest")
async def latest_android_release():
    rows = _read_releases()
    active = next((row for row in rows if row.get("active")), None)
    if not active:
        return {"available": False}
    return {
        "available": True,
        "id": active["id"],
        "version": active["version"],
        "version_code": active["version_code"],
        "release_notes": active.get("release_notes", ""),
        "size": active["size"],
        "created_at": active["created_at"],
        "download_url": f"/api/v1/android-releases/{active['id']}/download",
    }


@router.get("/admin/android-releases")
async def list_android_releases(user=admin):
    rows = sorted(_read_releases(), key=lambda row: row.get("created_at", ""), reverse=True)
    return rows


@router.post("/admin/android-releases")
async def upload_android_release(
    version: str,
    version_code: int,
    release_notes: str = "",
    file: UploadFile = File(...),
    user=admin,
    db: AsyncSession = Depends(get_db),
):
    version = version.strip()
    if not re.fullmatch(r"[0-9]+\\.[0-9]+\\.[0-9]+(?:[-+][A-Za-z0-9.-]+)?", version):
        raise HTTPException(422, "شماره نسخه معتبر نیست؛ نمونه: 1.0.1")
    if version_code < 1:
        raise HTTPException(422, "کد نسخه باید عددی مثبت باشد")
    if not file.filename or not file.filename.lower().endswith(".apk"):
        raise HTTPException(415, "فقط فایل APK پذیرفته می‌شود")

    UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
    release_id = uuid.uuid4().hex
    filename = f"statour-{version}-{release_id[:8]}.apk"
    target = UPLOAD_ROOT / filename
    size = 0
    header = b""
    try:
        with target.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_APK_SIZE:
                    raise HTTPException(413, "حجم فایل APK نباید بیشتر از ۱۵۰ مگابایت باشد")
                if len(header) < 4:
                    header += chunk[: 4 - len(header)]
                output.write(chunk)
        if size < 4 or header[:2] != b"PK":
            raise HTTPException(415, "محتوای فایل APK معتبر نیست")
        async with _lock:
            rows = _read_releases()
            row = {
                "id": release_id,
                "version": version,
                "version_code": version_code,
                "release_notes": release_notes.strip()[:4000],
                "filename": filename,
                "size": size,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "active": False,
            }
            rows.append(row)
            _write_releases(rows)
        db.add(AuditLog(user_id=user.id, action="ANDROID_RELEASE_UPLOADED", resource=f"ANDROID_RELEASE:{release_id}"))
        await db.commit()
        return row
    except Exception:
        target.unlink(missing_ok=True)
        raise
    finally:
        await file.close()


@router.post("/admin/android-releases/{release_id}/activate")
async def activate_android_release(release_id: str, user=admin, db: AsyncSession = Depends(get_db)):
    async with _lock:
        rows = _read_releases()
        if not any(row.get("id") == release_id for row in rows):
            raise HTTPException(404, "نسخه پیدا نشد")
        for row in rows:
            row["active"] = row.get("id") == release_id
        _write_releases(rows)
    db.add(AuditLog(user_id=user.id, action="ANDROID_RELEASE_ACTIVATED", resource=f"ANDROID_RELEASE:{release_id}"))
    await db.commit()
    return {"ok": True, "active_id": release_id}


@router.delete("/admin/android-releases/{release_id}")
async def delete_android_release(release_id: str, user=admin, db: AsyncSession = Depends(get_db)):
    async with _lock:
        rows = _read_releases()
        row = next((item for item in rows if item.get("id") == release_id), None)
        if not row:
            raise HTTPException(404, "نسخه پیدا نشد")
        if row.get("active"):
            raise HTTPException(409, "ابتدا نسخه دیگری را فعال کنید؛ حذف نسخه فعال مجاز نیست")
        filename = row.get("filename", "")
        if not filename or Path(filename).name != filename:
            raise HTTPException(400, "مسیر فایل نسخه معتبر نیست")
        (UPLOAD_ROOT / filename).unlink(missing_ok=True)
        _write_releases([item for item in rows if item.get("id") != release_id])
    db.add(AuditLog(user_id=user.id, action="ANDROID_RELEASE_DELETED", resource=f"ANDROID_RELEASE:{release_id}"))
    await db.commit()
    return {"ok": True, "deleted_id": release_id}


@router.get("/android-releases/{release_id}/download")
async def download_android_release(release_id: str):
    row = next((item for item in _read_releases() if item.get("id") == release_id), None)
    if not row:
        raise HTTPException(404, "نسخه پیدا نشد")
    filename = row.get("filename", "")
    if not filename or Path(filename).name != filename:
        raise HTTPException(404, "فایل نسخه پیدا نشد")
    path = UPLOAD_ROOT / filename
    if not path.is_file():
        raise HTTPException(404, "فایل نسخه روی سرور موجود نیست")
    return FileResponse(path, media_type="application/vnd.android.package-archive", filename=filename)
