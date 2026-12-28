import os
import hmac
import hashlib
import json
import time
os.environ.setdefault("DATABASE_URL","sqlite://")
os.environ.setdefault("ERP_INTERNAL_SERVICE_TOKEN","finance-test-internal-token")
os.environ.setdefault("STATOUR_FINANCE_INTEGRATION_SECRET","finance-parts-integration-test-secret-32-bytes")
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app import main
from app.models import Base

engine=create_engine("sqlite://",connect_args={"check_same_thread":False},poolclass=StaticPool)
TestingSession=sessionmaker(bind=engine,autoflush=False,expire_on_commit=False)
Base.metadata.create_all(engine)
main.SessionLocal=TestingSession
client=TestClient(main.app)
HEADERS_A={"X-ERP-Service-Token":"finance-test-internal-token","X-Tenant-ID":"11111111-1111-4111-8111-111111111111","X-ERP-Subject":"user-a","X-Tenant-Role":"owner"}
HEADERS_B={"X-ERP-Service-Token":"finance-test-internal-token","X-Tenant-ID":"22222222-2222-4222-8222-222222222222","X-ERP-Subject":"user-b","X-Tenant-Role":"owner"}

def test_gateway_authentication_required():
    response=client.get("/api/v1/accounts",headers={"X-Tenant-ID":HEADERS_A["X-Tenant-ID"]})
    assert response.status_code==401

def test_tenant_data_isolation_and_balanced_journal():
    a=client.post("/api/v1/accounts",headers=HEADERS_A,json={"code":"1000","name":"Cash A","account_type":"ASSET"})
    b=client.post("/api/v1/accounts",headers=HEADERS_B,json={"code":"1000","name":"Cash B","account_type":"ASSET"})
    assert a.status_code==201 and b.status_code==201
    assert a.json()["id"]!=b.json()["id"]
    assert len(client.get("/api/v1/accounts",headers=HEADERS_A).json())==1
    assert client.get("/api/v1/accounts",headers=HEADERS_A).json()[0]["name"]=="Cash A"
    assert client.get("/api/v1/accounts",headers=HEADERS_B).json()[0]["name"]=="Cash B"
    foreign=client.post("/api/v1/journal-entries",headers=HEADERS_A,json={"reference":"foreign","source":"test","source_id":"1","lines":[{"account_id":b.json()["id"],"debit":100,"credit":0},{"account_id":a.json()["id"],"debit":0,"credit":100}]})
    assert foreign.status_code==422
    posted=client.post("/api/v1/journal-entries",headers=HEADERS_A,json={"reference":"sale-1","source":"order","source_id":"evt-1","lines":[{"account_id":a.json()["id"],"debit":100,"credit":0},{"account_id":a.json()["id"],"debit":0,"credit":100}]})
    assert posted.status_code==201
    reversed_entry=client.post(f"/api/v1/journal-entries/{posted.json()['id']}/reverse",headers=HEADERS_A)
    assert reversed_entry.status_code==201
    assert reversed_entry.json()["reversal_of_id"]==posted.json()["id"]
    journals=client.get("/api/v1/journal-entries",headers=HEADERS_A).json()
    assert len(journals)==2
    assert any(x["status"]=="REVERSED" for x in journals)
    duplicate=client.post("/api/v1/journal-entries",headers=HEADERS_A,json={"reference":"sale-2","source":"order","source_id":"evt-1","lines":[{"account_id":a.json()["id"],"debit":100,"credit":0},{"account_id":a.json()["id"],"debit":0,"credit":100}]})
    assert duplicate.status_code==409

def test_finance_write_role_and_settlement_idempotency():
    viewer={**HEADERS_A,"X-Tenant-Role":"viewer"}
    denied=client.post("/api/v1/accounts",headers=viewer,json={"code":"2000","name":"Payable","account_type":"LIABILITY"})
    assert denied.status_code==403
    payload={"partner_id":"p-1","amount_minor":500,"destination_ref":"bank-ref","idempotency_key":"settlement-0001"}
    first=client.post("/api/v1/settlements",headers=HEADERS_A,json=payload)
    again=client.post("/api/v1/settlements",headers=HEADERS_A,json=payload)
    assert first.status_code==201 and again.status_code==201
    assert again.json()["duplicate"] is True
    assert len(client.get("/api/v1/settlements",headers=HEADERS_A).json())==1
    assert client.get("/api/v1/settlements",headers=HEADERS_B).json()==[]

def test_signed_parts_payment_event_is_tenant_scoped_and_idempotent():
    secret=os.environ["STATOUR_FINANCE_INTEGRATION_SECRET"].encode()
    payload={"event_id":"parts-payment-test-1","event_type":"commerce.payment.confirmed","tenant_id":HEADERS_A["X-Tenant-ID"],"data":{"order_id":77,"amount_minor":25000}}
    raw=json.dumps(payload,separators=(",",":"),sort_keys=True).encode()
    timestamp=str(int(time.time()))
    signature=hmac.new(secret,timestamp.encode()+b"."+raw,hashlib.sha256).hexdigest()
    headers={"X-Statour-Timestamp":timestamp,"X-Statour-Signature":signature,"Content-Type":"application/json"}
    rejected=client.post("/internal/v1/integrations/parts/events",content=raw,headers={**headers,"X-Statour-Signature":"0"*64})
    assert rejected.status_code==401
    first=client.post("/internal/v1/integrations/parts/events",content=raw,headers=headers)
    second=client.post("/internal/v1/integrations/parts/events",content=raw,headers=headers)
    assert first.status_code==202 and first.json()["duplicate"] is False
    assert second.status_code==202 and second.json()["duplicate"] is True
