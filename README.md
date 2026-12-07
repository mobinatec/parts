# Auto Parts Platform — Professional Complete v4

پلتفرم حرفه‌ای تأمین و استعلام قطعات خودرو با UI فارسی RTL و Backend مبتنی بر FastAPI.

## امکانات اصلی
- Frontend حرفه‌ای React/Vite با پنل کاربری واقعی
- ورود، ثبت‌نام، تشخیص خودکار session و تبدیل «ورود/ثبت‌نام» به منوی کاربر و «خروج»
- کاتالوگ قطعات، OEM، فیلتر، علاقه‌مندی و مقایسه
- انتخاب خودرو
- شبکه تأمین‌کنندگان
- RFQ / استعلام قیمت و صفحه استعلام‌های کاربر
- سفارش‌ها و داشبورد کاربری
- Admin overview با RBAC
- FastAPI + PostgreSQL + Redis + RabbitMQ
- JWT access/refresh
- Argon2 password hashing
- Rate limit foundation
- Audit log foundation
- Security headers / CORS / Trusted Host
- Docker Compose

## اجرا
```powershell
docker compose up -d --build
docker compose ps
```
Frontend: http://localhost:5173
Swagger: http://localhost:8000/docs
RabbitMQ: http://localhost:15672

> برای حفظ داده‌ها از `docker compose down -v` استفاده نکنید.

## حساب آزمایشی
برای ساخت حساب از «ثبت‌نام» استفاده کنید. پس از ثبت‌نام، Frontend بلافاصله `/auth/me` را صدا می‌زند، کاربر را در state نگه می‌دارد و پنل کاربری را فعال می‌کند.

## مسیر توسعه Production
- secrets از `.env`/secret manager
- HTTPS و reverse proxy
- SMS/OTP provider
- پرداخت واقعی (درگاه به‌صورت adapter)
- workerهای RabbitMQ
- migrationهای versioned
- تست‌های unit/integration/e2e
- CI/CD


## V4.1 — Schema and RBAC repair

این نسخه مشکل همگام نبودن مدل‌های SQLAlchemy با migration اولیه را اصلاح می‌کند. migration `0002_schema_alignment` ستون‌های جاافتاده و جدول‌های موردنیاز پیام‌رسانی، اعلان، علاقه‌مندی، Quote، OrderItem و Supplier Memory را بدون حذف Volume دیتابیس هماهنگ می‌کند.

### اجرای امن روی دیتابیس فعلی
```powershell
docker compose up -d --build backend
docker compose logs -f backend
```
سپس:
```powershell
docker compose exec postgres psql -U postgres -d auto_parts -c "SELECT id, phone, full_name, role, is_active FROM users ORDER BY id;"
```

حساب‌های Seed:
- SUPER_ADMIN: `09000000001` / `Admin@12345`
- SUPPLIER_ADMIN: `09000000002` / `Supplier@12345`
- STAFF: `09000000003` / `Staff@12345`

> برای این تعمیر از `docker compose down -v` استفاده نکنید؛ Volume دیتابیس نباید برای رفع این خطا حذف شود.
