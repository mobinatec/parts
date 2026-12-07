# معماری

نسخه 2 به صورت Modular Monolith با مرزبندی سرویس‌ها طراحی شده است؛ این تصمیم اجازه می‌دهد ابتدا محصول پایدار شود و سپس ماژول‌های Catalog، Supplier، Order، Notification و Payment بدون بازنویسی هسته به microservice مستقل تبدیل شوند.

Frontend → API → Domain/API modules → PostgreSQL
                         ↘ Redis
                         ↘ RabbitMQ

برای توسعه بعدی: API Gateway، Payment Adapter، SMS Adapter، Object Storage، Search Engine و Workerهای مستقل.
