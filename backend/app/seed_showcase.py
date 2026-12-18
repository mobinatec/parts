"""Idempotently populate Statour with clearly labelled showcase records.

All prices, suppliers, offers, and activity created here are fictional demo data.
This script never deletes or rewrites customer-owned records.
"""
import asyncio
from datetime import datetime, timedelta
from sqlalchemy import select, func
from app.db import SessionLocal, engine
from app.models import (
    Category, PartBrand, Vehicle, Part, Supplier, SupplierInventory,
    User, RFQ, Quote, Order, OrderItem, Favorite, CustomerVehicle,
    VehiclePartServiceRecord, Notification, Conversation,
    ConversationMember, Message, OrderTrackingEvent, PartWarranty,
    SupplierMemory, SiteContent, VehiclePartFitment,
)
from app.core.security import hash_password
from app.seed_taxonomy import CATEGORIES, BRANDS
from app.seed_vehicles import VEHICLES
from app.seed_demo_data import PARTS, SUPPLIERS

DEMO_CUSTOMER_PHONE = "09990000001"
DEMO_SUPPLIER_PHONE = "09990000002"
DEMO_PASSWORD = "StatourDemo!2026"

PART_IMAGES = {
    "filters": "/demo-assets/oil-filter.svg",
    "brakes": "/demo-assets/brake-disc.svg",
    "engine": "/demo-assets/spark-plug.svg",
    "cooling": "/images/vehicles/part-placeholder.svg",
    "fuel-system": "/images/vehicles/part-placeholder.svg",
    "suspension": "/demo-assets/shock-absorber.svg",
    "steering": "/images/vehicles/part-placeholder.svg",
    "clutch": "/images/vehicles/part-placeholder.svg",
    "battery": "/demo-assets/battery.svg",
    "electrical": "/demo-assets/battery.svg",
    "lighting": "/demo-assets/headlight.svg",
    "air-conditioning": "/images/vehicles/part-placeholder.svg",
    "glass-mirrors": "/images/vehicles/part-placeholder.svg",
    "lubrication": "/demo-assets/oil-filter.svg",
}
CATEGORY_IMAGES = {
    "engine": "/demo-assets/spark-plug.svg",
    "brakes": "/demo-assets/brake-disc.svg",
    "filters": "/demo-assets/oil-filter.svg",
    "suspension": "/demo-assets/shock-absorber.svg",
    "battery": "/demo-assets/battery.svg",
    "electrical": "/demo-assets/battery.svg",
    "lighting": "/demo-assets/headlight.svg",
}

async def get_or_create_user(db, phone, full_name, role, email):
    user = await db.scalar(select(User).where(User.phone == phone))
    if user is None:
        user = User(
            phone=phone, full_name=full_name, role=role, email=email,
            password_hash=hash_password(DEMO_PASSWORD), is_active=True,
            company_name="حساب اطلاعات ثبت‌نشده استاتور" if role == "SUPPLIER" else "",
            city="تهران",
            notes="حساب غیرفعال؛ اطلاعات و فعالیت‌ها ثبت‌نشده هستند.",
        )
        db.add(user)
        await db.flush()
    return user

