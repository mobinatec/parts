from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text
from ..db import get_db
from ..models import Supplier, SupplierInventory, Part, Notification, User
from ..integrations import send_sms_event, get_plugin
from ..core.deps import current_user, require_roles

router = APIRouter(prefix='/inventory', tags=['Supplier inventory'])

async def owned_supplier(user, db):
    supplier = await db.scalar(select(Supplier).where(Supplier.owner_user_id == user.id))
    if supplier:
        return supplier

    # Claim an unowned supplier profile with the same verified login phone, if one exists.
    supplier = await db.scalar(select(Supplier).where(
        Supplier.phone == user.phone, Supplier.owner_user_id.is_(None)
    ))
    if supplier:
        supplier.owner_user_id = user.id
    else:
        # Self-heal supplier accounts created before automatic profile provisioning was added.
        supplier = Supplier(
            name=f'{user.full_name} - {user.phone}', city='', verified=False,
            rating=0, delivery_days=0, phone=user.phone,
            description='پروفایل اولیه تأمین‌کننده؛ تکمیل اطلاعات شرکت در مرحله بعد.',
            owner_user_id=user.id
        )
        db.add(supplier)
    await db.commit()
    await db.refresh(supplier)
    return supplier

def serialize(row, part, supplier=None):
    return {
        'id': row.id, 'supplier_id': row.supplier_id, 'supplier_name': supplier.name if supplier else None,
        'part_id': row.part_id, 'part_name': part.name, 'oem': part.oem, 'category': part.category,
        'brand': part.brand, 'image_url': part.image_url, 'stock': row.stock,
        'unit_price': float(row.unit_price or 0), 'sku': row.sku, 'condition': row.condition,
        'note': row.note, 'updated_at': row.updated_at.isoformat() if row.updated_at else None
    }

@router.get('/mine')
async def mine(user=Depends(require_roles('SUPPLIER','SUPPLIER_ADMIN')), db: AsyncSession=Depends(get_db)):
    supplier = await owned_supplier(user, db)
    rows = (await db.execute(select(SupplierInventory, Part).join(Part, Part.id == SupplierInventory.part_id)
        .where(SupplierInventory.supplier_id == supplier.id).order_by(Part.name))).all()
    return [serialize(row, part, supplier) for row, part in rows]

@router.get('/part/{part_id}')
async def for_part(part_id: int, db: AsyncSession=Depends(get_db)):
    part = await db.get(Part, part_id)
    if not part or not part.active:
        raise HTTPException(status_code=404, detail='قطعه پیدا نشد')
    rows = (await db.execute(select(SupplierInventory, Supplier).join(Supplier, Supplier.id == SupplierInventory.supplier_id)
        .where(SupplierInventory.part_id == part_id, SupplierInventory.stock > 0, SupplierInventory.approval_status == 'APPROVED')
        .order_by(Supplier.verified.desc(), Supplier.rating.desc(), SupplierInventory.unit_price))).all()
    return [{
        'id': row.id, 'supplier_id': supplier.id, 'supplier_name': supplier.name, 'city': supplier.city,
        'verified': supplier.verified, 'rating': float(supplier.rating or 0),
        'delivery_days': supplier.delivery_days, 'stock': row.stock,
        'unit_price': float(row.unit_price or 0), 'sku': row.sku, 'condition': row.condition,
        'note': row.note, 'updated_at': row.updated_at.isoformat() if row.updated_at else None
    } for row, supplier in rows]

