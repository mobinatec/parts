# Professional v4

## Multi-panel RBAC
- CUSTOMER: customer workspace
- SUPPLIER: supplier workspace
- SUPPLIER_ADMIN: supplier-company workspace
- STAFF: operations workspace
- ADMIN: administration workspace
- SUPER_ADMIN: system-control workspace

## Internal Messaging
Conversations, inbox, unread counters, polling, read state and notification records are included. A production WebSocket layer can replace polling without changing the domain API.

## Alerts and SMS
Web notifications are stored in PostgreSQL. The `/api/v1/sms/test` endpoint is a safe mock provider boundary. Replace it with an Iranian SMS provider adapter for production.

## Supplier Memory
The `supplier_memory` table stores per-customer supplier preferences and notes: brands, categories, notes and last contact time. This is intended to power future supplier recommendations and CRM-style context.

## Registration
Registration supports CUSTOMER and SUPPLIER roles. Elevated roles are never self-assignable through public registration; they must be provisioned by an administrator.
