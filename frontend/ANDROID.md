# نسخه اندروید استاتور

شناسه برنامه: `ir.partstator.mobile`

این نسخه با Capacitor بسته‌بندی شده و سایت رسمی `https://partstator.ir` را در Android WebView نمایش می‌دهد. اتصال اینترنت برای داده‌ها و API لازم است. مجوز ضبط صدا برای قابلیت جستجوی صوتی سایت در Manifest اندروید اعلام می‌شود.

## ساخت APK

Workflow فایل `.github/workflows/android-apk.yml` با هر تغییر مرتبط در شاخه `main` اجرا می‌شود. فایل خروجی:

`frontend/android/app/build/outputs/apk/debug/app-debug.apk`

Artifact سی روز نگهداری می‌شود و پس از build موفق روی main، فایل APK با شماره نسخه و کد نسخه تنظیم‌شده در Workflow منتشر و روی سرور ثبت و فعال می‌شود.
