import os
import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

import jdatetime

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, or_
from sqlalchemy.orm import sessionmaker

from .database import engine
from .models import (
    Base, Employee, EmploymentContract, AttendanceEntry, LeaveRequest,
    CommissionEntry, PayrollRun, Payslip, PayrollTemplate,
)

SERVICE = os.getenv("SERVICE_NAME", "erp-hr")
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
app = FastAPI(title="ERP Human Resources", version="0.2.0", docs_url="/docs")


def tenant_uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except (ValueError, TypeError):
        raise HTTPException(400, "X-Tenant-ID must be a UUID")


@app.on_event("startup")
def initialize_schema():
    # Alembic runs before the production process; create_all remains a local-dev/test convenience.
    runtime = os.getenv("ERP_ENV", os.getenv("ENVIRONMENT", "development")).lower()
    if runtime != "production":
        Base.metadata.create_all(bind=engine)


class EmployeeInput(BaseModel):
    employee_code: str = Field(min_length=1, max_length=40)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=40)
    employment_type: Literal["employee", "marketer", "contractor", "intern"] = "employee"


class ContractInput(BaseModel):
    starts_on: date
    ends_on: date | None = None
    base_salary: Decimal = Field(ge=0, max_digits=20, decimal_places=2)
    currency: str = Field(default="IRR", min_length=3, max_length=3)
    pay_frequency: Literal["monthly", "weekly", "daily", "commission_only"] = "monthly"
    commission_rate: Decimal = Field(default=Decimal("0"), ge=0, le=100, max_digits=8, decimal_places=4)


class AttendanceInput(BaseModel):
    work_date: date
    minutes_worked: int = Field(default=0, ge=0, le=1440)
    status: Literal["present", "absent", "remote", "half_day", "holiday", "sick"] = "present"
    note: str | None = Field(default=None, max_length=500)


class LeaveInput(BaseModel):
    starts_on: date
    ends_on: date
    leave_type: Literal["annual", "sick", "unpaid", "other"] = "annual"
    note: str | None = Field(default=None, max_length=500)


class CommissionInput(BaseModel):
    earned_on: date
    amount: Decimal = Field(gt=0, max_digits=20, decimal_places=2)
    currency: str = Field(default="IRR", min_length=3, max_length=3)
    source_type: str = Field(default="manual", min_length=1, max_length=40)
    source_reference: str | None = Field(default=None, max_length=120)


class PayrollAdjustments(BaseModel):
    base_salary: Decimal | None = Field(default=None, ge=0, max_digits=20, decimal_places=2)
    additions: Decimal = Field(default=Decimal("0"), ge=0, max_digits=20, decimal_places=2)
    deductions: Decimal = Field(default=Decimal("0"), ge=0, max_digits=20, decimal_places=2)

class PayrollRunUpdate(BaseModel):
    period_key: str = Field(min_length=7, max_length=7)
    calendar_system: Literal["gregorian", "jalali"]


class PayrollTemplateInput(BaseModel):
    name: str = Field(default="قالب پیش‌فرض", min_length=1, max_length=120)
    company_name: str = Field(default="", max_length=180)
    subtitle: str = Field(default="فیش حقوق و دستمزد", max_length=180)
    logo_url: str | None = Field(default=None, max_length=1000)
    accent_color: str = Field(default="#176b57", pattern=r"^#[0-9A-Fa-f]{6}$")
    footer_text: str = Field(default="این فیش به‌صورت سیستمی صادر شده است.", max_length=500)
    show_employee_code: bool = True
    show_signature: bool = True
    show_logo: bool = True
    show_period_dates: bool = True
    show_commission: bool = True
    show_additions: bool = True
    show_deductions: bool = True
    show_base_salary: bool = True
    paper_size: Literal["A4", "A5"] = "A4"
    orientation: Literal["portrait", "landscape"] = "portrait"
    density: Literal["comfortable", "compact"] = "comfortable"
    field_order: list[str] = Field(default_factory=lambda: ["employee_name", "employee_code", "period", "period_dates", "base_salary", "commission", "additions", "deductions", "net_pay"], max_length=20)
    visible_fields: list[str] = Field(default_factory=lambda: ["employee_name", "employee_code", "period", "period_dates", "base_salary", "commission", "additions", "deductions", "net_pay"], max_length=20)
    field_labels: dict[str, str] = Field(default_factory=dict)


