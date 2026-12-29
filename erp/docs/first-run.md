# ERP first-run operator guide

## 1. Deploy the isolated stack

The `Statour ERP Deploy` workflow is manual and is kept separate from the existing Parts deployment. It expects these repository secrets:

- `DEPLOY_HOST`
- `DEPLOY_USER`
- `DEPLOY_SSH_KEY`
- `DEPLOY_PORT`
- `DEPLOY_FINGERPRINT`
- `STATOUR_FINANCE_INTEGRATION_SECRET` (high-entropy shared HMAC secret; also set the exact same value in the Parts production `.env.production`)

The GitHub `production` environment may also require approval. The workflow clones this repository into `/srv/statour-erp`, creates `/srv/statour-erp/erp/.env` with random secrets on first deployment, starts only the dedicated ERP Compose project, waits for health checks, then appends the three exact-host Nginx routes. It backs up and restores the Nginx file if its route update fails.

Do not run the workflow until the CDN records for all three hostnames resolve to the origin and CDN-to-origin TLS is set to Full (strict). No current production server or Nginx change is implied by this document.

## 2. Retrieve the one-time Keycloak bootstrap administrator credential

The deployment workflow never prints passwords. Using an authorized SSH session on the server, retrieve the bootstrap password locally:

```bash
sudo grep '^IAM_BOOTSTRAP_ADMIN_PASSWORD=' /srv/statour-erp/erp/.env
sudo grep '^IAM_BOOTSTRAP_ADMIN_USERNAME=' /srv/statour-erp/erp/.env
```

Open `https://identity.partstator.ir/admin/` and sign in to the master realm with that username/password. Immediately rotate the bootstrap administrator password and store it in the organization's password manager. Do not send it through chat or commit it to Git.

## 3. Create the first platform administrator

1. In Keycloak, switch to realm `statour`.
2. Create a named user and set a temporary password.
3. Add that user to the `ERP Platform Administrators` group.
4. Require MFA for this privileged user before normal operation.
5. Sign in at `https://erp.partstator.ir`.
6. Create the first company in the platform administration panel. The creator receives the owner membership automatically.

## 4. Add ordinary users

1. Create each user in the `statour` realm and add them to `ERP Users`.
2. In the ERP platform panel, copy the user's immutable OIDC `sub` from the Keycloak user details.
3. Select the target company and add that subject with the appropriate tenant role: `owner`, `admin`, `inventory`, `finance`, `hr`, `viewer` or `member`.
4. The user can then sign in and choose among their active companies. The gateway checks membership against Core on every tenant-scoped API request.

## 5. Current functional scope and restrictions

- The initial web workspace includes tenant administration and starter Inventory and HR workflows.
- Finance is now routed through the ERP gateway with tenant isolation, chart of accounts, balanced journals, reversals, partner contract records and idempotent settlement requests. The legacy `finance-service/` portal remains separate and is not the ERP ledger.
- Parts Zarinpal confirmations are written to a transactional outbox and delivered through a signed, retrying HMAC integration. Finance automatically posts a balanced receipt journal (debit gateway clearing, credit customer advances) exactly once, and retains malformed or unsupported events in a tenant-scoped `NEEDS_REVIEW` queue. Seller revenue allocation, fulfillment postings, seller payout and bank reconciliation are not yet enabled.
- The Parts outbox remains pending until the URL, tenant UUID and matching HMAC secret are configured. Do not treat successful payment callback handling as proof that the finance journal has been posted.
- Finance, Core, Inventory and HR still require reviewed Alembic migrations, audit trails, backup/restore drills and end-to-end tests before business production data is entered.
- No production go-live should be declared until the deployment workflow, TLS smoke tests, first-admin setup, payment event delivery and data recovery tests have all passed.


## تقویم‌های دوگانه

رابط ERP از تقویم شمسی و میلادی پشتیبانی می‌کند. حالت پیش‌فرض شمسی است و از انتخاب‌گر «تقویم» در نوار بالایی می‌توان به میلادی تغییر داد. تاریخ‌های ارسالی به API و ذخیره‌شده در پایگاه داده همیشه ISO-8601 میلادی (`YYYY-MM-DD`) هستند؛ نمایش شمسی فقط در رابط کاربری انجام می‌شود تا گزارش‌گیری و تبادل داده بین سرویس‌ها یکدست بماند.

## کلید اتصال قطعه‌یار

برای فعال‌شدن ارسال رویدادهای پرداخت/موجودی از قطعه‌یار، مقدار `STATOUR_FINANCE_INTEGRATION_SECRET` باید در محیط اجرای backend قطعه‌یار و در فایل امن `erp/.env` یکسان باشد. اگر این مقدار در GitHub production environment تعریف نشده باشد، استقرار ERP می‌تواند با کلید محلی مستقل انجام شود؛ در این حالت اتصال رویدادهای زنده قطعه‌یار عمداً غیرفعال می‌ماند تا کلید مشترک تنظیم شود.
