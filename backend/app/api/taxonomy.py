from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..models import Category, PartBrand, SiteContent

router = APIRouter(tags=["Catalog taxonomy"])


@router.get("/categories")
async def list_categories(db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(
        select(Category)
        .where(Category.is_active.is_(True))
        .order_by(Category.sort_order, Category.name)
    )).all()

    return [
        {
            "id": x.id,
            "name": x.name,
            "slug": x.slug,
            "description": x.description,
            "image_url": x.image_url,
            "parent_id": x.parent_id,
        }
        for x in rows
    ]


@router.get("/brands")
async def list_part_brands(db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(
        select(PartBrand)
        .where(PartBrand.is_active.is_(True))
        .order_by(PartBrand.name)
    )).all()

    return [
        {
            "id": x.id,
            "name": x.name,
            "slug": x.slug,
            "country": x.country,
            "description": x.description,
        }
        for x in rows
    ]

@router.get("/site-content")
async def public_site_content(db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(SiteContent))).all()
    return {x.content_key: x.value for x in rows}
