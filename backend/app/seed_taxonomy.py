import asyncio
from sqlalchemy import select
from app.db import SessionLocal, engine
from app.models import Base, Category, PartBrand

CATEGORIES = [
    ("موتور و متعلقات", "engine"),
    ("سیستم سوخت‌رسانی", "fuel-system"),
    ("سیستم خنک‌کاری", "cooling"),
    ("سیستم روغن‌کاری", "lubrication"),
    ("سیستم ترمز", "brakes"),
    ("جلوبندی و تعلیق", "suspension"),
    ("فرمان", "steering"),
    ("گیربکس و انتقال قدرت", "transmission"),
    ("کلاچ", "clutch"),
    ("برق و الکترونیک", "electrical"),
    ("روشنایی و چراغ‌ها", "lighting"),
    ("فیلترها", "filters"),
    ("سیستم تهویه و کولر", "air-conditioning"),
    ("بدنه و قطعات ظاهری", "body"),
    ("شیشه و آینه", "glass-mirrors"),
    ("داخلی و تزئینات کابین", "interior"),
    ("اگزوز و آلایندگی", "exhaust"),
    ("لاستیک و رینگ", "tires-wheels"),
    ("باتری", "battery"),
    ("لوازم مصرفی و سرویس", "service-consumables"),
]

BRANDS = [
    ("Bosch", "bosch", "آلمان"),
    ("Denso", "denso", "ژاپن"),
    ("Valeo", "valeo", "فرانسه"),
    ("Mahle", "mahle", "آلمان"),
    ("MANN-FILTER", "mann-filter", "آلمان"),
    ("NGK", "ngk", "ژاپن"),
    ("Aisin", "aisin", "ژاپن"),
    ("SKF", "skf", "سوئد"),
    ("Gates", "gates", "آمریکا"),
    ("Continental", "continental", "آلمان"),
    ("Brembo", "brembo", "ایتالیا"),
    ("TRW", "trw", "آلمان"),
    ("KYB", "kyb", "ژاپن"),
    ("Sachs", "sachs", "آلمان"),
    ("LuK", "luk", "آلمان"),
    ("Exedy", "exedy", "ژاپن"),
    ("Febi Bilstein", "febi-bilstein", "آلمان"),
    ("HELLA", "hella", "آلمان"),
    ("Delphi", "delphi", "بریتانیا"),
    ("Dayco", "dayco", "ایتالیا"),
    ("Motul", "motul", "فرانسه"),
    ("TotalEnergies", "totalenergies", "فرانسه"),
    ("3M", "3m", "آمریکا"),
    ("Meyle", "meyle", "آلمان"),
]


async def main():
    async with SessionLocal() as db:
        added_categories = 0
        added_brands = 0

        for order, (name, slug) in enumerate(CATEGORIES, start=1):
            exists = await db.scalar(
                select(Category.id).where(Category.slug == slug)
            )
            if exists is None:
                db.add(Category(
                    name=name,
                    slug=slug,
                    description="",
                    sort_order=order,
                    is_active=True,
                ))
                added_categories += 1

        for name, slug, country in BRANDS:
            exists = await db.scalar(
                select(PartBrand.id).where(PartBrand.slug == slug)
            )
            if exists is None:
                db.add(PartBrand(
                    name=name,
                    slug=slug,
                    country=country,
                    description="",
                    is_active=True,
                ))
                added_brands += 1

        await db.commit()

        category_count = await db.scalar(
            select(__import__("sqlalchemy").func.count()).select_from(Category)
        )
        brand_count = await db.scalar(
            select(__import__("sqlalchemy").func.count()).select_from(PartBrand)
        )

        print(f"Categories added: {added_categories}")
        print(f"Brands added: {added_brands}")
        print(f"Total categories: {category_count}")
        print(f"Total brands: {brand_count}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        asyncio.run(engine.dispose())
