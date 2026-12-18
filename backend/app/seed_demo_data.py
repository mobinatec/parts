import asyncio
from sqlalchemy import select, func
from app.db import SessionLocal, engine
from app.models import Part, Supplier, Category, PartBrand

PARTS = [
    ("فیلتر روغن پژو 206", "DEMO-206-OF01", "filters", "MANN-FILTER", 450000, 18, "اطلاعات ثبت‌نشده", "فیلتر روغن مناسب خودروی پژو 206؛ اطلاعات ثبت‌نشده و غیرقابل سفارش واقعی."),
    ("فیلتر هوا پژو 207", "DEMO-207-AF01", "filters", "Bosch", 520000, 12, "اطلاعات ثبت‌نشده", "فیلتر هوای برای کاتالوگ اطلاعات ثبت‌نشده استاتور."),
    ("لنت ترمز جلو پژو 206", "DEMO-206-BP01", "brakes", "Brembo", 1850000, 8, "اطلاعات ثبت‌نشده", "لنت ترمز جلو؛ اطلاعات قیمت و موجودی صرفاً اطلاعات ثبت‌نشده است."),
    ("لنت ترمز عقب سمند", "DEMO-SAM-BP02", "brakes", "TRW", 1450000, 10, "اطلاعات ثبت‌نشده", "لنت ترمز عقب؛ محصول غیرفعال."),
    ("دیسک ترمز پژو پارس", "DEMO-PAR-BD01", "brakes", "Brembo", 3200000, 6, "اطلاعات ثبت‌نشده", "دیسک ترمز؛ اطلاعات ثبت‌نشده برای مشاهده رابط کاربری."),
    ("شمع موتور TU5", "DEMO-TU5-SP01", "engine", "NGK", 680000, 24, "اطلاعات ثبت‌نشده", "شمع موتور برای موتور TU5."),
    ("تسمه تایم TU5", "DEMO-TU5-TB01", "engine", "Gates", 2100000, 9, "اطلاعات ثبت‌نشده", "تسمه تایم؛ اطلاعات ثبت‌نشده."),
    ("واتر پمپ پژو 405", "DEMO-405-WP01", "cooling", "Valeo", 1750000, 7, "اطلاعات ثبت‌نشده", "واتر پمپ سیستم خنک‌کاری؛ اطلاعات ثبت‌نشده."),
    ("رادیاتور سمند", "DEMO-SAM-RA01", "cooling", "Mahle", 4900000, 4, "اطلاعات ثبت‌نشده", "رادیاتور آب؛ قیمت و موجودی ثبت‌نشده و اطلاعات ثبت‌نشده."),
    ("ترموستات پژو 206", "DEMO-206-TH01", "cooling", "Mahle", 750000, 15, "اطلاعات ثبت‌نشده", "ترموستات؛ اطلاعات ثبت‌نشده."),
    ("پمپ بنزین پراید", "DEMO-PRI-FP01", "fuel-system", "Denso", 2350000, 5, "اطلاعات ثبت‌نشده", "پمپ بنزین؛ اطلاعات غیرفعال."),
    ("انژکتور سمند", "DEMO-SAM-IN01", "fuel-system", "Bosch", 1950000, 8, "اطلاعات ثبت‌نشده", "انژکتور سوخت؛ اطلاعات ثبت‌نشده."),
    ("کمک فنر جلو پژو 206", "DEMO-206-SH01", "suspension", "KYB", 2850000, 6, "اطلاعات ثبت‌نشده", "کمک فنر جلو؛ داده غیرفعال."),
    ("بلبرینگ چرخ ال 90", "DEMO-L90-WB01", "suspension", "SKF", 1650000, 11, "اطلاعات ثبت‌نشده", "بلبرینگ چرخ؛ اطلاعات ثبت‌نشده."),
    ("سیبک فرمان تیبا", "DEMO-TIB-TR01", "steering", "Meyle", 890000, 13, "اطلاعات ثبت‌نشده", "سیبک فرمان؛ داده اطلاعات ثبت‌نشده."),
    ("کیت کلاچ پژو 405", "DEMO-405-CL01", "clutch", "Sachs", 6800000, 3, "اطلاعات ثبت‌نشده", "کیت کلاچ؛ اطلاعات ثبت‌نشده برای مشاهده."),
    ("دیسک و صفحه پراید", "DEMO-PRI-CL02", "clutch", "LuK", 3900000, 5, "اطلاعات ثبت‌نشده", "دیسک و صفحه کلاچ؛ اطلاعات ثبت‌نشده."),
    ("باتری 60 آمپر", "DEMO-BAT-60A", "battery", "Bosch", 5200000, 7, "اطلاعات ثبت‌نشده", "باتری خودرو؛ قیمت و موجودی اطلاعات ثبت‌نشده."),
    ("دینام پژو 206", "DEMO-206-AL01", "electrical", "Valeo", 7400000, 2, "اطلاعات ثبت‌نشده", "دینام خودرو؛ اطلاعات ثبت‌نشده."),
    ("استارت پراید", "DEMO-PRI-ST01", "electrical", "Denso", 4300000, 4, "اطلاعات ثبت‌نشده", "استارت خودرو؛ اطلاعات غیرفعال."),
    ("چراغ جلو پژو 207", "DEMO-207-HL01", "lighting", "HELLA", 3600000, 6, "اطلاعات ثبت‌نشده", "چراغ جلو؛ اطلاعات ثبت‌نشده."),
    ("چراغ عقب دنا", "DEMO-DEN-TL01", "lighting", "Valeo", 2400000, 5, "اطلاعات ثبت‌نشده", "چراغ عقب؛ اطلاعات اطلاعات ثبت‌نشده."),
    ("فیلتر کابین تارا", "DEMO-TAR-CF01", "filters", "MANN-FILTER", 620000, 16, "اطلاعات ثبت‌نشده", "فیلتر کابین؛ اطلاعات ثبت‌نشده."),
    ("کمپرسور کولر سمند", "DEMO-SAM-AC01", "air-conditioning", "Denso", 12500000, 2, "اطلاعات ثبت‌نشده", "کمپرسور کولر؛ داده اطلاعات ثبت‌نشده."),
    ("آینه جانبی پژو پارس", "DEMO-PAR-MR01", "glass-mirrors", "Valeo", 1850000, 8, "اطلاعات ثبت‌نشده", "آینه جانبی؛ اطلاعات ثبت‌نشده."),
    ("چراغ مه‌شکن دنا", "DEMO-DEN-FO01", "lighting", "HELLA", 1250000, 10, "اطلاعات ثبت‌نشده", "چراغ مه‌شکن؛ داده غیرفعال."),
    ("فیلتر روغن تویوتا کرولا", "DEMO-COR-OF01", "filters", "Denso", 850000, 9, "اطلاعات ثبت‌نشده", "فیلتر روغن؛ اطلاعات ثبت‌نشده برای خودروهای وارداتی."),
    ("لنت ترمز هیوندای توسان", "DEMO-TUC-BP01", "brakes", "Brembo", 4200000, 3, "اطلاعات ثبت‌نشده", "لنت ترمز؛ اطلاعات ثبت‌نشده."),
    ("تسمه دینام ال 90", "DEMO-L90-AB01", "engine", "Dayco", 1150000, 12, "اطلاعات ثبت‌نشده", "تسمه دینام؛ اطلاعات ثبت‌نشده."),
    ("روغن موتور 5W-40", "DEMO-OIL-5W40", "lubrication", "Motul", 2800000, 20, "اطلاعات ثبت‌نشده", "روغن موتور؛ قیمت و موجودی صرفاً برای مشاهده هستند."),
]

