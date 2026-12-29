# HR and payroll module — API contract (v1)

All endpoints are tenant-scoped. The API Gateway validates the OIDC access token, checks active membership in Core, enforces the tenant role, and forwards the selected `X-Tenant-ID`. HR writes require an `owner`, `admin`, or `hr` tenant role.

## Employees and contracts

- `POST /api/v1/hr/employees` — create an employee or marketer.
- `GET /api/v1/hr/employees` — list active employees; `include_inactive=true` includes archived records.
- `POST /api/v1/hr/employees/{id}/contracts` — add a dated compensation contract.
- `GET /api/v1/hr/employees/{id}/contracts` — list contract history.

Employee types: `employee`, `marketer`, `contractor`, `intern`. Contracts record base salary, currency, pay frequency and a commission-rate field. Commission-rate policy is stored, but automatic commission generation from sales is not yet connected to the commerce event stream.

## Attendance and leave

- `POST /api/v1/hr/employees/{id}/attendance` — upsert one attendance record per employee and date.
- `GET /api/v1/hr/attendance?start=YYYY-MM-DD&end=YYYY-MM-DD` — list attendance in a bounded date range.
- `POST /api/v1/hr/employees/{id}/leave-requests` — submit a leave request.
- `GET /api/v1/hr/leave-requests?status=pending` — list requests by status.
- `POST /api/v1/hr/leave-requests/{id}/decision?approved=true|false` — approve or reject a pending request.

## Commission and payroll

- `POST /api/v1/hr/employees/{id}/commissions` — record an approved commission entry.
- `POST /api/v1/hr/payroll/runs?period_key=YYYY-MM` — create a draft monthly payroll run.
- `GET /api/v1/hr/payroll/runs` — list runs.
- `GET /api/v1/hr/payroll/runs/{id}/payslips` — inspect draft payslips.
- `PATCH /api/v1/hr/payroll/payslips/{id}/adjustments` — set draft additions and deductions.
- `POST /api/v1/hr/payroll/runs/{id}/finalize` — finalize a draft run.

The current calculator supports monthly and commission-only contracts. Other frequencies are rejected until a pay calendar is configured. Commission entries require explicit approval and are included only when approved and in the matching period/currency. Finalizing a run marks included commission entries as `included_in_payroll` so they cannot be paid twice in a later run. Finalization freezes the run against further adjustments; it does not mean that money has been transferred to the employee.

## Important production boundary

This is the first operational HR workflow slice, not a jurisdiction-compliant payroll engine. It does not yet calculate statutory tax, social insurance, pension, overtime, holiday premiums, accruals, payslip PDF delivery, bank payment files or accounting journal entries. Those rules must be configured and legally reviewed per country/company before payroll is used to pay staff. Schema bootstrap currently uses SQLAlchemy metadata creation; versioned migrations and audit trails remain a production gate.