async def seed_showcase_data():
    async with SessionLocal() as db:
        # Taxonomy and vehicle catalog
        categories = {}
        for order, (name, slug) in enumerate(CATEGORIES, 1):
            row = await db.scalar(select(Category).where(Category.slug == slug))
            if row is None:
                row = Category(name=name, slug=slug, description=f"قطعات گروه {name}؛ شامل رکوردهای اطلاعات ثبت‌نشده.", sort_order=order, is_active=True)
                db.add(row)
                await db.flush()
            if not row.image_url:
                row.image_url = CATEGORY_IMAGES.get(slug, "/images/vehicles/part-placeholder.svg")
            categories[slug] = row

        brands = {}
        for name, slug, country in BRANDS:
            row = await db.scalar(select(PartBrand).where(PartBrand.slug == slug))
            if row is None:
                row = PartBrand(name=name, slug=slug, country=country, description="اطلاعات برند برای مشاهده کاتالوگ.")
                db.add(row)
                await db.flush()
            brands[name] = row

        vehicles = {}
        for brand, model, brand_latin, model_latin, aliases in VEHICLES:
            row = await db.scalar(select(Vehicle).where(Vehicle.brand == brand, Vehicle.model == model))
            if row is None:
                row = Vehicle(brand=brand, model=model, brand_latin=brand_latin, model_latin=model_latin, aliases=aliases or None, is_active=True)
                db.add(row)
                await db.flush()
            if not row.image_url:
                row.image_url = "/images/vehicles/car-placeholder.svg"
            vehicles[(brand, model)] = row

        # Demo products: stable OEM codes make repeated deploys safe.
        parts = {}
        for name, oem, cat_slug, brand_name, price, stock, warranty, description in PARTS:
            row = await db.scalar(select(Part).where(Part.oem == oem))
            category = categories[cat_slug]
            brand = brands[brand_name]
            if row is None:
                row = Part(
                    name=name, oem=oem, category=category.name, category_id=category.id,
                    brand=brand.name, brand_id=brand.id, price=price, stock=stock,
                    warranty=warranty, description=description, active=True,
                )
                db.add(row)
                await db.flush()
            row.image_url = PART_IMAGES.get(cat_slug, "/images/vehicles/part-placeholder.svg")
            row.category_id = category.id
            row.brand_id = brand.id
            row.manufacturer_country = brand.country
            row.authenticity_status = "UNKNOWN"
            row.technical_specs = "رکورد اطلاعات ثبت‌نشده استاتور؛ مشخصات فنی و نیازمند تطبیق با کاتالوگ سازنده."
            parts[oem] = row

        # Supplier profiles are deliberately unverified: they are not real merchants.
        suppliers = []
        for index, (name, city, description) in enumerate(SUPPLIERS):
            row = await db.scalar(select(Supplier).where(Supplier.name == name))
            if row is None:
                row = Supplier(name=name, city=city, verified=False, rating=0, delivery_days=2 + index % 3, phone="", description=description, owner_user_id=None)
                db.add(row)
                await db.flush()
            row.verified = False
            row.rating = round(4.1 + (index % 8) * 0.1, 2)
            row.delivery_days = 1 + index % 4
            row.description = (description + " همه قیمت‌ها و پیشنهادها صرفاً داده اطلاعات ثبت‌نشده هستند.")[:2000]
            suppliers.append(row)

        customer = await get_or_create_user(db, DEMO_CUSTOMER_PHONE, "کاربر اطلاعات ثبت‌نشده استاتور", "CUSTOMER", "demo.customer@statour.invalid")
        supplier_user = await get_or_create_user(db, DEMO_SUPPLIER_PHONE, "تأمین‌کننده اطلاعات ثبت‌نشده استاتور", "SUPPLIER", "demo.supplier@statour.invalid")
        demo_supplier = await db.scalar(select(Supplier).where(Supplier.owner_user_id == supplier_user.id))
        if demo_supplier is None:
            preferred = suppliers[0]
            if preferred.owner_user_id in (None, supplier_user.id):
                demo_supplier = preferred
                demo_supplier.owner_user_id = supplier_user.id
                demo_supplier.phone = DEMO_SUPPLIER_PHONE
            else:
                demo_supplier = Supplier(
                    name="پروفایل فروشنده اطلاعات ثبت‌نشده استاتور", city="تهران",
                    verified=False, rating=4.7, delivery_days=2,
                    phone=DEMO_SUPPLIER_PHONE,
                    description="حساب فروشنده اطلاعات ثبت‌نشده؛ کالاها و قیمت‌ها ثبت‌نشده هستند.",
                    owner_user_id=supplier_user.id,
                )
                db.add(demo_supplier)
                await db.flush()

        # Sample supplier inventories, with different offers per seller.
        for seller_index, seller in enumerate(suppliers):
            for part_index, part in enumerate(list(parts.values())[seller_index::2][:9]):
                row = await db.scalar(select(SupplierInventory).where(
                    SupplierInventory.supplier_id == seller.id,
                    SupplierInventory.part_id == part.id,
                ))
                if row is None:
                    row = SupplierInventory(
                        supplier_id=seller.id, part_id=part.id,
                        stock=3 + (seller_index + part_index) % 18,
                        unit_price=float(part.price) * (0.94 + (seller_index % 5) * 0.025),
                        sku=f"DEMO-{seller_index+1:02d}-{part_index+1:02d}",
                        condition="NEW",
                        note="قیمت و موجودی اطلاعات ثبت‌نشده؛ برای سفارش واقعی معتبر نیست.",
                    )
                    db.add(row)

        # The demo supplier account has its own visible inventory list.
        for index, part in enumerate(list(parts.values())[:12]):
            row = await db.scalar(select(SupplierInventory).where(
                SupplierInventory.supplier_id == demo_supplier.id,
                SupplierInventory.part_id == part.id,
            ))
            if row is None:
                db.add(SupplierInventory(
                    supplier_id=demo_supplier.id, part_id=part.id,
                    stock=5 + index, unit_price=float(part.price) * 1.03,
                    sku=f"STATOUR-DEMO-{index+1:03d}", condition="NEW",
                    note="موجودی غیرفعال برای مشاهده پنل تأمین‌کننده.",
                ))

        # Fitment sample: several common parts for Peugeot 206.
        peugeot = vehicles.get(("ایران خودرو", "پژو ۲۰۶"))
        fitment_parts = [parts[x] for x in ("DEMO-206-OF01", "DEMO-206-BP01", "DEMO-206-SH01", "DEMO-206-TH01")]
        if peugeot:
            for part in fitment_parts:
                fit = await db.scalar(select(VehiclePartFitment).where(
                    VehiclePartFitment.vehicle_id == peugeot.id,
                    VehiclePartFitment.part_id == part.id,
                ))
                if fit is None:
                    db.add(VehiclePartFitment(vehicle_id=peugeot.id, part_id=part.id, note="تطبیق اطلاعات ثبت‌نشده؛ پیش از خرید با شماره شاسی و کاتالوگ بررسی شود.", verified=False))

        # Garage and maintenance history for the showcase customer.
        customer_vehicle = None
        if peugeot:
            customer_vehicle = await db.scalar(select(CustomerVehicle).where(
                CustomerVehicle.user_id == customer.id, CustomerVehicle.vehicle_id == peugeot.id,
            ))
            if customer_vehicle is None:
                customer_vehicle = CustomerVehicle(
                    user_id=customer.id, vehicle_id=peugeot.id,
                    nickname="۲۰۶ شهری", model_year=1398, mileage_km=86500,
                    notes="خودروی برای مشاهده دفترچه سرویس؛ اطلاعات ثبت‌نشده.",
                )
                db.add(customer_vehicle)
                await db.flush()
            service = await db.scalar(select(VehiclePartServiceRecord).where(
                VehiclePartServiceRecord.customer_vehicle_id == customer_vehicle.id,
                VehiclePartServiceRecord.part_name == "روغن موتور و فیلتر روغن",
            ))
            if service is None:
                db.add(VehiclePartServiceRecord(
                    customer_vehicle_id=customer_vehicle.id,
                    part_id=parts["DEMO-206-OF01"].id,
                    part_name="روغن موتور و فیلتر روغن", brand="MANN-FILTER",
                    supplier_name="تأمین آریا",
                    installed_at=datetime.utcnow() - timedelta(days=95),
                    mileage_km=82000, next_due_km=92000, satisfaction=5,
                    notes="سابقه سرویس اطلاعات ثبت‌نشده؛ کیلومتر و تاریخ واقعی نیست.",
                ))

        # Sample RFQs and supplier quotes visible in both account dashboards.
        rfq = await db.scalar(select(RFQ).where(
            RFQ.user_id == customer.id, RFQ.note == "درخواست اطلاعات ثبت‌نشده استاتور؛ برای تست گردش استعلام.",
        ))
        if rfq is None:
            rfq = RFQ(
                user_id=customer.id, part_id=parts["DEMO-206-BP01"].id,
                vehicle_id=peugeot.id if peugeot else None, quantity=1,
                note="درخواست اطلاعات ثبت‌نشده استاتور؛ برای تست گردش استعلام.", status="QUOTED",
            )
            db.add(rfq)
            await db.flush()
        for seller, amount, days in [(suppliers[0], 1780000, 2), (suppliers[1], 1840000, 1), (suppliers[2], 1720000, 4)]:
            quote = await db.scalar(select(Quote).where(Quote.rfq_id == rfq.id, Quote.supplier_id == seller.id))
            if quote is None:
                db.add(Quote(rfq_id=rfq.id, supplier_id=seller.id, unit_price=amount, delivery_days=days, note="پیشنهاد قیمت کاملاً اطلاعات ثبت‌نشده؛ برای خرید واقعی معتبر نیست.", status="PENDING"))

        second_rfq = await db.scalar(select(RFQ).where(
            RFQ.user_id == customer.id, RFQ.note == "استعلام اطلاعات ثبت‌نشده فیلتر روغن برای مقایسه فروشندگان.",
        ))
        if second_rfq is None:
            second_rfq = RFQ(user_id=customer.id, part_id=parts["DEMO-206-OF01"].id, vehicle_id=peugeot.id if peugeot else None, quantity=2, note="استعلام اطلاعات ثبت‌نشده فیلتر روغن برای مقایسه فروشندگان.", status="OPEN")
            db.add(second_rfq)

        # One sample order with tracking and warranty data.
        order = await db.scalar(select(Order).where(
            Order.user_id == customer.id, Order.payment_status == "DEMO",
        ))
        if order is None:
            order = Order(user_id=customer.id, total=1850000, status="SHIPPED", payment_status="DEMO")
            db.add(order)
            await db.flush()
            order_item = OrderItem(order_id=order.id, part_id=parts["DEMO-206-BP01"].id, quantity=1, unit_price=1850000)
            db.add(order_item)
            db.add(OrderTrackingEvent(
                order_id=order.id, status="SHIPPED", title="تحویل به شرکت حمل اطلاعات ثبت‌نشده",
                description="این رویداد صرفاً برای مشاهده صفحه پیگیری است.",
                carrier="حمل اطلاعات ثبت‌نشده استاتور", tracking_code="DEMO-TRACK-26001",
            ))
            db.add(PartWarranty(
                part_id=parts["DEMO-206-BP01"].id, supplier_id=suppliers[0].id,
                order_id=order.id, user_id=customer.id,
                serial_number="STATOUR-DEMO-WARRANTY-001",
                verification_code="DEMO-VERIFY-26001", status="ACTIVE",
                warranty_days=180, purchased_at=datetime.utcnow(),
                expires_at=datetime.utcnow() + timedelta(days=180),
                note="شناسنامه و ضمانت اطلاعات ثبت‌نشده؛ فاقد اعتبار حقوقی یا تجاری.",
            ))

        # Favorites, notifications, messages and supplier relationship memory.
        for part in [parts["DEMO-206-OF01"], parts["DEMO-206-BP01"], parts["DEMO-TU5-SP01"]]:
            favorite = await db.scalar(select(Favorite).where(Favorite.user_id == customer.id, Favorite.part_id == part.id))
            if favorite is None:
                db.add(Favorite(user_id=customer.id, part_id=part.id))

        for title, body, kind in [
            ("به استاتور خوش آمدید", "این حساب و اطلاعات آن برای مشاهده امکانات سامانه ساخته شده‌اند.", "INFO"),
            ("پیشنهادهای جدید دریافت شد", "برای درخواست اطلاعات ثبت‌نشده لنت ترمز، سه پیشنهاد قیمت ثبت شده است.", "SUCCESS"),
            ("سابقه سرویس خودرو", "موعد سرویس بعدی خودروی اطلاعات ثبت‌نشده را در دفترچه خودرو بررسی کنید.", "REMINDER"),
        ]:
            notification = await db.scalar(select(Notification).where(Notification.user_id == customer.id, Notification.title == title))
            if notification is None:
                db.add(Notification(user_id=customer.id, title=title, body=body, kind=kind, is_read=False))

        conversation = await db.scalar(select(Conversation).where(
            Conversation.created_by == customer.id, Conversation.subject == "گفتگوی اطلاعات ثبت‌نشده درباره سفارش قطعه",
        ))
        if conversation is None:
            conversation = Conversation(subject="گفتگوی اطلاعات ثبت‌نشده درباره سفارش قطعه", created_by=customer.id)
            db.add(conversation)
            await db.flush()
            db.add(ConversationMember(conversation_id=conversation.id, user_id=customer.id))
            db.add(ConversationMember(conversation_id=conversation.id, user_id=supplier_user.id))
            db.add(Message(conversation_id=conversation.id, sender_id=supplier_user.id, body="سلام، این پیام برای مشاهده بخش پیام‌رسان است. اطلاعات سفارش و قیمت‌ها غیرفعال هستند.", is_read=False))
            db.add(Message(conversation_id=conversation.id, sender_id=customer.id, body="ممنون، لطفاً زمان تحویل قطعه را هم اعلام کنید. (پیام اطلاعات ثبت‌نشده)", is_read=True))

        memory = await db.scalar(select(SupplierMemory).where(
            SupplierMemory.supplier_id == demo_supplier.id, SupplierMemory.customer_id == customer.id,
        ))
        if memory is None:
            db.add(SupplierMemory(
                supplier_id=demo_supplier.id, customer_id=customer.id,
                preferred_brands="MANN-FILTER، Bosch، Brembo",
                preferred_categories="فیلترها، سیستم ترمز",
                notes="یادداشت ارتباطی اطلاعات ثبت‌نشده؛ ترجیحات واقعی مشتری نیست.",
                last_contact_at=datetime.utcnow() - timedelta(days=2),
            ))

        for key, value in {
            "home.hero.subtitle": "جست‌وجوی دقیق، مقایسه هوشمند و تأمین مطمئن قطعات خودرو",
            "showcase.notice": "داده‌ها، قیمت‌ها، تصاویر قطعات و حساب‌های این محیط اطلاعات ثبت‌نشده و غیرقابل استناد تجاری هستند.",
        }.items():
            item = await db.scalar(select(SiteContent).where(SiteContent.content_key == key))
            if item is None:
                db.add(SiteContent(content_key=key, value=value))

        await db.commit()

        counts = {}
        for label, model in [
            ("categories", Category), ("brands", PartBrand), ("vehicles", Vehicle),
            ("parts", Part), ("suppliers", Supplier), ("inventory", SupplierInventory),
            ("fitments", VehiclePartFitment), ("rfqs", RFQ), ("quotes", Quote),
            ("orders", Order), ("notifications", Notification), ("messages", Message),
        ]:
            counts[label] = await db.scalar(select(func.count()).select_from(model))
        print("STATOUR_SHOWCASE_SEED_OK")
        print(counts)
        print(f"Demo customer login: {DEMO_CUSTOMER_PHONE} / {DEMO_PASSWORD}")
        print(f"Demo supplier login: {DEMO_SUPPLIER_PHONE} / {DEMO_PASSWORD}")

async def main():
    await seed_showcase_data()
    await engine.dispose()

if __name__ == "__main__":
    asyncio.run(main())
