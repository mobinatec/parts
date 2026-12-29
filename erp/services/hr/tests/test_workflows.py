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
        slips = client.get(f"/api/v1/payroll/runs/{run_id}/payslips", headers=headers)
        assert slips.status_code == 200, slips.text
        assert slips.json()[0]["net_pay"] == "10250000.00"

        finalized = client.post(f"/api/v1/payroll/runs/{run_id}/finalize", headers=headers)
        assert finalized.status_code == 200, finalized.text
        included = client.get("/api/v1/commissions?status=included_in_payroll", headers=headers)
        assert included.status_code == 200 and len(included.json()) == 1


def test_jalali_payroll_period_uses_exact_gregorian_boundaries():
    with TestClient(app) as client:
        tenant = "3f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10"
        headers = {"X-Tenant-ID": tenant}
        employee = client.post("/api/v1/employees", headers=headers, json={
            "employee_code": "EMP-JALALI-1405-01", "first_name": "Nima", "last_name": "Jalali",
            "employment_type": "employee"
        })
        assert employee.status_code == 201, employee.text
        employee_id = employee.json()["id"]
        contract = client.post(f"/api/v1/employees/{employee_id}/contracts", headers=headers, json={
            "starts_on": "2026-03-21", "ends_on": "2026-04-20",
            "base_salary": "20000000", "currency": "IRR", "pay_frequency": "monthly",
            "commission_rate": "0"
        })
        assert contract.status_code == 201, contract.text
        commission = client.post(f"/api/v1/employees/{employee_id}/commissions", headers=headers, json={
            "earned_on": "2026-04-20", "amount": "500000", "currency": "IRR",
            "source_type": "order", "source_reference": "JALALI-1405-01"
        })
        assert commission.status_code == 201, commission.text
        approved = client.post(f"/api/v1/commissions/{commission.json()['id']}/decision?approved=true", headers=headers)
        assert approved.status_code == 200, approved.text

        run = client.post("/api/v1/payroll/runs?period_key=1405-01", headers=headers)
        assert run.status_code == 201, run.text
        assert run.json()["period_key"] == "1405-01"
        slips = client.get(f"/api/v1/payroll/runs/{run.json()['id']}/payslips", headers=headers)
        assert slips.status_code == 200 and len(slips.json()) == 1
        assert slips.json()[0]["commission_total"] == "500000.00"


def test_jalali_esfand_leap_and_common_year_month_lengths():
    import jdatetime

    leap_start = jdatetime.date(1399, 12, 1).togregorian()
    leap_next = jdatetime.date(1400, 1, 1).togregorian()
    common_start = jdatetime.date(1400, 12, 1).togregorian()
    common_next = jdatetime.date(1401, 1, 1).togregorian()
    assert (leap_next - leap_start).days == 30
    assert (common_next - common_start).days == 29
    assert jdatetime.date(1399, 12, 30).day == 30
    try:
        jdatetime.date(1400, 12, 30)
    except ValueError:
        pass
    else:
        raise AssertionError("Esfand 30 must be invalid in a non-leap Jalali year")
