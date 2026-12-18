import asyncio
from sqlalchemy import select, func
from app.db import SessionLocal, engine
from app.models import Part, Supplier, Category, PartBrand

PARTS = [
    ("فیلتر روغن نمونه پژو 206", "DEMO-206-OF01", "filters", "MANN-FILTER", 450000, 18, "نمونه اطلاعات نمونه", "فیلتر روغن مناسب خودروی پژو 206؛ نمونه اطلاعات نمونه و غیرقابل سفارش واقعی."),
    ("فیلتر هوا نمونه پژو 207", "DEMO-207-AF01", "filters", "Bosch", 520000, 12, "نمونه اطلاعات نمونه", "فیلتر هوای نمونه برای کاتالوگ اطلاعات نمونه استاتور."),
    ("لنت ترمز جلو نمونه پژو 206", "DEMO-206-BP01", "brakes", "Brembo", 1850000, 8, "نمونه اطلاعات نمونه", "لنت ترمز جلو؛ اطلاعات قیمت و موجودی صرفاً اطلاعات نمونه است."),
    ("لنت ترمز عقب نمونه سمند", "DEMO-SAM-BP02", "brakes", "TRW", 1450000, 10, "نمونه اطلاعات نمونه", "لنت ترمز عقب؛ محصول غیرفعال."),
    ("دیسک ترمز نمونه پژو پارس", "DEMO-PAR-BD01", "brakes", "Brembo", 3200000, 6, "نمونه اطلاعات نمونه", "دیسک ترمز؛ اطلاعات غیرواقعی برای مشاهده رابط کاربری."),
    ("شمع موتور نمونه TU5", "DEMO-TU5-SP01", "engine", "NGK", 680000, 24, "نمونه اطلاعات نمونه", "شمع موتور نمونه برای موتور TU5."),
    ("تسمه تایم نمونه TU5", "DEMO-TU5-TB01", "engine", "Gates", 2100000, 9, "نمونه اطلاعات نمونه", "تسمه تایم؛ نمونه اطلاعات نمونه."),
    ("واتر پمپ نمونه پژو 405", "DEMO-405-WP01", "cooling", "Valeo", 1750000, 7, "نمونه اطلاعات نمونه", "واتر پمپ سیستم خنک‌کاری؛ نمونه اطلاعات نمونه."),
    ("رادیاتور نمونه سمند", "DEMO-SAM-RA01", "cooling", "Mahle", 4900000, 4, "نمونه اطلاعات نمونه", "رادیاتور آب؛ قیمت و موجودی ساختگی و اطلاعات نمونه."),
    ("ترموستات نمونه پژو 206", "DEMO-206-TH01", "cooling", "Mahle", 750000, 15, "نمونه اطلاعات نمونه", "ترموستات؛ نمونه اطلاعات نمونه."),
    ("پمپ بنزین نمونه پراید", "DEMO-PRI-FP01", "fuel-system", "Denso", 2350000, 5, "نمونه اطلاعات نمونه", "پمپ بنزین؛ اطلاعات غیرفعال."),
    ("انژکتور نمونه سمند", "DEMO-SAM-IN01", "fuel-system", "Bosch", 1950000, 8, "نمونه اطلاعات نمونه", "انژکتور سوخت؛ نمونه اطلاعات نمونه."),
    ("کمک فنر جلو نمونه پژو 206", "DEMO-206-SH01", "suspension", "KYB", 2850000, 6, "نمونه اطلاعات نمونه", "کمک فنر جلو؛ داده غیرفعال."),
    ("بلبرینگ چرخ نمونه ال 90", "DEMO-L90-WB01", "suspension", "SKF", 1650000, 11, "نمونه اطلاعات نمونه", "بلبرینگ چرخ؛ نمونه اطلاعات نمونه."),
    ("سیبک فرمان نمونه تیبا", "DEMO-TIB-TR01", "steering", "Meyle", 890000, 13, "نمونه اطلاعات نمونه", "سیبک فرمان؛ داده اطلاعات نمونه."),
    ("کیت کلاچ نمونه پژو 405", "DEMO-405-CL01", "clutch", "Sachs", 6800000, 3, "نمونه اطلاعات نمونه", "کیت کلاچ؛ اطلاعات غیرواقعی برای مشاهده."),
    ("دیسک و صفحه نمونه پراید", "DEMO-PRI-CL02", "clutch", "LuK", 3900000, 5, "نمونه اطلاعات نمونه", "دیسک و صفحه کلاچ؛ نمونه اطلاعات نمونه."),
    ("باتری نمونه 60 آمپر", "DEMO-BAT-60A", "battery", "Bosch", 5200000, 7, "نمونه اطلاعات نمونه", "باتری خودرو؛ قیمت و موجودی اطلاعات نمونه."),
    ("دینام نمونه پژو 206", "DEMO-206-AL01", "electrical", "Valeo", 7400000, 2, "نمونه اطلاعات نمونه", "دینام خودرو؛ نمونه اطلاعات نمونه."),
    ("استارت نمونه پراید", "DEMO-PRI-ST01", "electrical", "Denso", 4300000, 4, "نمونه اطلاعات نمونه", "استارت خودرو؛ اطلاعات غیرفعال."),
    ("چراغ جلو نمونه پژو 207", "DEMO-207-HL01", "lighting", "HELLA", 3600000, 6, "نمونه اطلاعات نمونه", "چراغ جلو؛ نمونه اطلاعات نمونه."),
    ("چراغ عقب نمونه دنا", "DEMO-DEN-TL01", "lighting", "Valeo", 2400000, 5, "نمونه اطلاعات نمونه", "چراغ عقب؛ اطلاعات اطلاعات نمونه."),
    ("فیلتر کابین نمونه تارا", "DEMO-TAR-CF01", "filters", "MANN-FILTER", 620000, 16, "نمونه اطلاعات نمونه", "فیلتر کابین؛ نمونه اطلاعات نمونه."),
    ("کمپرسور کولر نمونه سمند", "DEMO-SAM-AC01", "air-conditioning", "Denso", 12500000, 2, "نمونه اطلاعات نمونه", "کمپرسور کولر؛ داده اطلاعات نمونه."),
    ("آینه جانبی نمونه پژو پارس", "DEMO-PAR-MR01", "glass-mirrors", "Valeo", 1850000, 8, "نمونه اطلاعات نمونه", "آینه جانبی؛ نمونه اطلاعات نمونه."),
    ("چراغ مه‌شکن نمونه دنا", "DEMO-DEN-FO01", "lighting", "HELLA", 1250000, 10, "نمونه اطلاعات نمونه", "چراغ مه‌شکن؛ داده غیرفعال."),
    ("فیلتر روغن نمونه تویوتا کرولا", "DEMO-COR-OF01", "filters", "Denso", 850000, 9, "نمونه اطلاعات نمونه", "فیلتر روغن؛ نمونه اطلاعات نمونه برای خودروهای وارداتی."),
    ("لنت ترمز نمونه هیوندای توسان", "DEMO-TUC-BP01", "brakes", "Brembo", 4200000, 3, "نمونه اطلاعات نمونه", "لنت ترمز؛ اطلاعات غیرواقعی."),
    ("تسمه دینام نمونه ال 90", "DEMO-L90-AB01", "engine", "Dayco", 1150000, 12, "نمونه اطلاعات نمونه", "تسمه دینام؛ نمونه اطلاعات نمونه."),
    ("روغن موتور نمونه 5W-40", "DEMO-OIL-5W40", "lubrication", "Motul", 2800000, 20, "نمونه اطلاعات نمونه", "روغن موتور؛ قیمت و موجودی صرفاً برای مشاهده هستند."),
]

