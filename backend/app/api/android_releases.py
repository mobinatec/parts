from __future__ import annotations

import hashlib
import os
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.deps import require_roles
from ..db import get_db
from ..models import AndroidRelease, AuditLog

router = APIRouter(tags=["Android app releases"])
admin = Depends(require_roles("ADMIN", "SUPER_ADMIN"))
UPLOAD_ROOT = Path(os.getenv("UPLOAD_DIR", "/app/uploads")) / "android-releases"
MAX_APK_SIZE = 150 * 1024 * 1024


def _public_row(row: AndroidRelease) -> dict:
    return {
        "id": row.id,
        "version": row.version,
        "version_code": row.version_code,
        "release_notes": row.release_notes,
        "filename": row.filename,
        "size": row.size,
        "sha256": row.sha256,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "active": row.active,
    }


@router.get("/android-releases/latest")
async def latest_android_release(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(AndroidRelease)
        .where(AndroidRelease.active.is_(True))
        .order_by(AndroidRelease.version_code.desc())
        .limit(1)
    )
    active = result.scalar_one_or_none()
    if not active:
        return {"available": False}
    return {
        "available": True,
        **_public_row(active),
        "download_url": "/api/v1/android-releases/latest/download",
    }


@router.get("/admin/android-releases")
async def list_android_releases(user=admin, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(AndroidRelease).order_by(AndroidRelease.created_at.desc())
    )
    return [_public_row(row) for row in result.scalars().all()]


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
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.-]+)?", version):
        raise HTTPException(422, "شماره نسخه معتبر نیست؛ نمونه: 1.0.1")
    if version_code < 1:
        raise HTTPException(422, "کد نسخه باید عددی مثبت باشد")
    if not file.filename or not file.filename.lower().endswith(".apk"):
        raise HTTPException(415, "فقط فایل APK پذیرفته می‌شود")

    UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
    release_id = str(uuid.uuid4())
    filename = f"statour-{version}-{release_id[:8]}.apk"
    target = UPLOAD_ROOT / filename
    size = 0
    digest = hashlib.sha256()
    header = b""
    try:
        with target.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_APK_SIZE:
                    raise HTTPException(413, "حجم فایل APK نباید بیشتر از ۱۵۰ مگابایت باشد")
                digest.update(chunk)
                if len(header) < 4:
                    header += chunk[: 4 - len(header)]
                output.write(chunk)
        if size < 4 or header[:2] != b"PK":
            raise HTTPException(415, "محتوای فایل APK معتبر نیست")

        duplicate = await db.execute(
            select(AndroidRelease).where(
                (AndroidRelease.version_code == version_code)
                | (AndroidRelease.version == version)
            )
        )
        if duplicate.scalar_one_or_none():
            raise HTTPException(409, "این نسخه یا کد نسخه قبلاً ثبت شده است")

        row = AndroidRelease(
            id=release_id,
            version=version,
            version_code=version_code,
            release_notes=release_notes.strip()[:4000],
            filename=filename,
            size=size,
            sha256=digest.hexdigest(),
            active=False,
        )
        db.add(row)
        db.add(AuditLog(user_id=user.id, action="ANDROID_RELEASE_UPLOADED", resource=f"ANDROID_RELEASE:{release_id}"))
        await db.commit()
        await db.refresh(row)
        return _public_row(row)
    except Exception:
        target.unlink(missing_ok=True)
        await db.rollback()
        raise
    finally:
        await file.close()


@router.post("/admin/android-releases/{release_id}/activate")
async def activate_android_release(
    release_id: str, user=admin, db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(AndroidRelease).where(AndroidRelease.id == release_id)
    )
    selected = result.scalar_one_or_none()
    if not selected:
        raise HTTPException(404, "نسخه پیدا نشد")
    if not (UPLOAD_ROOT / selected.filename).is_file():
        raise HTTPException(409, "فایل APK این نسخه روی سرور موجود نیست")
    await db.execute(update(AndroidRelease).values(active=False))
    selected.active = True
    db.add(AuditLog(user_id=user.id, action="ANDROID_RELEASE_ACTIVATED", resource=f"ANDROID_RELEASE:{release_id}"))
    await db.commit()
    return {"ok": True, "active_id": release_id}


@router.delete("/admin/android-releases/{release_id}")
async def delete_android_release(
    release_id: str, user=admin, db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(AndroidRelease).where(AndroidRelease.id == release_id)
    )
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(404, "نسخه پیدا نشد")
    if row.active:
        raise HTTPException(409, "ابتدا نسخه دیگری را فعال کنید؛ حذف نسخه فعال مجاز نیست")
    path = UPLOAD_ROOT / row.filename
    if Path(row.filename).name != row.filename:
        raise HTTPException(400, "مسیر فایل نسخه معتبر نیست")
    db.add(AuditLog(user_id=user.id, action="ANDROID_RELEASE_DELETED", resource=f"ANDROID_RELEASE:{release_id}"))
    await db.delete(row)
    await db.commit()
    path.unlink(missing_ok=True)
    return {"ok": True, "deleted_id": release_id}


@router.get("/android-releases/latest/download")
async def download_latest_android_release(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(AndroidRelease)
        .where(AndroidRelease.active.is_(True))
        .order_by(AndroidRelease.version_code.desc())
        .limit(1)
    )
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(404, "نسخه فعالی برای دانلود ثبت نشده است")
    if Path(row.filename).name != row.filename:
        raise HTTPException(404, "فایل نسخه معتبر نیست")
    path = UPLOAD_ROOT / row.filename
    if not path.is_file():
        raise HTTPException(404, "فایل نسخه روی سرور موجود نیست")
    return FileResponse(
        path,
        media_type="application/vnd.android.package-archive",
        filename=f"Statour-Android-v{row.version}.apk",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/android-releases/{release_id}/download")
async def download_android_release(release_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(AndroidRelease).where(AndroidRelease.id == release_id)
    )
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(404, "نسخه پیدا نشد")
    if Path(row.filename).name != row.filename:
        raise HTTPException(404, "فایل نسخه معتبر نیست")
    path = UPLOAD_ROOT / row.filename
    if not path.is_file():
        raise HTTPException(404, "فایل نسخه روی سرور موجود نیست")
    return FileResponse(
        path,
        media_type="application/vnd.android.package-archive",
        filename=f"Statour-Android-v{row.version}.apk",
    )
