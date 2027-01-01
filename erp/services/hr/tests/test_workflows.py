import os
import tempfile

DB_FILE = tempfile.NamedTemporaryFile(prefix="erp-hr-test-", suffix=".db", delete=False).name
os.environ["DATABASE_URL"] = f"sqlite:///{DB_FILE}"

from fastapi.testclient import TestClient
from app.main import app


def test_employee_commission_payroll_lifecycle():
    with TestClient(app) as client:
        tenant = "2f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10"
        headers = {"X-Tenant-ID": tenant}
        employee = client.post("/api/v1/employees", headers=headers, json={
            "employee_code": "EMP-001", "first_name": "Sara", "last_name": "Test", "employment_type": "marketer"
        })
        assert employee.status_code == 201, employee.text
        employee_id = employee.json()["id"]

        contract = client.post(f"/api/v1/employees/{employee_id}/contracts", headers=headers, json={
            "starts_on": "2026-01-01", "base_salary": "10000000", "currency": "IRR",
            "pay_frequency": "monthly", "commission_rate": "5"
        })
        assert contract.status_code == 201, contract.text

        commission = client.post(f"/api/v1/employees/{employee_id}/commissions", headers=headers, json={
            "earned_on": "2026-12-10", "amount": "250000", "currency": "IRR",
            "source_type": "order", "source_reference": "ORDER-1"
        })
        assert commission.status_code == 201, commission.text
        commission_id = commission.json()["id"]
        assert commission.json()["status"] == "pending"

        decision = client.post(f"/api/v1/commissions/{commission_id}/decision?approved=true", headers=headers)
        assert decision.status_code == 200, decision.text

        run = client.post("/api/v1/payroll/runs?period_key=2026-12", headers=headers)
        assert run.status_code == 201, run.text
        run_id = run.json()["id"]
        calculated = client.post(f"/api/v1/payroll/runs/{run_id}/calculate", headers=headers)
        assert calculated.status_code == 200, calculated.text
        assert calculated.json()["payslips_created"] == 1
        slips = client.get(f"/api/v1/payroll/runs/{run_id}/payslips", headers=headers)
        assert slips.status_code == 200, slips.text
        assert slips.json()[0]["net_pay"] == "10250000.00"
        adjusted = client.patch(f"/api/v1/payroll/payslips/{slips.json()[0]['id']}/adjustments", headers=headers, json={
            "base_salary": "11000000", "additions": "1000", "deductions": "2000"
        })
        assert adjusted.status_code == 200, adjusted.text
        assert adjusted.json()["net_pay"] == "11249000.00"

        finalized = client.post(f"/api/v1/payroll/runs/{run_id}/finalize", headers=headers)
        assert finalized.status_code == 200, finalized.text
        included = client.get("/api/v1/commissions?status=included_in_payroll", headers=headers)
        assert included.status_code == 200 and len(included.json()) == 1


def test_jalali_payroll_period_uses_exact_gregorian_boundaries():
    with TestClient(app) as client:
        tenant = "3f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10"
        headers = {"X-Tenant-ID": tenant}
        employee = client.post("/api/v1/employees", headers=headers, json={
            "employee_code": "JALALI-EMP-001", "first_name": "Nima", "last_name": "Calendar",
            "employment_type": "employee"
        })
        assert employee.status_code == 201, employee.text
        employee_id = employee.json()["id"]

        contract = client.post(f"/api/v1/employees/{employee_id}/contracts", headers=headers, json={
            "starts_on": "2026-03-21", "ends_on": "2026-04-20", "base_salary": "12000000",
            "currency": "IRR", "pay_frequency": "monthly", "commission_rate": "0"
        })
        assert contract.status_code == 201, contract.text

        commission = client.post(f"/api/v1/employees/{employee_id}/commissions", headers=headers, json={
            "earned_on": "2026-04-20", "amount": "500000", "currency": "IRR",
            "source_type": "order", "source_reference": "JALALI-ORDER-1"
        })
        assert commission.status_code == 201, commission.text
        commission_id = commission.json()["id"]
        decision = client.post(f"/api/v1/commissions/{commission_id}/decision?approved=true", headers=headers)
        assert decision.status_code == 200, decision.text

        run = client.post(
            "/api/v1/payroll/runs?period_key=1405-01&calendar_system=jalali",
            headers=headers,
        )
        assert run.status_code == 201, run.text
        assert run.json()["period_key"] == "1405-01"
        assert run.json()["calendar_system"] == "jalali"
        assert run.json()["period_start"] == "2026-03-21"
        assert run.json()["period_end"] == "2026-04-20"

        run_id = run.json()["id"]
        calculated = client.post(f"/api/v1/payroll/runs/{run_id}/calculate", headers=headers)
        assert calculated.status_code == 200, calculated.text
        assert calculated.json()["payslips_created"] == 1
        slips = client.get(f"/api/v1/payroll/runs/{run_id}/payslips", headers=headers)
        assert slips.status_code == 200, slips.text
        assert len(slips.json()) == 1
        assert slips.json()[0]["net_pay"] == "12500000.00"

        finalized = client.post(f"/api/v1/payroll/runs/{run_id}/finalize", headers=headers)
        assert finalized.status_code == 200, finalized.text
        included = client.get("/api/v1/commissions?status=included_in_payroll", headers=headers)
        assert included.status_code == 200
        assert any(row["id"] == commission_id for row in included.json())

        duplicate = client.post(
            "/api/v1/payroll/runs?period_key=1405-01&calendar_system=jalali",
            headers=headers,
        )
        assert duplicate.status_code == 409