SUPPLIERS = [
    ("تأمین نمونه آریا", "تهران", "نمونه اطلاعات نمونه — تأمین‌کننده غیرفعال قطعات خودرو در تهران."),
    ("بازرگانی نمونه پارس", "کرج", "نمونه اطلاعات نمونه — پروفایل غیرفعال تأمین قطعات مصرفی."),
    ("مرکز نمونه یدک شرق", "مشهد", "نمونه اطلاعات نمونه — اطلاعات این تأمین‌کننده واقعی نیست."),
    ("تأمین قطعات نمونه سپاهان", "اصفهان", "نمونه اطلاعات نمونه — پروفایل اطلاعات نمونه شبکه تأمین."),
    ("فروشگاه نمونه کارون", "اهواز", "نمونه اطلاعات نمونه — اطلاعات تماس و فعالیت واقعی ثبت نشده است."),
    ("تأمین نمونه آذین", "تبریز", "نمونه اطلاعات نمونه — تأمین‌کننده فرضی برای مشاهده سایت."),
    ("بازرگانی نمونه خزر", "رشت", "نمونه اطلاعات نمونه — پروفایل غیرفعال قطعات خودرو."),
    ("مرکز نمونه جنوب", "شیراز", "نمونه اطلاعات نمونه — این پروفایل قابل سفارش یا تماس واقعی نیست."),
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
