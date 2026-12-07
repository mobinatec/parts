import asyncio
from sqlalchemy import select
from app.db import SessionLocal, engine
from app.models import Vehicle

VEHICLES = [
    ("ایران خودرو", "پژو ۲۰۶", "IKCO", "Peugeot 206", "پژو 206"),
    ("ایران خودرو", "پژو ۲۰۷", "IKCO", "Peugeot 207", "پژو 207"),
    ("ایران خودرو", "پژو پارس", "IKCO", "Peugeot Pars", "پارس"),
    ("ایران خودرو", "سمند", "IKCO", "Samand", ""),
    ("ایران خودرو", "سورن", "IKCO", "Soren", "سورن پلاس"),
    ("ایران خودرو", "دنا", "IKCO", "Dena", "دنا پلاس"),
    ("ایران خودرو", "رانا", "IKCO", "Runna", "رانا پلاس"),
    ("ایران خودرو", "تارا", "IKCO", "Tara", ""),
    ("ایران خودرو", "ری‌را", "IKCO", "Reera", "ریرا"),
    ("سایپا", "پراید", "SAIPA", "Pride", "صبا نسیم"),
    ("سایپا", "تیبا", "SAIPA", "Tiba", ""),
    ("سایپا", "ساینا", "SAIPA", "Saina", ""),
    ("سایپا", "کوییک", "SAIPA", "Quick", "کوییک"),
    ("سایپا", "شاهین", "SAIPA", "Shahin", ""),
    ("سایپا", "اطلس", "SAIPA", "Atlas", ""),
    ("پارس خودرو", "تندر ۹۰", "PARSKHODRO", "Renault Logan", "ال ۹۰؛ L90"),
    ("پارس خودرو", "ساندرو", "PARSKHODRO", "Renault Sandero", ""),
    ("تویوتا", "کرولا", "Toyota", "Corolla", ""),
    ("تویوتا", "کمری", "Toyota", "Camry", ""),
    ("تویوتا", "RAV4", "Toyota", "RAV4", "راو۴"),
    ("تویوتا", "لندکروزر", "Toyota", "Land Cruiser", ""),
    ("تویوتا", "هایلوکس", "Toyota", "Hilux", ""),
    ("هیوندای", "سانتافه", "Hyundai", "Santa Fe", "SantaFe"),
    ("هیوندای", "توسان", "Hyundai", "Tucson", ""),
    ("هیوندای", "سوناتا", "Hyundai", "Sonata", ""),
    ("هیوندای", "النترا", "Hyundai", "Elantra", ""),
    ("کیا", "اسپورتیج", "Kia", "Sportage", ""),
    ("کیا", "سراتو", "Kia", "Cerato", ""),
    ("کیا", "اپتیما", "Kia", "Optima", ""),
    ("کیا", "سورنتو", "Kia", "Sorento", ""),
    ("بنز", "کلاس C", "Mercedes-Benz", "C-Class", "مرسدس بنز"),
    ("بنز", "کلاس E", "Mercedes-Benz", "E-Class", "مرسدس بنز"),
    ("بنز", "کلاس S", "Mercedes-Benz", "S-Class", "مرسدس بنز"),
    ("بنز", "کلاس G", "Mercedes-Benz", "G-Class", "مرسدس بنز"),
    ("نیسان", "قشقایی", "Nissan", "Qashqai", ""),
    ("نیسان", "ایکس‌تریل", "Nissan", "X-Trail", ""),
    ("مزدا", "۳", "Mazda", "Mazda 3", "مزدا 3"),
    ("میتسوبیشی", "اوتلندر", "Mitsubishi", "Outlander", ""),
    ("رنو", "مگان", "Renault", "Megane", ""),
    ("رنو", "داستر", "Renault", "Duster", ""),
    ("چری", "تیگو ۵", "Chery", "Tiggo 5", ""),
    ("چری", "تیگو ۷", "Chery", "Tiggo 7", ""),
    ("ام‌وی‌ام", "X22", "MVM", "X22", ""),
    ("ام‌وی‌ام", "X33", "MVM", "X33", ""),
    ("جک", "S5", "JAC", "S5", ""),
    ("هایما", "S7", "Haima", "S7", ""),
    ("چانگان", "CS35", "Changan", "CS35", ""),
]

async def main():
    added = 0
    skipped = 0
    try:
        async with SessionLocal() as db:
            for brand, model, brand_latin, model_latin, aliases in VEHICLES:
                stmt = select(Vehicle).where(
                    Vehicle.brand == brand,
                    Vehicle.model == model,
                )
                existing = await db.scalar(stmt)
                if existing:
                    skipped += 1
                    continue

                db.add(Vehicle(
                    brand=brand,
                    model=model,
                    year_from=None,
                    year_to=None,
                    engine="",
                    brand_latin=brand_latin,
                    model_latin=model_latin,
                    aliases=aliases or None,
                ))
                added += 1

            await db.commit()
        print(f"Seed finished. Added: {added}; already present: {skipped}")
    finally:
        await engine.dispose()

if __name__ == "__main__":
    asyncio.run(main())
