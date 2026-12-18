from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from ..db import get_db
from ..models import Vehicle, Part, VehiclePartFitment
from ..core.deps import require_roles

router = APIRouter(prefix='/fitments', tags=['Vehicle compatibility'])

@router.get('')
async def list_fitments(
    vehicle_id: int = Query(..., gt=0),
    q: str = Query(default='', max_length=120),
    db: AsyncSession = Depends(get_db)
):
    vehicle = await db.get(Vehicle, vehicle_id)
    if not vehicle or not vehicle.is_active:
        raise HTTPException(status_code=404, detail='خودرو پیدا نشد')
    stmt = select(VehiclePartFitment, Part).join(Part, Part.id == VehiclePartFitment.part_id).where(
        VehiclePartFitment.vehicle_id == vehicle_id,
        VehiclePartFitment.verified.is_(True),
        Part.active.is_(True)
    )
    if q.strip():
        term = f'%{q.strip()}%'
        stmt = stmt.where((Part.name.ilike(term)) | (Part.oem.ilike(term)) | (Part.brand.ilike(term)) | (Part.category.ilike(term)))
    rows = (await db.execute(stmt.order_by(Part.category, Part.name).limit(100))).all()
    return [{
        'fitment_id': fitment.id,
        'vehicle_id': vehicle.id,
        'vehicle': f'{vehicle.brand} {vehicle.model}',
        'part_id': part.id,
        'name': part.name,
        'oem': part.oem,
        'category': part.category,
        'brand': part.brand,
        'price': float(part.price or 0),
        'price_on_request': bool(part.price_on_request),
        'stock': part.stock,
        'image_url': part.image_url,
        'note': fitment.note
    } for fitment, part in rows]


@router.get('/admin/list')
async def admin_fitments(user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession=Depends(get_db)):
    rows = (await db.execute(select(VehiclePartFitment, Vehicle, Part)
        .join(Vehicle, Vehicle.id == VehiclePartFitment.vehicle_id)
        .join(Part, Part.id == VehiclePartFitment.part_id)
        .order_by(Vehicle.brand, Vehicle.model, Part.name))).all()
    return [{
        'id': fitment.id, 'vehicle_id': vehicle.id, 'vehicle': f'{vehicle.brand} {vehicle.model}',
        'part_id': part.id, 'part': part.name, 'oem': part.oem,
        'note': fitment.note, 'verified': fitment.verified
    } for fitment, vehicle, part in rows]

@router.post('', status_code=201)
async def create_fitment(data: dict, user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession=Depends(get_db)):
    try:
        vehicle_id = int(data.get('vehicle_id'))
        part_id = int(data.get('part_id'))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail='شناسه خودرو و قطعه الزامی است')
    vehicle = await db.get(Vehicle, vehicle_id)
    part = await db.get(Part, part_id)
    if not vehicle or not part:
        raise HTTPException(status_code=404, detail='خودرو یا قطعه پیدا نشد')
    existing = await db.scalar(select(VehiclePartFitment).where(
        VehiclePartFitment.vehicle_id == vehicle_id,
        VehiclePartFitment.part_id == part_id
    ))
    if existing:
        existing.note = str(data.get('note') or '')[:1000]
        existing.verified = bool(data.get('verified', False))
        row = existing
    else:
        row = VehiclePartFitment(
            vehicle_id=vehicle_id, part_id=part_id,
            note=str(data.get('note') or '')[:1000],
            verified=bool(data.get('verified', False))
        )
        db.add(row)
    await db.commit()
    await db.refresh(row)
    return {'id': row.id, 'vehicle_id': row.vehicle_id, 'part_id': row.part_id, 'note': row.note, 'verified': row.verified}

@router.delete('/{fitment_id}')
async def delete_fitment(fitment_id: int, user=Depends(require_roles('ADMIN','SUPER_ADMIN')), db: AsyncSession=Depends(get_db)):
    row = await db.get(VehiclePartFitment, fitment_id)
    if not row:
        raise HTTPException(status_code=404, detail='رابط سازگاری پیدا نشد')
    await db.delete(row)
    await db.commit()
    return {'deleted': True, 'id': fitment_id}
