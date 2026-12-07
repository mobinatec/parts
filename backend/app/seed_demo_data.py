import asyncio
from sqlalchemy import select, func
from app.db import SessionLocal, engine
from app.models import Part, Supplier, Category, PartBrand

PARTS = [
    ("فیلتر روغن نمونه پژو 206", "DEMO-206-OF01", "filters", "MANN-FILTER", 450000, 18, "نمونه نمایشی", "فیلتر روغن مناسب خودروی پژو 206؛ نمونه نمایشی و غیرقابل سفارش واقعی."),
    ("فیلتر هوا نمونه پژو 207", "DEMO-207-AF01", "filters", "Bosch", 520000, 12, "نمونه نمایشی", "فیلتر هوای نمونه برای کاتالوگ نمایشی قطعه‌یار."),
    ("لنت ترمز جلو نمونه پژو 206", "DEMO-206-BP01", "brakes", "Brembo", 1850000, 8, "نمونه نمایشی", "لنت ترمز جلو؛ اطلاعات قیمت و موجودی صرفاً نمایشی است."),
    ("لنت ترمز عقب نمونه سمند", "DEMO-SAM-BP02", "brakes", "TRW", 1450000, 10, "نمونه نمایشی", "لنت ترمز عقب؛ محصول آزمایشی."),
    ("دیسک ترمز نمونه پژو پارس", "DEMO-PAR-BD01", "brakes", "Brembo", 3200000, 6, "نمونه نمایشی", "دیسک ترمز؛ اطلاعات غیرواقعی برای نمایش رابط کاربری."),
    ("شمع موتور نمونه TU5", "DEMO-TU5-SP01", "engine", "NGK", 680000, 24, "نمونه نمایشی", "شمع موتور نمونه برای موتور TU5."),
    ("تسمه تایم نمونه TU5", "DEMO-TU5-TB01", "engine", "Gates", 2100000, 9, "نمونه نمایشی", "تسمه تایم؛ نمونه نمایشی."),
    ("واتر پمپ نمونه پژو 405", "DEMO-405-WP01", "cooling", "Valeo", 1750000, 7, "نمونه نمایشی", "واتر پمپ سیستم خنک‌کاری؛ نمونه نمایشی."),
    ("رادیاتور نمونه سمند", "DEMO-SAM-RA01", "cooling", "Mahle", 4900000, 4, "نمونه نمایشی", "رادیاتور آب؛ قیمت و موجودی ساختگی و نمایشی."),
    ("ترموستات نمونه پژو 206", "DEMO-206-TH01", "cooling", "Mahle", 750000, 15, "نمونه نمایشی", "ترموستات؛ نمونه نمایشی."),
    ("پمپ بنزین نمونه پراید", "DEMO-PRI-FP01", "fuel-system", "Denso", 2350000, 5, "نمونه نمایشی", "پمپ بنزین؛ اطلاعات آزمایشی."),
    ("انژکتور نمونه سمند", "DEMO-SAM-IN01", "fuel-system", "Bosch", 1950000, 8, "نمونه نمایشی", "انژکتور سوخت؛ نمونه نمایشی."),
    ("کمک فنر جلو نمونه پژو 206", "DEMO-206-SH01", "suspension", "KYB", 2850000, 6, "نمونه نمایشی", "کمک فنر جلو؛ داده آزمایشی."),
    ("بلبرینگ چرخ نمونه ال 90", "DEMO-L90-WB01", "suspension", "SKF", 1650000, 11, "نمونه نمایشی", "بلبرینگ چرخ؛ نمونه نمایشی."),
    ("سیبک فرمان نمونه تیبا", "DEMO-TIB-TR01", "steering", "Meyle", 890000, 13, "نمونه نمایشی", "سیبک فرمان؛ داده نمایشی."),
    ("کیت کلاچ نمونه پژو 405", "DEMO-405-CL01", "clutch", "Sachs", 6800000, 3, "نمونه نمایشی", "کیت کلاچ؛ اطلاعات غیرواقعی برای نمایش."),
    ("دیسک و صفحه نمونه پراید", "DEMO-PRI-CL02", "clutch", "LuK", 3900000, 5, "نمونه نمایشی", "دیسک و صفحه کلاچ؛ نمونه نمایشی."),
    ("باتری نمونه 60 آمپر", "DEMO-BAT-60A", "battery", "Bosch", 5200000, 7, "نمونه نمایشی", "باتری خودرو؛ قیمت و موجودی نمایشی."),
    ("دینام نمونه پژو 206", "DEMO-206-AL01", "electrical", "Valeo", 7400000, 2, "نمونه نمایشی", "دینام خودرو؛ نمونه نمایشی."),
    ("استارت نمونه پراید", "DEMO-PRI-ST01", "electrical", "Denso", 4300000, 4, "نمونه نمایشی", "استارت خودرو؛ اطلاعات آزمایشی."),
    ("چراغ جلو نمونه پژو 207", "DEMO-207-HL01", "lighting", "HELLA", 3600000, 6, "نمونه نمایشی", "چراغ جلو؛ نمونه نمایشی."),
    ("چراغ عقب نمونه دنا", "DEMO-DEN-TL01", "lighting", "Valeo", 2400000, 5, "نمونه نمایشی", "چراغ عقب؛ اطلاعات نمایشی."),
    ("فیلتر کابین نمونه تارا", "DEMO-TAR-CF01", "filters", "MANN-FILTER", 620000, 16, "نمونه نمایشی", "فیلتر کابین؛ نمونه نمایشی."),
    ("کمپرسور کولر نمونه سمند", "DEMO-SAM-AC01", "air-conditioning", "Denso", 12500000, 2, "نمونه نمایشی", "کمپرسور کولر؛ داده نمایشی."),
    ("آینه جانبی نمونه پژو پارس", "DEMO-PAR-MR01", "glass-mirrors", "Valeo", 1850000, 8, "نمونه نمایشی", "آینه جانبی؛ نمونه نمایشی."),
    ("چراغ مه‌شکن نمونه دنا", "DEMO-DEN-FO01", "lighting", "HELLA", 1250000, 10, "نمونه نمایشی", "چراغ مه‌شکن؛ داده آزمایشی."),
    ("فیلتر روغن نمونه تویوتا کرولا", "DEMO-COR-OF01", "filters", "Denso", 850000, 9, "نمونه نمایشی", "فیلتر روغن؛ نمونه نمایشی برای خودروهای وارداتی."),
    ("لنت ترمز نمونه هیوندای توسان", "DEMO-TUC-BP01", "brakes", "Brembo", 4200000, 3, "نمونه نمایشی", "لنت ترمز؛ اطلاعات غیرواقعی."),
    ("تسمه دینام نمونه ال 90", "DEMO-L90-AB01", "engine", "Dayco", 1150000, 12, "نمونه نمایشی", "تسمه دینام؛ نمونه نمایشی."),
    ("روغن موتور نمونه 5W-40", "DEMO-OIL-5W40", "lubrication", "Motul", 2800000, 20, "نمونه نمایشی", "روغن موتور؛ قیمت و موجودی صرفاً برای نمایش هستند."),
]

