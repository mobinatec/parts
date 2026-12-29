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

## Migration and tests

Existing deployments must run the Core Alembic migration `0002_workflow_tasks` before using these routes. The migration creates the task table and indexes without touching existing tenant or audit data. Tests cover tenant isolation and source-event uniqueness.

## Next automation increments

1. Event-to-task rules for commerce, finance, procurement and HR events.
2. Approval policies with role-based approvers, deadlines, escalation and immutable decisions.
3. Scheduled due-date and SLA monitoring with notification delivery and retry/dead-letter handling.
4. A unified operational workbench with queues, ownership, aging and exception management.