@app.get("/health")
def health():
    with engine.connect() as connection:
        connection.exec_driver_sql("SELECT 1")
    return {"status": "ok", "service": SERVICE, "database": "ok"}


@app.get("/api/v1/meta")
def metadata():
    return {"service": SERVICE, "api_version": "v1", "module": "hr", "status": "employee-payroll-foundation"}


@app.post("/api/v1/employees", status_code=201)
def create_employee(payload: EmployeeInput, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        row = Employee(tenant_id=tenant_id, **payload.model_dump())
        db.add(row)
        try:
            db.flush()
        except Exception as exc:
            raise HTTPException(409, "Employee code already exists for this company") from exc
        return {"id": str(row.id), "employee_code": row.employee_code, "name": f"{row.first_name} {row.last_name}", "employment_type": row.employment_type}


@app.get("/api/v1/employees")
def list_employees(x_tenant_id: str = Header(...), include_inactive: bool = False):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal() as db:
        query = select(Employee).where(Employee.tenant_id == tenant_id)
        if not include_inactive:
            query = query.where(Employee.is_active.is_(True))
        rows = db.scalars(query.order_by(Employee.employee_code)).all()
        return [{"id": str(x.id), "employee_code": x.employee_code, "first_name": x.first_name, "last_name": x.last_name, "email": x.email, "phone": x.phone, "employment_type": x.employment_type, "is_active": x.is_active} for x in rows]


@app.post("/api/v1/employees/{employee_id}/contracts", status_code=201)
def create_contract(employee_id: uuid.UUID, payload: ContractInput, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    if payload.ends_on and payload.ends_on < payload.starts_on:
        raise HTTPException(400, "Contract end date cannot precede start date")
    with SessionLocal.begin() as db:
        employee = db.scalar(select(Employee).where(Employee.id == employee_id, Employee.tenant_id == tenant_id))
        if not employee:
            raise HTTPException(404, "Employee not found")
        row = EmploymentContract(tenant_id=tenant_id, employee_id=employee_id, **payload.model_dump())
        db.add(row)
        db.flush()
        return {"id": str(row.id), "employee_id": str(employee_id), "base_salary": str(row.base_salary), "currency": row.currency, "pay_frequency": row.pay_frequency}


@app.get("/api/v1/employees/{employee_id}/contracts")
def list_contracts(employee_id: uuid.UUID, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal() as db:
        rows = db.scalars(select(EmploymentContract).where(EmploymentContract.tenant_id == tenant_id, EmploymentContract.employee_id == employee_id).order_by(EmploymentContract.starts_on.desc())).all()
        return [{"id": str(x.id), "starts_on": x.starts_on.isoformat(), "ends_on": x.ends_on.isoformat() if x.ends_on else None, "base_salary": str(x.base_salary), "currency": x.currency, "pay_frequency": x.pay_frequency, "commission_rate": str(x.commission_rate), "is_active": x.is_active} for x in rows]


@app.post("/api/v1/employees/{employee_id}/attendance", status_code=201)
def record_attendance(employee_id: uuid.UUID, payload: AttendanceInput, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        employee = db.scalar(select(Employee).where(Employee.id == employee_id, Employee.tenant_id == tenant_id))
        if not employee:
            raise HTTPException(404, "Employee not found")
        row = db.scalar(select(AttendanceEntry).where(AttendanceEntry.tenant_id == tenant_id, AttendanceEntry.employee_id == employee_id, AttendanceEntry.work_date == payload.work_date))
        if row:
            for key, value in payload.model_dump().items():
                setattr(row, key, value)
        else:
            row = AttendanceEntry(tenant_id=tenant_id, employee_id=employee_id, **payload.model_dump())
            db.add(row)
        db.flush()
        return {"id": str(row.id), "employee_id": str(employee_id), "work_date": row.work_date.isoformat(), "status": row.status, "minutes_worked": row.minutes_worked}


@app.get("/api/v1/attendance")
def list_attendance(start: date, end: date, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    if end < start or (end - start).days > 366:
        raise HTTPException(400, "Date range must be valid and no longer than 367 days")
    with SessionLocal() as db:
        rows = db.scalars(select(AttendanceEntry).where(AttendanceEntry.tenant_id == tenant_id, AttendanceEntry.work_date >= start, AttendanceEntry.work_date <= end).order_by(AttendanceEntry.work_date.desc())).all()
        return [{"id": str(x.id), "employee_id": str(x.employee_id), "work_date": x.work_date.isoformat(), "minutes_worked": x.minutes_worked, "status": x.status, "note": x.note} for x in rows]


@app.post("/api/v1/employees/{employee_id}/leave-requests", status_code=201)
def request_leave(employee_id: uuid.UUID, payload: LeaveInput, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    if payload.ends_on < payload.starts_on:
        raise HTTPException(400, "Leave end date cannot precede start date")
    with SessionLocal.begin() as db:
        if not db.scalar(select(Employee).where(Employee.id == employee_id, Employee.tenant_id == tenant_id)):
            raise HTTPException(404, "Employee not found")
        row = LeaveRequest(tenant_id=tenant_id, employee_id=employee_id, **payload.model_dump())
        db.add(row)
        db.flush()
        return {"id": str(row.id), "status": row.status, "starts_on": row.starts_on.isoformat(), "ends_on": row.ends_on.isoformat()}


@app.get("/api/v1/leave-requests")
def list_leave_requests(x_tenant_id: str = Header(...), status: str = "pending"):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal() as db:
        rows = db.scalars(select(LeaveRequest).where(LeaveRequest.tenant_id == tenant_id, LeaveRequest.status == status).order_by(LeaveRequest.created_at.desc())).all()
        return [{"id": str(x.id), "employee_id": str(x.employee_id), "starts_on": x.starts_on.isoformat(), "ends_on": x.ends_on.isoformat(), "leave_type": x.leave_type, "status": x.status, "note": x.note} for x in rows]


@app.post("/api/v1/leave-requests/{request_id}/decision")
def decide_leave(request_id: uuid.UUID, approved: bool, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        row = db.scalar(select(LeaveRequest).where(LeaveRequest.id == request_id, LeaveRequest.tenant_id == tenant_id))
        if not row:
            raise HTTPException(404, "Leave request not found")
        if row.status != "pending":
            raise HTTPException(409, "Leave request has already been decided")
        row.status = "approved" if approved else "rejected"
        return {"id": str(row.id), "status": row.status}


@app.post("/api/v1/employees/{employee_id}/commissions", status_code=201)
def record_commission(employee_id: uuid.UUID, payload: CommissionInput, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        if not db.scalar(select(Employee).where(Employee.id == employee_id, Employee.tenant_id == tenant_id)):
            raise HTTPException(404, "Employee not found")
        row = CommissionEntry(tenant_id=tenant_id, employee_id=employee_id, **payload.model_dump())
        db.add(row)
        db.flush()
        return {"id": str(row.id), "amount": str(row.amount), "currency": row.currency, "status": row.status}


@app.get("/api/v1/commissions")
def list_commissions(x_tenant_id: str = Header(...), status: str = "pending"):
    tenant_id = tenant_uuid(x_tenant_id)
    allowed = {"pending", "approved", "rejected", "included_in_payroll"}
    if status not in allowed:
        raise HTTPException(400, "Invalid commission status")
    with SessionLocal() as db:
        rows = db.scalars(select(CommissionEntry).where(CommissionEntry.tenant_id == tenant_id, CommissionEntry.status == status).order_by(CommissionEntry.earned_on.desc())).all()
        return [{"id": str(x.id), "employee_id": str(x.employee_id), "earned_on": x.earned_on.isoformat(), "amount": str(x.amount), "currency": x.currency, "source_type": x.source_type, "source_reference": x.source_reference, "status": x.status} for x in rows]


@app.post("/api/v1/commissions/{commission_id}/decision")
def decide_commission(commission_id: uuid.UUID, approved: bool, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        row = db.scalar(select(CommissionEntry).where(CommissionEntry.id == commission_id, CommissionEntry.tenant_id == tenant_id))
        if not row:
            raise HTTPException(404, "Commission entry not found")
        if row.status != "pending":
            raise HTTPException(409, "Only pending commissions can be reviewed")
        row.status = "approved" if approved else "rejected"
        return {"id": str(row.id), "status": row.status}




DEFAULT_PAYSLIP_TEMPLATE = {
    "name": "قالب پیش‌فرض", "company_name": "", "subtitle": "فیش حقوق و دستمزد",
    "logo_url": None, "accent_color": "#176b57",
    "footer_text": "این فیش به‌صورت سیستمی صادر شده است.",
    "show_employee_code": True, "show_signature": True, "show_logo": True,
    "show_period_dates": True, "show_commission": True, "show_additions": True,
    "show_deductions": True, "show_base_salary": True,
}


@app.get("/api/v1/payroll/template")
def get_payroll_template(x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal() as db:
        row = db.scalar(select(PayrollTemplate).where(PayrollTemplate.tenant_id == tenant_id))
        return {"name": row.name, "config": row.config} if row else {"name": DEFAULT_PAYSLIP_TEMPLATE["name"], "config": DEFAULT_PAYSLIP_TEMPLATE}


@app.put("/api/v1/payroll/template")
def save_payroll_template(payload: PayrollTemplateInput, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    config = payload.model_dump()
    allowed_fields = {"employee_name", "employee_code", "period", "period_dates", "base_salary", "commission", "additions", "deductions", "net_pay"}
    if len(set(config["field_order"])) != len(config["field_order"]) or set(config["field_order"]) - allowed_fields:
        raise HTTPException(400, "Invalid payslip field order")
    if set(config["visible_fields"]) - allowed_fields:
        raise HTTPException(400, "Invalid visible payslip fields")
    if set(config["field_labels"]) - allowed_fields or any(len(label) > 80 for label in config["field_labels"].values()):
        raise HTTPException(400, "Invalid payslip field labels")
    if config["logo_url"] and not config["logo_url"].startswith(("https://", "http://")):
        raise HTTPException(400, "Logo URL must use HTTP or HTTPS")
    with SessionLocal.begin() as db:
        row = db.scalar(select(PayrollTemplate).where(PayrollTemplate.tenant_id == tenant_id))
        if row:
            row.name = payload.name
            row.config = config
        else:
            row = PayrollTemplate(tenant_id=tenant_id, name=payload.name, config=config)
            db.add(row)
        db.flush()
        return {"name": row.name, "config": row.config, "updated_at": row.updated_at.isoformat() if row.updated_at else None}


@app.post("/api/v1/payroll/runs", status_code=201)
def create_payroll_run(
    period_key: str,
    calendar_system: Literal["gregorian", "jalali"] = "gregorian",
    x_tenant_id: str = Header(...),
):
    tenant_id = tenant_uuid(x_tenant_id)
    if len(period_key) != 7 or period_key[4] != "-" or not period_key[:4].isdigit() or not (1 <= int(period_key[5:]) <= 12):
        raise HTTPException(400, "period_key must use YYYY-MM")
    year, month = int(period_key[:4]), int(period_key[5:])
    if calendar_system == "jalali":
        try:
            period_start = jdatetime.date(year, month, 1).togregorian()
            next_month = jdatetime.date(year + 1, 1, 1) if month == 12 else jdatetime.date(year, month + 1, 1)
            period_end = next_month.togregorian()
        except ValueError as exc:
            raise HTTPException(400, "Invalid Jalali payroll period") from exc
        stored_period_key = f"J{period_key}"
    else:
        period_start = date.fromisoformat(period_key + "-01")
        period_end = (period_start.replace(day=28) + timedelta(days=4)).replace(day=1)
        stored_period_key = period_key
    with SessionLocal.begin() as db:
        existing = db.scalar(select(PayrollRun).where(PayrollRun.tenant_id == tenant_id, PayrollRun.period_key == stored_period_key))
        if existing:
            raise HTTPException(409, "Payroll run already exists for this period")
        run = PayrollRun(tenant_id=tenant_id, period_key=stored_period_key, calendar_system=calendar_system, period_start=period_start, period_end=period_end)
        db.add(run)
        db.flush()
        return {"id": str(run.id), "period_key": period_key, "calendar_system": calendar_system,
                "period_start": period_start.isoformat(), "period_end": (period_end - timedelta(days=1)).isoformat(),
                "status": run.status, "payslips_created": 0, "calculation_status": "not_calculated"}


@app.post("/api/v1/payroll/runs/{run_id}/calculate")
def calculate_payroll_run(run_id: uuid.UUID, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    period_last_day = None
    with SessionLocal.begin() as db:
        run = db.scalar(select(PayrollRun).where(PayrollRun.id == run_id, PayrollRun.tenant_id == tenant_id))
        if not run:
            raise HTTPException(404, "Payroll run not found")
        if run.status != "draft":
            raise HTTPException(409, "Only draft payroll runs can be calculated")
        existing_slips = db.scalars(select(Payslip).where(Payslip.tenant_id == tenant_id, Payslip.payroll_run_id == run.id)).all()
        if existing_slips:
            raise HTTPException(409, "Payslips already exist; delete/recreate draft calculation explicitly")
        period_last_day = run.period_end - timedelta(days=1)
        employees = db.scalars(select(Employee).where(Employee.tenant_id == tenant_id, Employee.is_active.is_(True))).all()
        created = []
        excluded = []
        for employee in employees:
            contract = db.scalar(select(EmploymentContract).where(
                EmploymentContract.tenant_id == tenant_id, EmploymentContract.employee_id == employee.id,
                EmploymentContract.is_active.is_(True), EmploymentContract.starts_on <= run.period_start,
                or_(EmploymentContract.ends_on.is_(None), EmploymentContract.ends_on >= period_last_day)
            ).order_by(EmploymentContract.starts_on.desc()))
            if not contract:
                excluded.append({"employee_id": str(employee.id), "employee_code": employee.employee_code, "reason": "قرارداد فعال منطبق با تمام دوره ندارد"})
                continue
            if contract.pay_frequency not in {"monthly", "commission_only"}:
                excluded.append({"employee_id": str(employee.id), "employee_code": employee.employee_code, "reason": f"تقویم پرداخت {contract.pay_frequency} پیکربندی نشده است"})
                continue
            commissions = db.scalars(select(CommissionEntry).where(
                CommissionEntry.tenant_id == tenant_id, CommissionEntry.employee_id == employee.id,
                CommissionEntry.status == "approved", CommissionEntry.earned_on >= run.period_start,
                CommissionEntry.earned_on < run.period_end
            )).all()
            if any(x.currency != contract.currency for x in commissions):
                excluded.append({"employee_id": str(employee.id), "employee_code": employee.employee_code, "reason": "ارز پورسانت با ارز قرارداد یکسان نیست"})
                continue
            commission_total = sum((x.amount for x in commissions), Decimal("0"))
            base = Decimal("0") if contract.pay_frequency == "commission_only" else contract.base_salary
            slip = Payslip(tenant_id=tenant_id, payroll_run_id=run.id, employee_id=employee.id,
                base_salary=base, commission_total=commission_total, additions=Decimal("0"),
                deductions=Decimal("0"), net_pay=base + commission_total, currency=contract.currency)
            db.add(slip)
            created.append(str(employee.id))
        db.flush()
        return {"id": str(run.id), "status": run.status, "payslips_created": len(created),
                "excluded_employees": excluded, "eligible_employees": len(created) + len(excluded)}


@app.patch("/api/v1/payroll/runs/{run_id}")
def update_payroll_run(run_id: uuid.UUID, payload: PayrollRunUpdate, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    if len(payload.period_key) != 7 or payload.period_key[4] != "-" or not payload.period_key[:4].isdigit() or not (1 <= int(payload.period_key[5:]) <= 12):
        raise HTTPException(400, "period_key must use YYYY-MM")
    year, month = int(payload.period_key[:4]), int(payload.period_key[5:])
    if payload.calendar_system == "jalali":
        try:
            start = jdatetime.date(year, month, 1).togregorian()
            nxt = jdatetime.date(year + 1, 1, 1) if month == 12 else jdatetime.date(year, month + 1, 1)
            end = nxt.togregorian()
        except ValueError as exc:
            raise HTTPException(400, "Invalid Jalali payroll period") from exc
        key = "J" + payload.period_key
    else:
        start = date.fromisoformat(payload.period_key + "-01")
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        key = payload.period_key
    with SessionLocal.begin() as db:
        run = db.scalar(select(PayrollRun).where(PayrollRun.id == run_id, PayrollRun.tenant_id == tenant_id))
        if not run:
            raise HTTPException(404, "Payroll run not found")
        if run.status != "draft":
            raise HTTPException(409, "Only draft payroll runs can be edited")
        if db.scalar(select(Payslip.id).where(Payslip.tenant_id == tenant_id, Payslip.payroll_run_id == run.id)):
            raise HTTPException(409, "Delete draft payslips before changing the payroll period")
        duplicate = db.scalar(select(PayrollRun.id).where(PayrollRun.tenant_id == tenant_id, PayrollRun.period_key == key, PayrollRun.id != run.id))
        if duplicate:
            raise HTTPException(409, "Payroll run already exists for this period")
        run.period_key, run.calendar_system, run.period_start, run.period_end = key, payload.calendar_system, start, end
        return {"id": str(run.id), "period_key": payload.period_key, "calendar_system": payload.calendar_system,
                "period_start": start.isoformat(), "period_end": (end - timedelta(days=1)).isoformat(), "status": run.status}


@app.delete("/api/v1/payroll/runs/{run_id}")
def delete_payroll_run(run_id: uuid.UUID, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        run = db.scalar(select(PayrollRun).where(PayrollRun.id == run_id, PayrollRun.tenant_id == tenant_id))
        if not run:
            raise HTTPException(404, "Payroll run not found")
        if run.status != "draft":
            raise HTTPException(409, "Only draft payroll runs can be deleted")
        slips = db.scalars(select(Payslip).where(Payslip.tenant_id == tenant_id, Payslip.payroll_run_id == run.id)).all()
        for slip in slips:
            db.delete(slip)
        db.delete(run)
        return {"id": str(run_id), "deleted": True, "payslips_deleted": len(slips)}


@app.get("/api/v1/payroll/runs")
def list_payroll_runs(x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal() as db:
        rows = db.scalars(select(PayrollRun).where(PayrollRun.tenant_id == tenant_id).order_by(PayrollRun.period_start.desc())).all()
        return [{
            "id": str(x.id),
            "period_key": x.period_key[1:] if x.calendar_system == "jalali" and x.period_key.startswith("J") else x.period_key,
            "calendar_system": x.calendar_system,
            "period_start": x.period_start.isoformat(),
            "period_end": (x.period_end - timedelta(days=1)).isoformat(),
            "status": x.status,
            "created_at": x.created_at.isoformat(),
        } for x in rows]


@app.get("/api/v1/payroll/runs/{run_id}/payslips")
def list_payslips(run_id: uuid.UUID, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal() as db:
        rows = db.scalars(select(Payslip).where(Payslip.tenant_id == tenant_id, Payslip.payroll_run_id == run_id)).all()
        return [{"id": str(x.id), "employee_id": str(x.employee_id), "base_salary": str(x.base_salary), "commission_total": str(x.commission_total), "additions": str(x.additions), "deductions": str(x.deductions), "net_pay": str(x.net_pay), "currency": x.currency} for x in rows]



@app.patch("/api/v1/payroll/payslips/{payslip_id}/adjustments")
def adjust_payslip(payslip_id: uuid.UUID, payload: PayrollAdjustments, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        slip = db.scalar(select(Payslip).where(Payslip.id == payslip_id, Payslip.tenant_id == tenant_id))
        if not slip:
            raise HTTPException(404, "Payslip not found")
        run = db.scalar(select(PayrollRun).where(PayrollRun.id == slip.payroll_run_id, PayrollRun.tenant_id == tenant_id))
        if not run or run.status != "draft":
            raise HTTPException(409, "Adjustments are allowed only while the payroll run is draft")
        if payload.base_salary is not None:
            slip.base_salary = payload.base_salary
        slip.additions = payload.additions
        slip.deductions = payload.deductions
        slip.net_pay = slip.base_salary + slip.commission_total + slip.additions - slip.deductions
        if slip.net_pay < 0:
            raise HTTPException(400, "Net pay cannot be negative")
        return {"id": str(slip.id), "base_salary": str(slip.base_salary), "commission_total": str(slip.commission_total), "additions": str(slip.additions), "deductions": str(slip.deductions), "net_pay": str(slip.net_pay), "currency": slip.currency}

@app.post("/api/v1/payroll/runs/{run_id}/finalize")
def finalize_payroll(run_id: uuid.UUID, x_tenant_id: str = Header(...)):
    tenant_id = tenant_uuid(x_tenant_id)
    with SessionLocal.begin() as db:
        run = db.scalar(select(PayrollRun).where(PayrollRun.id == run_id, PayrollRun.tenant_id == tenant_id))
        if not run:
            raise HTTPException(404, "Payroll run not found")
        if run.status != "draft":
            raise HTTPException(409, "Only draft payroll runs can be finalized")
        period_start = run.period_start
        period_end = run.period_end
        slips = db.scalars(select(Payslip).where(Payslip.tenant_id == tenant_id, Payslip.payroll_run_id == run.id)).all()
        for slip in slips:
            if slip.net_pay < 0:
                raise HTTPException(409, "Payroll contains a negative net pay")
            commissions = db.scalars(select(CommissionEntry).where(
                CommissionEntry.tenant_id == tenant_id,
                CommissionEntry.employee_id == slip.employee_id,
                CommissionEntry.status == "approved",
                CommissionEntry.earned_on >= period_start,
                CommissionEntry.earned_on < period_end,
            )).all()
            if any(x.currency != slip.currency for x in commissions):
                raise HTTPException(409, "Commission currency changed after payroll calculation; rebuild the draft")
            for commission in commissions:
                commission.status = "included_in_payroll"
        run.status = "finalized"
        return {"id": str(run.id), "status": run.status, "payslips": len(slips), "commissions_included": sum(1 for _ in db.scalars(select(CommissionEntry.id).where(CommissionEntry.tenant_id == tenant_id, CommissionEntry.status == "included_in_payroll", CommissionEntry.earned_on >= period_start, CommissionEntry.earned_on < period_end)).all())}