SUPPLIERS = [
    ("تأمین آریا", "تهران", "اطلاعات ثبت‌نشده — تأمین‌کننده غیرفعال قطعات خودرو در تهران."),
    ("بازرگانی پارس", "کرج", "اطلاعات ثبت‌نشده — پروفایل غیرفعال تأمین قطعات مصرفی."),
    ("مرکز یدک شرق", "مشهد", "اطلاعات ثبت‌نشده — اطلاعات این تأمین‌کننده واقعی نیست."),
    ("تأمین قطعات سپاهان", "اصفهان", "اطلاعات ثبت‌نشده — پروفایل اطلاعات ثبت‌نشده شبکه تأمین."),
    ("فروشگاه کارون", "اهواز", "اطلاعات ثبت‌نشده — اطلاعات تماس و فعالیت واقعی ثبت نشده است."),
    ("تأمین آذین", "تبریز", "اطلاعات ثبت‌نشده — تأمین‌کننده غیرفعال برای مشاهده سایت."),
    ("بازرگانی خزر", "رشت", "اطلاعات ثبت‌نشده — پروفایل غیرفعال قطعات خودرو."),
    ("مرکز جنوب", "شیراز", "اطلاعات ثبت‌نشده — این پروفایل قابل سفارش یا تماس واقعی نیست."),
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