def test_jalali_esfand_leap_and_common_year_boundaries():
    with TestClient(app) as client:
        tenant = "5f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a12"
        headers = {"X-Tenant-ID": tenant}

        leap_run = client.post(
            "/api/v1/payroll/runs?period_key=1403-12&calendar_system=jalali",
            headers=headers,
        )
        assert leap_run.status_code == 201, leap_run.text
        assert leap_run.json()["period_start"] == "2025-02-19"
        # period_end is inclusive: Esfand 30 (2025-03-20) is included.
        assert leap_run.json()["period_end"] == "2025-03-20"

        common_run = client.post(
            "/api/v1/payroll/runs?period_key=1404-12&calendar_system=jalali",
            headers=headers,
        )
        assert common_run.status_code == 201, common_run.text
        assert common_run.json()["period_start"] == "2026-02-20"
        # Non-leap Esfand ends on 29 (2026-03-20).
        assert common_run.json()["period_end"] == "2026-03-20"



def test_payroll_draft_can_be_edited_and_deleted_before_calculation():
    with TestClient(app) as client:
        tenant = "6f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a13"
        headers = {"X-Tenant-ID": tenant}
        created = client.post("/api/v1/payroll/runs?period_key=2026-12", headers=headers)
        assert created.status_code == 201, created.text
        run_id = created.json()["id"]
        assert created.json()["payslips_created"] == 0

        edited = client.patch(f"/api/v1/payroll/runs/{run_id}", headers=headers, json={
            "period_key": "2027-01", "calendar_system": "gregorian"
        })
        assert edited.status_code == 200, edited.text
        assert edited.json()["period_key"] == "2027-01"

        deleted = client.delete(f"/api/v1/payroll/runs/{run_id}", headers=headers)
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()["deleted"] is True

        recreated = client.post("/api/v1/payroll/runs?period_key=2027-01", headers=headers)
        assert recreated.status_code == 201, recreated.text


def test_payroll_template_is_persisted_per_tenant_and_validated():
    with TestClient(app) as client:
        tenant_a = "7f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a14"
        tenant_b = "8f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a15"
        headers_a = {"X-Tenant-ID": tenant_a}
        headers_b = {"X-Tenant-ID": tenant_b}
        saved = client.put("/api/v1/payroll/template", headers=headers_a, json={
            "name": "قالب رسمی", "company_name": "شرکت نمونه", "subtitle": "فیش ماهانه",
            "logo_url": "https://example.com/logo.png", "accent_color": "#123456",
            "footer_text": "محرمانه", "show_employee_code": False, "show_signature": True,
            "show_logo": True, "show_period_dates": True, "show_commission": True,
            "show_additions": True, "show_deductions": True, "show_base_salary": True
        })
        assert saved.status_code == 200, saved.text
        loaded_a = client.get("/api/v1/payroll/template", headers=headers_a)
        loaded_b = client.get("/api/v1/payroll/template", headers=headers_b)
        assert loaded_a.json()["config"]["company_name"] == "شرکت نمونه"
        assert loaded_a.json()["config"]["accent_color"] == "#123456"
        assert loaded_b.json()["config"]["company_name"] == ""
        invalid = client.put("/api/v1/payroll/template", headers=headers_a, json={
            "name": "bad", "logo_url": "javascript:alert(1)"
        })
        assert invalid.status_code == 400
