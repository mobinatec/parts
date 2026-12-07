# Security checklist

- JWT access/refresh با secret جداگانه
- Argon2 password hashing
- RBAC برای Admin/Staff
- Rate limiting روی login/register/search
- اعتبارسنجی Pydantic
- SQLAlchemy ORM برای جلوگیری از SQL injection ناشی از SQL خام
- CORS محدود
- Security headers: X-Content-Type-Options, X-Frame-Options, Referrer-Policy, Permissions-Policy
- Audit log برای رویدادهای مهم
- عدم نگهداری secret در Git
- HTTPS و reverse proxy در production
- محدودسازی پورت‌های PostgreSQL/Redis در production
- refresh-token rotation و session revocation باید در مرحله production به storage پایدار اضافه شود.