SUPPLIERS = [
    ("تأمین نمونه آریا", "تهران", "نمونه نمایشی — تأمین‌کننده آزمایشی قطعات خودرو در تهران."),
    ("بازرگانی نمونه پارس", "کرج", "نمونه نمایشی — پروفایل آزمایشی تأمین قطعات مصرفی."),
    ("مرکز نمونه یدک شرق", "مشهد", "نمونه نمایشی — اطلاعات این تأمین‌کننده واقعی نیست."),
    ("تأمین قطعات نمونه سپاهان", "اصفهان", "نمونه نمایشی — پروفایل نمایشی شبکه تأمین."),
    ("فروشگاه نمونه کارون", "اهواز", "نمونه نمایشی — اطلاعات تماس و فعالیت واقعی ثبت نشده است."),
    ("تأمین نمونه آذین", "تبریز", "نمونه نمایشی — تأمین‌کننده فرضی برای نمایش سایت."),
    ("بازرگانی نمونه خزر", "رشت", "نمونه نمایشی — پروفایل آزمایشی قطعات خودرو."),
    ("مرکز نمونه جنوب", "شیراز", "نمونه نمایشی — این پروفایل قابل سفارش یا تماس واقعی نیست."),
]

async def main():
    async with SessionLocal() as db:
        categories = {
            x.slug: x for x in (await db.scalars(select(Category))).all()
        }
        brands = {
            x.name: x for x in (await db.scalars(select(PartBrand))).all()
        }

        added_parts = 0
        skipped_parts = 0

        for name, oem, cat_slug, brand_name, price, stock, warranty, description in PARTS:
            exists = await db.scalar(select(Part.id).where(Part.oem == oem))
            if exists:
                skipped_parts += 1
                continue

            category = categories.get(cat_slug)
            brand = brands.get(brand_name)
            if category is None or brand is None:
                raise RuntimeError(
                    f"Missing category or brand: {cat_slug} / {brand_name}"
                )

            db.add(Part(
                name=name,
                oem=oem,
                category=category.name,
                category_id=category.id,
                brand=brand.name,
                brand_id=brand.id,
                price=price,
                stock=stock,
                warranty=warranty,
                description=description,
                active=True,
            ))
            added_parts += 1

        added_suppliers = 0
        skipped_suppliers = 0

        for name, city, description in SUPPLIERS:
            exists = await db.scalar(
                select(Supplier.id).where(Supplier.name == name)
            )
            if exists:
                skipped_suppliers += 1
                continue

            db.add(Supplier(
                name=name,
                city=city,
                verified=False,
                rating=0,
                delivery_days=0,
                phone="",
                description=description,
                owner_user_id=None,
            ))
            added_suppliers += 1

        await db.commit()

        part_count = await db.scalar(select(func.count()).select_from(Part))
        supplier_count = await db.scalar(select(func.count()).select_from(Supplier))

        print(f"Demo parts added: {added_parts}; already present: {skipped_parts}")
        print(f"Demo suppliers added: {added_suppliers}; already present: {skipped_suppliers}")
        print(f"Total parts in database: {part_count}")
        print(f"Total suppliers in database: {supplier_count}")

    await engine.dispose()

if __name__ == "__main__":
    asyncio.run(main())