@router.post('', status_code=201)
async def upsert(data: dict, user=Depends(require_roles('SUPPLIER','SUPPLIER_ADMIN')), db: AsyncSession=Depends(get_db)):
    supplier = await owned_supplier(user, db)
    try:
        part_id = int(data.get('part_id'))
        stock = int(data.get('stock', 0))
        unit_price = float(data.get('unit_price', 0))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail='شناسه قطعه، موجودی و قیمت معتبر نیست.')
    part = await db.get(Part, part_id)
    if not part or not part.active:
        raise HTTPException(status_code=404, detail='قطعه فعال پیدا نشد.')
    if stock < 0 or stock > 10000000 or unit_price < 0 or unit_price > 1000000000000:
        raise HTTPException(status_code=422, detail='موجودی یا قیمت خارج از محدوده مجاز است.')
    condition = str(data.get('condition') or 'NEW').upper()
    if condition not in {'NEW','USED','REFURBISHED'}:
        raise HTTPException(status_code=422, detail='وضعیت کالا معتبر نیست.')
    row = await db.scalar(select(SupplierInventory).where(
        SupplierInventory.supplier_id == supplier.id, SupplierInventory.part_id == part_id))
    old_stock = int(row.stock or 0) if row else 0
    if row:
        row.stock = stock
        row.unit_price = unit_price
        row.sku = str(data.get('sku') or '')[:100]
        row.condition = condition
        row.note = str(data.get('note') or '')[:1000]
        row.approval_status = 'PENDING'; row.approval_note = ''; row.reviewed_at = None; row.reviewed_by = None
    else:
        row = SupplierInventory(supplier_id=supplier.id, part_id=part_id, stock=stock,
            unit_price=unit_price, sku=str(data.get('sku') or '')[:100],
            condition=condition, note=str(data.get('note') or '')[:1000], approval_status='PENDING')
        db.add(row)
    await db.commit()
    if old_stock <= 0 and stock > 0:
        watchers = (await db.execute(
            select(text('user_id')).select_from(text('stock_watches')).where(
                text('part_id=:pid AND active=TRUE')
            ), {"pid": part.id}
        )).scalars().all()
        notification_body = f'موجودی «{part.name}» دوباره ثبت شد. برای مشاهده کالا وارد استاتور شوید.'
        for watcher_id in watchers:
            db.add(Notification(user_id=watcher_id, title='کالا دوباره موجود شد',
                body=notification_body, kind='BACK_IN_STOCK'))
        if watchers:
            push_tokens = []
            for watcher_id in watchers:
                tokens = (await db.execute(text("""
                    SELECT d.token FROM marketing_devices d
                    JOIN marketing_preferences p ON p.user_id=d.user_id
                    WHERE d.user_id=:uid AND d.active=TRUE
                    AND p.marketing_opt_in=TRUE AND p.push_opt_in=TRUE
                """), {"uid": watcher_id})).scalars().all()
                push_tokens.extend(tokens)
            if push_tokens:
                from .marketing import _push_fcm
                await _push_fcm(push_tokens, 'کالا دوباره موجود شد', notification_body, f'/product/{part.id}')
            for watcher_id in watchers:
                sms_opt_in = (await db.execute(text("""
                    SELECT p.sms_opt_in, u.phone FROM marketing_preferences p
                    JOIN users u ON u.id=p.user_id WHERE p.user_id=:uid AND p.marketing_opt_in=TRUE
                """), {"uid": watcher_id})).first()
                if sms_opt_in and sms_opt_in[0] and sms_opt_in[1]:
                    try:
                        active_sms = await get_plugin(db, "sms_active")
                        selected_provider = str(active_sms["config"].get("provider") or "").lower() if active_sms["enabled"] else "melipayamak"
                        sms_provider = await get_plugin(db, selected_provider)
                        if selected_provider == "smsir" and sms_provider["config"].get("sandbox_mode", True):
                            continue
                        await send_sms_event(db, sms_opt_in[1], "marketing_campaign",
                            {"title": "کالا دوباره موجود شد", "body": notification_body, "url": f'/product/{part.id}'},
                            notification_body)
                    except Exception:
                        pass
            await db.execute(text(
                "UPDATE stock_watches SET active=FALSE WHERE part_id=:pid AND active=TRUE"
            ), {"pid": part.id})
        await db.commit()
    await db.refresh(row)
    return {**serialize(row, part, supplier), 'approval_status': row.approval_status, 'approval_note': row.approval_note, 'message': 'برای انتشار عمومی در انتظار تأیید مدیر است.'}

@router.delete('/{inventory_id}')
async def delete(inventory_id: int, user=Depends(require_roles('SUPPLIER','SUPPLIER_ADMIN')), db: AsyncSession=Depends(get_db)):
    supplier = await owned_supplier(user, db)
    row = await db.get(SupplierInventory, inventory_id)
    if not row or row.supplier_id != supplier.id:
        raise HTTPException(status_code=404, detail='رکورد موجودی پیدا نشد.')
    await db.delete(row)
    await db.commit()
    return {'deleted': True, 'id': inventory_id}
