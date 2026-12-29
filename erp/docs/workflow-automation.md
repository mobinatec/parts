# Statour workflow task engine

The Core service now owns a tenant-scoped operational task queue. It is the first execution primitive for cross-department business automation; it is not a generic public task board.

## API

All endpoints are exposed through the authenticated API gateway and require the active company in `X-Tenant-ID`.

- `GET /api/v1/workflow/tasks`: list company tasks; optional `status`, `assignee=me` or an assignee subject, and bounded `limit`.
- `POST /api/v1/workflow/tasks`: create a task with title, description, priority, optional assignee and due date. An assignee must be an active member of the same company.
- `PATCH /api/v1/workflow/tasks/{id}`: update status, priority, assignee or due date. Company owners/admins can manage all tasks; other members can update only tasks assigned to themselves.

Statuses and transitions:
- `open -> in_progress | blocked | completed | cancelled`
- `in_progress -> open | blocked | completed | cancelled`
- `blocked -> open | in_progress | cancelled`
- `completed` and `cancelled` are terminal.

When `source_system` and `source_ref` are supplied together, a unique tenant-scoped constraint makes repeated source events idempotent. Every create/update writes a Core audit event. The API derives tenant membership from the verified OIDC subject and Core membership table; it does not trust a caller-supplied role.

## Role-based Parts task routing

Parts payment-confirmed events are assigned to the earliest active tenant member with the `inventory` role, falling back to `admin` and then `owner`. Fulfillment and refund review events are assigned to `finance`, then `admin`, then `owner`. If no matching active membership exists, the task remains explicitly unassigned for an administrator to route. Assignment is tenant-scoped and recorded in the task-creation audit event.

## Scheduled SLA escalation

The Core image also runs as a dedicated `core-sla-scheduler` worker in Compose. It sweeps overdue open, in-progress and blocked tasks every 60 seconds by default (configurable with `WORKFLOW_SLA_INTERVAL_SECONDS`). Escalations are persisted with an audit event and are idempotent for each task. The internal endpoint remains available for controlled/manual runs. The scheduler uses the Core database directly and does not expose a public port.

## Migration and tests

Existing deployments must run the Core Alembic migration `0002_workflow_tasks` before using these routes. The migration creates the task table and indexes without touching existing tenant or audit data. Tests cover tenant isolation and source-event uniqueness.

## Parts commerce event bridge

The signed Parts outbox event first reaches the Gateway finance ingress. Finance validates the HMAC over the original raw body and durably records the financial event. After Finance accepts it, the Gateway forwards supported lifecycle events to Core over the private network using `ERP_INTERNAL_SERVICE_TOKEN`.

Core currently creates an idempotent operational task for:
- `commerce.payment.confirmed`: high-priority order preparation and dispatch follow-up.
- `commerce.order.fulfilled`: seller settlement review.
- `commerce.payment.refunded`: urgent refund review.

Parts event payloads carry `order_id`, `amount_minor` and `currency` inside the `data` object; the Gateway maps that envelope into the Core integration contract. The original `event_id` is the tenant-scoped idempotency reference. If Core is temporarily unavailable after Finance has accepted the event, the Gateway returns a retryable error; the Parts outbox retries delivery, Finance deduplicates the financial event, and Core can complete task creation on retry.

This bridge automates the first operational handoffs only. It does not yet assign tasks to named staff, reserve stock, trigger shipment, execute bank transfers, or complete returns/refunds automatically.

## Next automation increments

1. Event-to-task rules for procurement and HR events, plus named team assignment and SLA policies.
2. Approval policies with role-based approvers, deadlines, escalation and immutable decisions.
3. Notification delivery and retry/dead-letter handling for scheduled SLA escalations.
4. A unified operational workbench with queues, ownership, aging and exception management.
