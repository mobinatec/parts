# Auto Parts Platform — V5

## هدف این نسخه
حفظ ظاهر حرفه‌ای V4 و اصلاح معماری ناوبری پنل‌های مدیریتی.

## تغییرات کلیدی
- ناوبری پنل با لینک‌های native و hash routing انجام می‌شود و به click-capture وابسته نیست.
- صفحات Admin، Supplier و Staff مسیرهای مستقل دارند.
- دسترسی پنل در Frontend با RoleGuard کنترل می‌شود؛ کنترل Backend همچنان مرجع نهایی است.
- دکمه‌های «مشاهده سایت در تب جدید»، «داشبورد» و «بازگشت به سایت» native هستند.
- Quick Actions پنل نیز native navigation دارند.
- ظاهر، کارت‌ها، Grid و RTL نسخه قبلی حفظ شده و استایل‌های تکمیلی V5 اضافه شده‌اند.
- اصلاحات قبلی Grid کاتالوگ حفظ شده است.

## مسیرهای نمونه
- `#/admin:overview`
- `#/admin:users`
- `#/admin:suppliers`
- `#/admin:catalog`
- `#/admin:rfqs`
- `#/admin:orders`
- `#/admin:audit`
- `#/admin:roles`
- `#/admin:reports`
- `#/supplier:overview`
- `#/staff:overview`

## نکته تست
ساخت production با `npm install && npm run build` در محیط ساخت این بسته به دلیل timeout محیط اجرا کامل نشد؛ بنابراین نتیجه build production به‌عنوان تست موفق اعلام نمی‌شود.
