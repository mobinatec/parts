import os
import uuid
import hmac
import hashlib
import json
import time
from datetime import datetime, timedelta, timezone
os.environ.setdefault("DATABASE_URL","sqlite://")
os.environ.setdefault("ERP_INTERNAL_SERVICE_TOKEN","finance-test-internal-token")
os.environ.setdefault("STATOUR_FINANCE_INTEGRATION_SECRET","finance-parts-integration-test-secret-32-bytes")
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app import main
from app.models import Base, BusinessPartner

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
    payload={"event_id":"parts-payment-test-1","event_type":"commerce.payment.confirmed","tenant_id":HEADERS_A["X-Tenant-ID"],"data":{"order_id":77,"payment_transaction_id":91,"gateway":"zarinpal","currency":"IRR","amount_minor":25000}}
    raw=json.dumps(payload,separators=(",",":"),sort_keys=True).encode()
    timestamp=str(int(time.time()))
    signature=hmac.new(secret,timestamp.encode()+b"."+raw,hashlib.sha256).hexdigest()
    headers={"X-Statour-Timestamp":timestamp,"X-Statour-Signature":signature,"Content-Type":"application/json"}
    rejected=client.post("/internal/v1/integrations/parts/events",content=raw,headers={**headers,"X-Statour-Signature":"0"*64})
    assert rejected.status_code==401
    first=client.post("/internal/v1/integrations/parts/events",content=raw,headers=headers)
    second=client.post("/internal/v1/integrations/parts/events",content=raw,headers=headers)
    assert first.status_code==202 and first.json()["duplicate"] is False
    assert first.json()["status"]=="POSTED"
    assert second.status_code==202 and second.json()["duplicate"] is True
    assert second.json()["status"]=="POSTED"
    journals=client.get("/api/v1/journal-entries",headers=HEADERS_A).json()
    payment_journals=[j for j in journals if j["source"]=="PARTS_PAYMENT" and j["source_id"]=="parts-payment-test-1"]
    assert len(payment_journals)==1
    assert sum(line["debit"] for line in payment_journals[0]["lines"])==25000
    assert sum(line["credit"] for line in payment_journals[0]["lines"])==25000
    assert client.get("/api/v1/journal-entries",headers=HEADERS_B).json()==[]
    listed=client.get("/api/v1/events?status=POSTED",headers=HEADERS_A).json()
    assert any(x["event_id"]=="parts-payment-test-1" and x["status"]=="POSTED" for x in listed)


def test_distinct_event_cannot_post_same_provider_transaction_twice():
    first=_post_signed_parts_event({
        "event_id":"parts-payment-provider-unique-1",
        "event_type":"commerce.payment.confirmed",
        "tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":904,"payment_transaction_id":"gateway-tx-904","gateway":"zarinpal","currency":"IRR","amount_minor":45000}
    })
    assert first.status_code==202 and first.json()["status"]=="POSTED"
    replay_with_new_event_id=_post_signed_parts_event({
        "event_id":"parts-payment-provider-unique-2",
        "event_type":"commerce.payment.confirmed",
        "tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":904,"payment_transaction_id":"gateway-tx-904","gateway":"zarinpal","currency":"IRR","amount_minor":45000}
    })
    assert replay_with_new_event_id.status_code==202
    assert replay_with_new_event_id.json()["status"]=="NEEDS_REVIEW"
    journals=client.get("/api/v1/journal-entries",headers=HEADERS_A).json()
    matching=[x for x in journals if x["source"]=="PARTS_PAYMENT" and x["source_id"] in {
        "parts-payment-provider-unique-1","parts-payment-provider-unique-2"}]
    assert len(matching)==1
    events=client.get("/api/v1/events?status=NEEDS_REVIEW",headers=HEADERS_A).json()
    assert any(x["event_id"]=="parts-payment-provider-unique-2" for x in events)


def test_payment_event_without_order_reference_is_retained_for_review():
    response=_post_signed_parts_event({
        "event_id":"parts-payment-no-order-1",
        "event_type":"commerce.payment.confirmed",
        "tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"payment_transaction_id":902,"gateway":"zarinpal","currency":"IRR","amount_minor":12000}
    })
    assert response.status_code==202
    assert response.json()["status"]=="NEEDS_REVIEW"
    journals=client.get("/api/v1/journal-entries",headers=HEADERS_A).json()
    assert not any(x["source_id"]=="parts-payment-no-order-1" for x in journals)


def test_payment_event_without_transaction_reference_is_retained_for_review():
    response=_post_signed_parts_event({
        "event_id":"parts-payment-no-transaction-1",
        "event_type":"commerce.payment.confirmed",
        "tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":903,"gateway":"zarinpal","currency":"IRR","amount_minor":12000}
    })
    assert response.status_code==202
    assert response.json()["status"]=="NEEDS_REVIEW"
    journals=client.get("/api/v1/journal-entries",headers=HEADERS_A).json()
    assert not any(x["source_id"]=="parts-payment-no-transaction-1" for x in journals)


def test_invalid_payment_event_is_retained_for_review_without_journal():
    secret=os.environ["STATOUR_FINANCE_INTEGRATION_SECRET"].encode()
    payload={"event_id":"parts-payment-invalid-1","event_type":"commerce.payment.confirmed","tenant_id":HEADERS_A["X-Tenant-ID"],"data":{"order_id":78,"currency":"IRR","amount_minor":0}}
    raw=json.dumps(payload,separators=(",",":"),sort_keys=True).encode()
    timestamp=str(int(time.time()))
    signature=hmac.new(secret,timestamp.encode()+b"."+raw,hashlib.sha256).hexdigest()
    headers={"X-Statour-Timestamp":timestamp,"X-Statour-Signature":signature,"Content-Type":"application/json"}
    response=client.post("/internal/v1/integrations/parts/events",content=raw,headers=headers)
    assert response.status_code==202
    assert response.json()["status"]=="NEEDS_REVIEW"
    duplicate=client.post("/internal/v1/integrations/parts/events",content=raw,headers=headers)
    assert duplicate.json()["duplicate"] is True
    assert duplicate.json()["status"]=="NEEDS_REVIEW"
    review=client.get("/api/v1/events?status=NEEDS_REVIEW",headers=HEADERS_A).json()
    assert any(x["event_id"]=="parts-payment-invalid-1" for x in review)
    journals=client.get("/api/v1/journal-entries",headers=HEADERS_A).json()
    assert not any(x["source_id"]=="parts-payment-invalid-1" for x in journals)


def _post_signed_parts_event(payload):
    secret=os.environ["STATOUR_FINANCE_INTEGRATION_SECRET"].encode()
    raw=json.dumps(payload,separators=(",",":"),sort_keys=True).encode()
    timestamp=str(int(time.time()))
    signature=hmac.new(secret,timestamp.encode()+b"."+raw,hashlib.sha256).hexdigest()
    return client.post("/internal/v1/integrations/parts/events",content=raw,headers={
        "X-Statour-Timestamp":timestamp,"X-Statour-Signature":signature,"Content-Type":"application/json"
    })


def test_fulfillment_recognizes_direct_sale_only_after_verified_payment():
    payment_id="parts-payment-fulfill-direct-1"
    payment=_post_signed_parts_event({
        "event_id":payment_id,"event_type":"commerce.payment.confirmed","tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":501,"payment_transaction_id":601,"gateway":"zarinpal","currency":"IRR","amount_minor":10000}
    })
    assert payment.json()["status"]=="POSTED"
    fulfilled=_post_signed_parts_event({
        "event_id":"parts-fulfillment-direct-1","event_type":"commerce.order.fulfilled","tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":501,"payment_event_id":payment_id,"currency":"IRR","amount_minor":10000,
            "subtotal_minor":10000,"discount_minor":0,"shipping_cost_minor":0,
            "items":[{"order_item_id":1,"seller_store_id":None,"gross_minor":10000,"platform_commission_minor":0,"seller_net_minor":0}]}
    })
    assert fulfilled.status_code==202 and fulfilled.json()["status"]=="POSTED"
    duplicate=_post_signed_parts_event({
        "event_id":"parts-fulfillment-direct-1","event_type":"commerce.order.fulfilled","tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":501,"payment_event_id":payment_id,"currency":"IRR","amount_minor":10000,
            "subtotal_minor":10000,"discount_minor":0,"shipping_cost_minor":0,
            "items":[{"order_item_id":1,"seller_store_id":None,"gross_minor":10000,"platform_commission_minor":0,"seller_net_minor":0}]}
    })
    assert duplicate.json()["duplicate"] is True
    journals=client.get("/api/v1/journal-entries",headers=HEADERS_A).json()
    entries=[x for x in journals if x["source"]=="ORDER_FULFILLMENT" and x["source_id"]=="parts-fulfillment-direct-1"]
    assert len(entries)==1
    assert sum(line["debit"] for line in entries[0]["lines"])==10000
    assert sum(line["credit"] for line in entries[0]["lines"])==10000


def test_marketplace_fulfillment_creates_seller_payable_and_settlement_journal():
    payment_id="parts-payment-marketplace-1"
    paid=_post_signed_parts_event({
        "event_id":payment_id,"event_type":"commerce.payment.confirmed","tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":502,"payment_transaction_id":602,"gateway":"zarinpal","currency":"IRR","amount_minor":10000}
    })
    assert paid.json()["status"]=="POSTED"
    fulfilled=_post_signed_parts_event({
        "event_id":"parts-fulfillment-marketplace-1","event_type":"commerce.order.fulfilled","tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":502,"payment_event_id":payment_id,"currency":"IRR","amount_minor":10000,
            "subtotal_minor":10000,"discount_minor":0,"shipping_cost_minor":0,
            "items":[{"order_item_id":2,"seller_store_id":55,"gross_minor":10000,"platform_commission_minor":1000,"seller_net_minor":9000}]}
    })
    assert fulfilled.json()["status"]=="POSTED"
    accounts=client.get("/api/v1/accounts",headers=HEADERS_A).json()
    payable=next(x for x in accounts if x["code"]=="21S55")
    assert payable["account_type"]=="LIABILITY" and payable["balance_minor"]==-9000
    bank=client.post("/api/v1/accounts",headers=HEADERS_A,json={"code":"1055","name":"Bank","account_type":"ASSET"})
    assert bank.status_code==201
    request=client.post("/api/v1/settlements",headers=HEADERS_A,json={
        "partner_id":"55","amount_minor":9000,"currency":"IRR","destination_ref":"IBAN-REF","idempotency_key":"marketplace-settle-55-1"
    })
    settlement_id=request.json()["id"]
    approved=client.post(f"/api/v1/settlements/{settlement_id}/approve",headers=HEADERS_A)
    assert approved.status_code==200 and approved.json()["status"]=="APPROVED"
    premature=client.post(f"/api/v1/settlements/{settlement_id}/paid?bank_account_code=1055",headers=HEADERS_A)
    assert premature.status_code==200 and premature.json()["status"]=="PAID"
    again=client.post(f"/api/v1/settlements/{settlement_id}/paid?bank_account_code=1000",headers=HEADERS_A)
    assert again.json()["duplicate"] is True
    accounts=client.get("/api/v1/accounts",headers=HEADERS_A).json()
    payable=next(x for x in accounts if x["code"]=="21S55")
    assert payable["balance_minor"]==0
    journals=client.get("/api/v1/journal-entries",headers=HEADERS_A).json()
    assert len([x for x in journals if x["source"]=="SETTLEMENT_PAID" and x["source_id"]==str(settlement_id)])==1


def test_fulfillment_without_posted_payment_is_retained_for_review():
    response=_post_signed_parts_event({
        "event_id":"parts-fulfillment-no-payment-1","event_type":"commerce.order.fulfilled","tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":503,"payment_event_id":"missing-payment","currency":"IRR","amount_minor":1000,
            "subtotal_minor":1000,"discount_minor":0,"shipping_cost_minor":0,
            "items":[{"order_item_id":3,"seller_store_id":None,"gross_minor":1000,"platform_commission_minor":0,"seller_net_minor":0}]}
    })
    assert response.status_code==202 and response.json()["status"]=="NEEDS_REVIEW"
    journals=client.get("/api/v1/journal-entries",headers=HEADERS_A).json()
    assert not any(x["source_id"]=="parts-fulfillment-no-payment-1" for x in journals)


def test_fulfillment_cannot_reference_another_orders_payment():
    payment_id="parts-payment-order-binding-1"
    payment=_post_signed_parts_event({
        "event_id":payment_id,"event_type":"commerce.payment.confirmed","tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":504,"payment_transaction_id":604,"gateway":"zarinpal","currency":"IRR","amount_minor":1000}
    })
    assert payment.json()["status"]=="POSTED"
    response=_post_signed_parts_event({
        "event_id":"parts-fulfillment-wrong-order-1","event_type":"commerce.order.fulfilled","tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":505,"payment_event_id":payment_id,"currency":"IRR","amount_minor":1000,
            "subtotal_minor":1000,"discount_minor":0,"shipping_cost_minor":0,
            "items":[{"order_item_id":5,"seller_store_id":None,"gross_minor":1000,"platform_commission_minor":0,"seller_net_minor":0}]}
    })
    assert response.status_code==202 and response.json()["status"]=="NEEDS_REVIEW"


def test_partial_and_full_refunds_reverse_only_unfulfilled_customer_advance():
    payment_id="parts-payment-refund-1"
    payment=_post_signed_parts_event({
        "event_id":payment_id,"event_type":"commerce.payment.confirmed","tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":701,"payment_transaction_id":801,"gateway":"zarinpal","currency":"IRR","amount_minor":5000}
    })
    assert payment.json()["status"]=="POSTED"
    first=_post_signed_parts_event({
        "event_id":"parts-refund-1a","event_type":"commerce.payment.refunded","tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":701,"payment_event_id":payment_id,"currency":"IRR","amount_minor":2000,"refund_reference":"gateway-ref-1"}
    })
    assert first.json()["status"]=="POSTED"
    second=_post_signed_parts_event({
        "event_id":"parts-refund-1b","event_type":"commerce.payment.refunded","tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":701,"payment_event_id":payment_id,"currency":"IRR","amount_minor":3000,"refund_reference":"gateway-ref-2"}
    })
    assert second.json()["status"]=="POSTED"
    excessive=_post_signed_parts_event({
        "event_id":"parts-refund-1c","event_type":"commerce.payment.refunded","tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":701,"payment_event_id":payment_id,"currency":"IRR","amount_minor":1,"refund_reference":"gateway-ref-3"}
    })
    assert excessive.json()["status"]=="NEEDS_REVIEW"
    journals=client.get("/api/v1/journal-entries",headers=HEADERS_A).json()
    refunds=[x for x in journals if x["source"]=="PARTS_REFUND" and x["source_id"] in {"parts-refund-1a","parts-refund-1b"}]
    assert len(refunds)==2
    assert sum(line["debit"] for entry in refunds for line in entry["lines"])==5000
    assert sum(line["credit"] for entry in refunds for line in entry["lines"])==5000
    review=client.get("/api/v1/events?status=NEEDS_REVIEW",headers=HEADERS_A).json()
    assert any(x["event_id"]=="parts-refund-1c" for x in review)


def test_refund_after_fulfillment_is_held_for_manual_review():
    payment_id="parts-payment-refund-delivered-1"
    paid=_post_signed_parts_event({
        "event_id":payment_id,"event_type":"commerce.payment.confirmed","tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":702,"payment_transaction_id":802,"gateway":"zarinpal","currency":"IRR","amount_minor":4000}
    })
    assert paid.json()["status"]=="POSTED"
    fulfilled=_post_signed_parts_event({
        "event_id":"parts-fulfillment-refund-delivered-1","event_type":"commerce.order.fulfilled","tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":702,"payment_event_id":payment_id,"currency":"IRR","amount_minor":4000,
            "subtotal_minor":4000,"discount_minor":0,"shipping_cost_minor":0,
            "items":[{"order_item_id":2,"seller_store_id":None,"gross_minor":4000,"platform_commission_minor":0,"seller_net_minor":0}]}
    })
    assert fulfilled.json()["status"]=="POSTED"
    refund=_post_signed_parts_event({
        "event_id":"parts-refund-after-delivery-1","event_type":"commerce.payment.refunded","tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":702,"payment_event_id":payment_id,"currency":"IRR","amount_minor":4000,"refund_reference":"gateway-ref-delivered"}
    })
    assert refund.json()["status"]=="NEEDS_REVIEW"
    journals=client.get("/api/v1/journal-entries",headers=HEADERS_A).json()
    assert not any(x["source"]=="PARTS_REFUND" and x["source_id"]=="parts-refund-after-delivery-1" for x in journals)


def test_refund_cannot_reference_another_orders_payment():
    payment_id="parts-payment-refund-binding-1"
    paid=_post_signed_parts_event({
        "event_id":payment_id,"event_type":"commerce.payment.confirmed","tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":703,"payment_transaction_id":803,"gateway":"zarinpal","currency":"IRR","amount_minor":2500}
    })
    assert paid.json()["status"]=="POSTED"
    refund=_post_signed_parts_event({
        "event_id":"parts-refund-wrong-order-1","event_type":"commerce.payment.refunded","tenant_id":HEADERS_A["X-Tenant-ID"],
        "data":{"order_id":704,"payment_event_id":payment_id,"currency":"IRR","amount_minor":2500,"refund_reference":"gateway-ref-wrong-order"}
    })
    assert refund.json()["status"]=="NEEDS_REVIEW"


def test_bank_reconciliation_import_and_exact_match():
    bank=client.post("/api/v1/accounts",headers=HEADERS_A,json={"code":"1060","name":"Operating bank","account_type":"ASSET"})
    expense=client.post("/api/v1/accounts",headers=HEADERS_A,json={"code":"6100","name":"Bank fees","account_type":"EXPENSE"})
    bank_id=bank.json()["id"]
    expense_id=expense.json()["id"]
    posted=client.post("/api/v1/journal-entries",headers=HEADERS_A,json={
        "reference":"bank-fee-001","source":"manual","source_id":"bank-fee-001",
        "lines":[{"account_id":expense_id,"debit":700,"credit":0},{"account_id":bank_id,"debit":0,"credit":700}]
    })
    assert posted.status_code==201
    journals=client.get("/api/v1/journal-entries",headers=HEADERS_A).json()
    bank_line=next(line for entry in journals if entry["id"]==posted.json()["id"] for line in entry["lines"] if line["account_id"]==bank_id)
    imported=client.post("/api/v1/bank-reconciliation/import",headers=HEADERS_A,json={
        "bank_account_code":"1060","lines":[
            {"external_line_id":"stmt-001","value_date":"2026-12-20","amount_minor":-700,"currency":"IRR"},
            {"external_line_id":"stmt-001","value_date":"2026-12-20","amount_minor":-700,"currency":"IRR"}
        ]})
    assert imported.status_code==201
    assert imported.json()["imported"]==1 and imported.json()["duplicates"]==1
    stmt=client.get("/api/v1/bank-reconciliation/lines?bank_account_code=1060",headers=HEADERS_A).json()[0]
    matched=client.post(f"/api/v1/bank-reconciliation/lines/{stmt['id']}/match",headers=HEADERS_A,json={"journal_line_id":bank_line["id"]})
    assert matched.status_code==200 and matched.json()["status"]=="MATCHED"
    repeated=client.post(f"/api/v1/bank-reconciliation/lines/{stmt['id']}/match",headers=HEADERS_A,json={"journal_line_id":bank_line["id"]})
    assert repeated.status_code==409
    assert client.get("/api/v1/bank-reconciliation/lines?status=UNMATCHED",headers=HEADERS_B).json()==[]


def test_bank_reconciliation_rejects_amount_and_account_mismatches():
    bank=client.post("/api/v1/accounts",headers=HEADERS_A,json={"code":"1062","name":"Main bank","account_type":"ASSET"})
    other=client.post("/api/v1/accounts",headers=HEADERS_A,json={"code":"1063","name":"Other bank","account_type":"ASSET"})
    income=client.post("/api/v1/accounts",headers=HEADERS_A,json={"code":"4102","name":"Income","account_type":"REVENUE"})
    bank_id=bank.json()["id"]; other_id=other.json()["id"]; income_id=income.json()["id"]
    posted=client.post("/api/v1/journal-entries",headers=HEADERS_A,json={
        "reference":"bank-in-002","source":"manual","source_id":"bank-in-002",
        "lines":[{"account_id":bank_id,"debit":900,"credit":0},{"account_id":income_id,"debit":0,"credit":900}]
    })
    journals=client.get("/api/v1/journal-entries",headers=HEADERS_A).json()
    bank_line=next(line for entry in journals if entry["id"]==posted.json()["id"] for line in entry["lines"] if line["account_id"]==bank_id)
    imported=client.post("/api/v1/bank-reconciliation/import",headers=HEADERS_A,json={
        "bank_account_code":"1062","lines":[{"external_line_id":"stmt-amount","value_date":"2026-12-21","amount_minor":901}]})
    assert imported.status_code==201
    stmt=client.get("/api/v1/bank-reconciliation/lines?bank_account_code=1062",headers=HEADERS_A).json()[0]
    mismatch=client.post(f"/api/v1/bank-reconciliation/lines/{stmt['id']}/match",headers=HEADERS_A,json={"journal_line_id":bank_line["id"]})
    assert mismatch.status_code==422
    other_journal=client.post("/api/v1/journal-entries",headers=HEADERS_A,json={
        "reference":"bank-other-002","source":"manual","source_id":"bank-other-002",
        "lines":[{"account_id":other_id,"debit":900,"credit":0},{"account_id":income_id,"debit":0,"credit":900}]
    })
    journals=client.get("/api/v1/journal-entries",headers=HEADERS_A).json()
    other_line=next(line for entry in journals if entry["id"]==other_journal.json()["id"] for line in entry["lines"] if line["account_id"]==other_id)
    imported2=client.post("/api/v1/bank-reconciliation/import",headers=HEADERS_A,json={
        "bank_account_code":"1062","lines":[{"external_line_id":"stmt-other","value_date":"2026-12-21","amount_minor":900}]})
    stmt2=next(x for x in client.get("/api/v1/bank-reconciliation/lines?bank_account_code=1062",headers=HEADERS_A).json() if x["external_line_id"]=="stmt-other")
    wrong_account=client.post(f"/api/v1/bank-reconciliation/lines/{stmt2['id']}/match",headers=HEADERS_A,json={"journal_line_id":other_line["id"]})
    assert wrong_account.status_code==422


def test_trial_balance_and_income_statement_reports():
    cash=client.post("/api/v1/accounts",headers=HEADERS_A,json={
        "code":"REPORT-CASH-1","name":"Report cash","account_type":"ASSET"})
    revenue=client.post("/api/v1/accounts",headers=HEADERS_A,json={
        "code":"REPORT-REV-1","name":"Report revenue","account_type":"REVENUE"})
    expense=client.post("/api/v1/accounts",headers=HEADERS_A,json={
        "code":"REPORT-EXP-1","name":"Report expense","account_type":"EXPENSE"})
    assert cash.status_code==201 and revenue.status_code==201 and expense.status_code==201
    posted=client.post("/api/v1/journal-entries",headers=HEADERS_A,json={
        "reference":"report-journal-1","source":"report-test","source_id":"report-journal-1",
        "description":"Trial balance and income statement fixture","currency":"IRR",
        "lines":[
            {"account_id":cash.json()["id"],"debit":1000,"credit":0},
            {"account_id":expense.json()["id"],"debit":500,"credit":0},
            {"account_id":revenue.json()["id"],"debit":0,"credit":1500},
        ]})
    assert posted.status_code==201, posted.text
    trial=client.get("/api/v1/reports/trial-balance",headers=HEADERS_A)
    assert trial.status_code==200, trial.text
    irr=next(x for x in trial.json()["totals_by_currency"] if x["currency"]=="IRR")
    assert irr["debit_total"]==irr["credit_total"] and irr["balanced"] is True
    revenue_row=next(x for x in trial.json()["accounts"] if x["code"]=="REPORT-REV-1")
    assert revenue_row["normal_balance_minor"]==1500
    income=client.get("/api/v1/reports/income-statement?start_date=2020-01-01&end_date=2030-01-01",headers=HEADERS_A)
    assert income.status_code==200, income.text
    result=next(x for x in income.json()["totals_by_currency"] if x["currency"]=="IRR")
    income_accounts={x["code"]:x["activity_minor"] for x in income.json()["accounts"]}
    assert income_accounts["REPORT-REV-1"]==1500
    assert income_accounts["REPORT-EXP-1"]==500
    assert result["revenue_minor"] >= 1500
    assert result["expense_minor"] >= 500
    assert result["net_income_minor"] == result["revenue_minor"] - result["expense_minor"]
    foreign=client.get("/api/v1/reports/trial-balance",headers=HEADERS_B).json()
    assert not any(x["code"]=="REPORT-REV-1" for x in foreign["accounts"])


def test_supplier_invoice_posting_and_partial_payments():
    expense=client.post("/api/v1/accounts",headers=HEADERS_A,json={
        "code":"AP-EXP-001","name":"Office supplies expense","account_type":"EXPENSE"})
    payable=client.post("/api/v1/accounts",headers=HEADERS_A,json={
        "code":"AP-LIAB-001","name":"Accounts payable","account_type":"LIABILITY"})
    bank=client.post("/api/v1/accounts",headers=HEADERS_A,json={
        "code":"AP-BANK-001","name":"Operating bank","account_type":"ASSET"})
    assert all(x.status_code==201 for x in (expense,payable,bank))
    payload={
        "supplier_id":"supplier-42","invoice_number":"INV-2026-0042",
        "source_reference":"PO-2026-008","invoice_date":"2026-12-01",
        "due_date":"2026-12-31","amount_minor":10000,"currency":"IRR",
        "expense_account_code":"AP-EXP-001","payable_account_code":"AP-LIAB-001",
        "idempotency_key":"vendor-bill-create-0042"}
    created=client.post("/api/v1/vendor-bills",headers=HEADERS_A,json=payload)
    repeated=client.post("/api/v1/vendor-bills",headers=HEADERS_A,json=payload)
    assert created.status_code==201 and repeated.json()["duplicate"] is True
    bill_id=created.json()["id"]
    assert client.get("/api/v1/vendor-bills",headers=HEADERS_B).json()==[]
    posted=client.post(f"/api/v1/vendor-bills/{bill_id}/post",headers=HEADERS_A)
    assert posted.status_code==201 and posted.json()["status"]=="POSTED"
    assert client.post(f"/api/v1/vendor-bills/{bill_id}/post",headers=HEADERS_A).json()["duplicate"] is True
    payment_payload={"amount_minor":4000,"bank_account_code":"AP-BANK-001",
        "payment_reference":"transfer-001","idempotency_key":"vendor-bill-payment-0042a"}
    payment=client.post(f"/api/v1/vendor-bills/{bill_id}/payments",headers=HEADERS_A,json=payment_payload)
    assert payment.status_code==201, payment.text
    assert payment.json()["status"]=="PARTIALLY_PAID"
    assert payment.json()["outstanding_minor"]==6000
    duplicate=client.post(f"/api/v1/vendor-bills/{bill_id}/payments",headers=HEADERS_A,json=payment_payload)
    assert duplicate.status_code==201 and duplicate.json()["duplicate"] is True
    excess=client.post(f"/api/v1/vendor-bills/{bill_id}/payments",headers=HEADERS_A,json={
        "amount_minor":6001,"bank_account_code":"AP-BANK-001","idempotency_key":"vendor-bill-payment-excess"})
    assert excess.status_code==422
    final=client.post(f"/api/v1/vendor-bills/{bill_id}/payments",headers=HEADERS_A,json={
        "amount_minor":6000,"bank_account_code":"AP-BANK-001","idempotency_key":"vendor-bill-payment-0042b"})
    assert final.status_code==201 and final.json()["status"]=="PAID"
    listed=client.get("/api/v1/vendor-bills",headers=HEADERS_A).json()
    row=next(x for x in listed if x["id"]==bill_id)
    assert row["paid_minor"]==10000 and row["outstanding_minor"]==0 and row["status"]=="PAID"


def test_customer_invoice_posting_receipts_and_aging():
    receivable=client.post("/api/v1/accounts",headers=HEADERS_A,json={"code":"AR-REC-001","name":"Accounts receivable","account_type":"ASSET"})
    revenue=client.post("/api/v1/accounts",headers=HEADERS_A,json={"code":"AR-REV-001","name":"Service revenue","account_type":"REVENUE"})
    bank=client.post("/api/v1/accounts",headers=HEADERS_A,json={"code":"AR-BANK-001","name":"Customer receipts bank","account_type":"ASSET"})
    assert all(x.status_code==201 for x in (receivable,revenue,bank))
    payload={"customer_id":"customer-77","invoice_number":"AR-2026-0077","source_reference":"CONTRACT-77",
        "invoice_date":"2026-12-01","due_date":"2026-12-31","amount_minor":12000,"currency":"IRR",
        "receivable_account_code":"AR-REC-001","revenue_account_code":"AR-REV-001","idempotency_key":"customer-invoice-create-0077"}
    created=client.post("/api/v1/customer-invoices",headers=HEADERS_A,json=payload)
    repeated=client.post("/api/v1/customer-invoices",headers=HEADERS_A,json=payload)
    assert created.status_code==201 and repeated.json()["duplicate"] is True
    invoice_id=created.json()["id"]
    assert client.get("/api/v1/customer-invoices",headers=HEADERS_B).json()==[]
    assert client.post(f"/api/v1/customer-invoices/{invoice_id}/post",headers=HEADERS_A).status_code==201
    assert client.post(f"/api/v1/customer-invoices/{invoice_id}/post",headers=HEADERS_A).json()["duplicate"] is True
    receipt_payload={"amount_minor":5000,"bank_account_code":"AR-BANK-001","receipt_reference":"customer-transfer-0077a","idempotency_key":"customer-receipt-0077a"}
    receipt=client.post(f"/api/v1/customer-invoices/{invoice_id}/receipts",headers=HEADERS_A,json=receipt_payload)
    assert receipt.status_code==201, receipt.text
    assert receipt.json()["status"]=="PARTIALLY_RECEIVED" and receipt.json()["outstanding_minor"]==7000
    duplicate=client.post(f"/api/v1/customer-invoices/{invoice_id}/receipts",headers=HEADERS_A,json=receipt_payload)
    assert duplicate.status_code==201 and duplicate.json()["duplicate"] is True
    over=client.post(f"/api/v1/customer-invoices/{invoice_id}/receipts",headers=HEADERS_A,json={"amount_minor":7001,"bank_account_code":"AR-BANK-001","idempotency_key":"customer-receipt-excess"})
    assert over.status_code==422
    final=client.post(f"/api/v1/customer-invoices/{invoice_id}/receipts",headers=HEADERS_A,json={"amount_minor":7000,"bank_account_code":"AR-BANK-001","idempotency_key":"customer-receipt-0077b"})
    assert final.status_code==201 and final.json()["status"]=="PAID"
    row=next(x for x in client.get("/api/v1/customer-invoices",headers=HEADERS_A).json() if x["id"]==invoice_id)
    assert row["received_minor"]==12000 and row["outstanding_minor"]==0
    aging=client.get("/api/v1/customer-invoices/aging",headers=HEADERS_A)
    assert aging.status_code==200 and aging.json()["as_of"]


def test_customer_invoice_rejects_foreign_receipt_idempotency_key():
    rec=client.post("/api/v1/accounts",headers=HEADERS_A,json={"code":"AR-REC-002","name":"Receivables","account_type":"ASSET"})
    rev=client.post("/api/v1/accounts",headers=HEADERS_A,json={"code":"AR-REV-002","name":"Revenue","account_type":"REVENUE"})
    bank=client.post("/api/v1/accounts",headers=HEADERS_A,json={"code":"AR-BANK-002","name":"Bank","account_type":"ASSET"})
    assert all(x.status_code==201 for x in (rec,rev,bank))
    def create(customer, invoice, key):
        return client.post("/api/v1/customer-invoices",headers=HEADERS_A,json={"customer_id":customer,"invoice_number":invoice,
            "invoice_date":"2026-12-01","amount_minor":1000,"currency":"IRR","receivable_account_code":"AR-REC-002",
            "revenue_account_code":"AR-REV-002","idempotency_key":key})
    one=create("customer-a","INV-A","customer-invoice-a-0001").json()["id"]
    two=create("customer-b","INV-B","customer-invoice-b-0001").json()["id"]
    for invoice_id in (one,two):
        assert client.post(f"/api/v1/customer-invoices/{invoice_id}/post",headers=HEADERS_A).status_code==201
    payload={"amount_minor":100,"bank_account_code":"AR-BANK-002","idempotency_key":"receipt-global-key-0001"}
    first=client.post(f"/api/v1/customer-invoices/{one}/receipts",headers=HEADERS_A,json=payload)
    assert first.status_code==201
    conflict=client.post(f"/api/v1/customer-invoices/{two}/receipts",headers=HEADERS_A,json=payload)
    assert conflict.status_code==409


def test_parts_business_partner_import_is_authenticated_idempotent_and_tenant_scoped():
    tenant_id = HEADERS_A["X-Tenant-ID"]
    payload = {
        "tenant_id": tenant_id, "external_id": "parts-customer-500",
        "partner_type": "customer", "name": "Customer 500", "company_name": "Acme",
        "phone": "09120000000", "email": "buyer@example.test", "city": "Tehran",
        "address": "Example street", "postal_code": "1234567890", "active": True,
    }
    denied = client.post("/internal/v1/integrations/parts/partners",
        headers={"X-Tenant-ID": tenant_id, "X-ERP-Service-Token": "wrong"}, json=payload)
    assert denied.status_code == 401
    wrong_tenant = client.post("/internal/v1/integrations/parts/partners",
        headers={**HEADERS_B, "X-ERP-Service-Token": "finance-test-internal-token"}, json=payload)
    assert wrong_tenant.status_code == 403
    first = client.post("/internal/v1/integrations/parts/partners",
        headers={"X-Tenant-ID": tenant_id, "X-ERP-Service-Token": "finance-test-internal-token"}, json=payload)
    replay = client.post("/internal/v1/integrations/parts/partners",
        headers={"X-Tenant-ID": tenant_id, "X-ERP-Service-Token": "finance-test-internal-token"}, json=payload)
    assert first.status_code == 201 and first.json()["created"] is True
    assert replay.status_code == 201 and replay.json()["created"] is False
    assert replay.json()["partner_id"] == first.json()["partner_id"]
    updated = client.post("/internal/v1/integrations/parts/partners",
        headers={"X-Tenant-ID": tenant_id, "X-ERP-Service-Token": "finance-test-internal-token"},
        json={**payload, "name": "Customer 500 Updated", "active": False})
    assert updated.status_code == 201 and updated.json()["active"] is False
    type_conflict = client.post("/internal/v1/integrations/parts/partners",
        headers={"X-Tenant-ID": tenant_id, "X-ERP-Service-Token": "finance-test-internal-token"},
        json={**payload, "partner_type": "supplier"})
    assert type_conflict.status_code == 409
    with TestingSession() as db:
        rows = db.query(BusinessPartner).all()
        assert len(rows) == 1
        assert rows[0].tenant_id == uuid.UUID(tenant_id)
        assert rows[0].name == "Customer 500 Updated"
    visible = client.get("/api/v1/business-partners", headers=HEADERS_A)
    hidden = client.get("/api/v1/business-partners", headers=HEADERS_B)
    assert visible.status_code == 200 and len(visible.json()) == 1
    assert visible.json()[0]["partner_type"] == "customer"
    assert hidden.status_code == 200 and hidden.json() == []


def test_uuid_partner_references_are_tenant_and_type_scoped():
    with TestingSession() as db:
        tenant_id = uuid.uuid4()
        partner = BusinessPartner(tenant_id=tenant_id, source_system="parts",
            external_id="parts-partner-validation-1", partner_type="customer", name="Scoped Customer")
        db.add(partner)
        db.commit()
        assert main.validate_business_partner_reference(
            db, tenant_id, str(partner.id), "customer"
        ).id == partner.id
        try:
            main.validate_business_partner_reference(db, uuid.uuid4(), str(partner.id), "customer")
            assert False, "cross-tenant partner reference must be rejected"
        except Exception as error:
            from fastapi import HTTPException
            assert isinstance(error, HTTPException) and error.status_code == 422
        try:
            main.validate_business_partner_reference(db, tenant_id, str(partner.id), "supplier")
            assert False, "partner type mismatch must be rejected"
        except Exception as error:
            from fastapi import HTTPException
            assert isinstance(error, HTTPException) and error.status_code == 422



def test_fiscal_period_close_reopen_audit_and_posting_lock():
    today = datetime.now(timezone.utc).date()
    payload = {
        "period_key": f"test-{today.year}-{today.month:02d}",
        "starts_on": (today - timedelta(days=1)).isoformat(),
        "ends_on": (today + timedelta(days=1)).isoformat(),
    }

    viewer = {**HEADERS_A, "X-Tenant-Role": "viewer"}
    denied = client.post("/api/v1/fiscal-periods", headers=viewer, json=payload)
    assert denied.status_code == 403

    created = client.post("/api/v1/fiscal-periods", headers=HEADERS_A, json=payload)
    assert created.status_code == 201, created.text
    period = created.json()
    assert period["status"] == "OPEN"

    overlap = client.post(
        "/api/v1/fiscal-periods",
        headers=HEADERS_A,
        json={**payload, "period_key": payload["period_key"] + "-overlap"},
    )
    assert overlap.status_code == 409

    account_a = client.post(
        "/api/v1/accounts",
        headers=HEADERS_A,
        json={"code": "FP1000", "name": "Fiscal period debit", "account_type": "ASSET"},
    )
    account_b = client.post(
        "/api/v1/accounts",
        headers=HEADERS_A,
        json={"code": "FP2000", "name": "Fiscal period credit", "account_type": "LIABILITY"},
    )
    assert account_a.status_code == 201 and account_b.status_code == 201

    posted = client.post(
        "/api/v1/journal-entries",
        headers=HEADERS_A,
        json={
            "reference": "fiscal-period-open-post",
            "source": "fiscal-period-test",
            "source_id": "open-1",
            "lines": [
                {"account_id": account_a.json()["id"], "debit": 1250, "credit": 0},
                {"account_id": account_b.json()["id"], "debit": 0, "credit": 1250},
            ],
        },
    )
    assert posted.status_code == 201, posted.text

    closed = client.post(
        f"/api/v1/fiscal-periods/{period['id']}/close",
        headers=HEADERS_A,
        json={"reason": "Month-end reconciliation completed"},
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "CLOSED"
    assert closed.json()["closed_journal_count"] >= 1
    assert closed.json()["closed_debit_total"] == closed.json()["closed_credit_total"]

    blocked = client.post(
        "/api/v1/journal-entries",
        headers=HEADERS_A,
        json={
            "reference": "fiscal-period-closed-post",
            "source": "fiscal-period-test",
            "source_id": "closed-1",
            "lines": [
                {"account_id": account_a.json()["id"], "debit": 50, "credit": 0},
                {"account_id": account_b.json()["id"], "debit": 0, "credit": 50},
            ],
        },
    )
    assert blocked.status_code == 409
    assert "closed" in blocked.text.lower()

    reopened = client.post(
        f"/api/v1/fiscal-periods/{period['id']}/reopen",
        headers=HEADERS_A,
        json={"reason": "Approved adjustment after bank reconciliation"},
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["status"] == "OPEN"

    events = client.get(
        f"/api/v1/fiscal-periods/{period['id']}/events",
        headers=HEADERS_A,
    )
    assert events.status_code == 200
    assert [event["action"] for event in events.json()] == ["CLOSED", "REOPENED"]

    tenant_b_periods = client.get("/api/v1/fiscal-periods", headers=HEADERS_B)
    assert tenant_b_periods.status_code == 200
    assert tenant_b_periods.json() == []


def test_parts_order_invoice_import_requires_mapped_customer_and_is_idempotent():
    tenant_id = HEADERS_A["X-Tenant-ID"]
    partner_payload = {
        "tenant_id": tenant_id, "external_id": "parts-customer-order-91",
        "partner_type": "customer", "name": "Customer 91", "active": True,
    }
    partner = client.post(
        "/internal/v1/integrations/parts/partners",
        headers={"X-Tenant-ID": tenant_id, "X-ERP-Service-Token": "finance-test-internal-token"},
        json=partner_payload,
    )
    assert partner.status_code == 201, partner.text
    ar = client.post("/api/v1/accounts", headers=HEADERS_A, json={
        "code": "1120", "name": "Accounts receivable", "account_type": "ASSET",
    })
    revenue = client.post("/api/v1/accounts", headers=HEADERS_A, json={
        "code": "4120", "name": "Parts sales", "account_type": "REVENUE",
    })
    assert ar.status_code == 201 and revenue.status_code == 201
    payload = {
        "tenant_id": tenant_id, "order_external_id": "91",
        "customer_external_id": "parts-customer-order-91",
        "amount_minor": 1250000, "currency": "IRR",
        "invoice_date": "2026-12-20", "invoice_number": "ST-91",
        "idempotency_key": "parts-order-invoice:91",
        "receivable_account_code": "1120", "revenue_account_code": "4120",
    }
    headers = {"X-Tenant-ID": tenant_id, "X-ERP-Service-Token": "finance-test-internal-token"}
    created = client.post("/internal/v1/integrations/parts/orders/invoices", headers=headers, json=payload)
    assert created.status_code == 201, created.text
    assert created.json()["status"] == "DRAFT"
    duplicate = client.post("/internal/v1/integrations/parts/orders/invoices", headers=headers, json=payload)
    assert duplicate.status_code == 201 and duplicate.json()["duplicate"] is True
    changed = client.post("/internal/v1/integrations/parts/orders/invoices", headers=headers,
                          json={**payload, "amount_minor": 1250001})
    assert changed.status_code == 409
    invoices = client.get("/api/v1/customer-invoices", headers=HEADERS_A).json()
    assert len([x for x in invoices if x["source_reference"] == "parts-order:91"]) == 1
    assert not any(x["source"] == "CUSTOMER_INVOICE"
                   and x["source_id"] == str(created.json()["id"])
                   for x in client.get("/api/v1/journal-entries", headers=HEADERS_A).json())


def test_parts_order_invoice_internal_endpoint_rejects_bad_auth_and_unmapped_customer():
    tenant_id = HEADERS_A["X-Tenant-ID"]
    payload = {
        "tenant_id": tenant_id, "order_external_id": "92",
        "customer_external_id": "not-mapped", "amount_minor": 100,
        "currency": "IRR", "invoice_date": "2026-12-20",
        "invoice_number": "ST-92", "idempotency_key": "parts-order-invoice:92",
        "receivable_account_code": "1120", "revenue_account_code": "4120",
    }
    bad_auth = client.post("/internal/v1/integrations/parts/orders/invoices",
                           headers={"X-Tenant-ID": tenant_id, "X-ERP-Service-Token": "wrong"},
                           json=payload)
    assert bad_auth.status_code == 401
    missing_partner = client.post("/internal/v1/integrations/parts/orders/invoices",
                                  headers={"X-Tenant-ID": tenant_id,
                                           "X-ERP-Service-Token": "finance-test-internal-token"},
                                  json=payload)
    assert missing_partner.status_code == 409


def test_parts_gateway_advance_allocates_to_matching_invoice_without_second_cash_debit():
    tenant_id=HEADERS_A["X-Tenant-ID"]
    event_id="parts-payment-allocation-904"
    payment=_post_signed_parts_event({
        "event_id":event_id,"event_type":"commerce.payment.confirmed","tenant_id":tenant_id,
        "data":{"order_id":904,"payment_transaction_id":"gateway-allocation-904",
                "gateway":"zarinpal","currency":"IRR","amount_minor":45000}
    })
    assert payment.status_code==202 and payment.json()["status"]=="POSTED"

    partner=client.post("/internal/v1/integrations/parts/partners",
        headers={"X-Tenant-ID":tenant_id,"X-ERP-Service-Token":"finance-test-internal-token"},
        json={"tenant_id":tenant_id,"external_id":"parts-customer-allocation-904",
              "partner_type":"customer","name":"Allocation customer","active":True})
    assert partner.status_code==201,partner.text
    ar=client.post("/api/v1/accounts",headers=HEADERS_A,
        json={"code":"ALLOC-AR-904","name":"Allocation receivables","account_type":"ASSET"})
    revenue=client.post("/api/v1/accounts",headers=HEADERS_A,
        json={"code":"ALLOC-REV-904","name":"Allocation revenue","account_type":"REVENUE"})
    assert ar.status_code==201 and revenue.status_code==201

    invoice=client.post("/internal/v1/integrations/parts/orders/invoices",
        headers={"X-Tenant-ID":tenant_id,"X-ERP-Service-Token":"finance-test-internal-token"},
        json={"tenant_id":tenant_id,"order_external_id":"904",
              "customer_external_id":"parts-customer-allocation-904","amount_minor":45000,
              "currency":"IRR","invoice_date":"2026-12-31","invoice_number":"ST-ALLOC-904",
              "idempotency_key":"parts-order-invoice:allocation-904",
              "receivable_account_code":"ALLOC-AR-904","revenue_account_code":"ALLOC-REV-904"})
    assert invoice.status_code==201,invoice.text
    invoice_id=invoice.json()["id"]
    posted=client.post(f"/api/v1/customer-invoices/{invoice_id}/post",headers=HEADERS_A)
    assert posted.status_code==201,posted.text

    mismatch=client.post(f"/api/v1/customer-invoices/{invoice_id}/parts-payment-allocations",
        headers=HEADERS_A,json={"payment_event_id":"not-the-order-payment","amount_minor":1000,
                               "idempotency_key":"alloc-missing-payment-904"})
    assert mismatch.status_code==404

    first=client.post(f"/api/v1/customer-invoices/{invoice_id}/parts-payment-allocations",
        headers=HEADERS_A,json={"payment_event_id":event_id,"amount_minor":30000,
                               "idempotency_key":"alloc-payment-904-part-a"})
    assert first.status_code==201,first.text
    assert first.json()["status"]=="PARTIALLY_RECEIVED"
    assert first.json()["outstanding_minor"]==15000
    duplicate=client.post(f"/api/v1/customer-invoices/{invoice_id}/parts-payment-allocations",
        headers=HEADERS_A,json={"payment_event_id":event_id,"amount_minor":30000,
                               "idempotency_key":"alloc-payment-904-part-a"})
    assert duplicate.status_code==201 and duplicate.json()["duplicate"] is True

    over=client.post(f"/api/v1/customer-invoices/{invoice_id}/parts-payment-allocations",
        headers=HEADERS_A,json={"payment_event_id":event_id,"amount_minor":15001,
                               "idempotency_key":"alloc-payment-904-over"})
    assert over.status_code==422
    final=client.post(f"/api/v1/customer-invoices/{invoice_id}/parts-payment-allocations",
        headers=HEADERS_A,json={"payment_event_id":event_id,"amount_minor":15000,
                               "idempotency_key":"alloc-payment-904-part-b"})
    assert final.status_code==201,final.text
    assert final.json()["status"]=="PAID" and final.json()["outstanding_minor"]==0

    journals=client.get("/api/v1/journal-entries",headers=HEADERS_A).json()
    source=[x for x in journals if x["source"]=="PARTS_PAYMENT" and x["source_id"]==event_id]
    allocations=[x for x in journals if x["source"]=="PARTS_PAYMENT_ALLOCATION"]
    assert len(source)==1 and len(allocations)==2
    assert sum(line["debit"] for line in source[0]["lines"])==45000
    assert sum(line["debit"] for entry in allocations for line in entry["lines"])==45000
    assert all(not any(line["account_id"]==next(
        a["id"] for a in client.get("/api/v1/accounts",headers=HEADERS_A).json()
        if a["code"]=="1105") and line["debit"]>0 for line in entry["lines"])
        for entry in allocations)


def test_invoice_allocation_rejected_after_order_fulfillment_consumes_advance():
    tenant_id=HEADERS_A["X-Tenant-ID"]
    payment_event_id="parts-payment-fulfillment-guard"
    payment=_post_signed_parts_event({
        "event_id":payment_event_id,"event_type":"commerce.payment.confirmed","tenant_id":tenant_id,
        "data":{"order_id":905,"payment_transaction_id":"gateway-tx-fulfillment-905",
                "gateway":"zarinpal","currency":"IRR","amount_minor":45000}
    })
    assert payment.status_code==202 and payment.json()["status"]=="POSTED"
    fulfilled=_post_signed_parts_event({
        "event_id":"parts-fulfillment-guard-905","event_type":"commerce.order.fulfilled",
        "tenant_id":tenant_id,
        "data":{"order_id":905,"payment_event_id":payment_event_id,"amount_minor":45000,
                "subtotal_minor":45000,"discount_minor":0,"shipping_cost_minor":0,"currency":"IRR",
                "items":[{"gross_minor":45000,"platform_commission_minor":4500,
                          "seller_net_minor":40500,"seller_store_id":905}]}
    })
    assert fulfilled.status_code==202 and fulfilled.json()["status"]=="POSTED",fulfilled.text

    partner=client.post("/internal/v1/integrations/parts/partners",
        headers={"X-Tenant-ID":tenant_id,"X-ERP-Service-Token":"finance-test-internal-token"},
        json={"tenant_id":tenant_id,"external_id":"parts-customer-fulfillment-905",
              "partner_type":"customer","name":"Fulfillment customer","active":True})
    assert partner.status_code==201,partner.text
    for payload in [
        {"code":"FUL-GUARD-AR","name":"Fulfillment guard receivable","account_type":"ASSET"},
        {"code":"FUL-GUARD-REV","name":"Fulfillment guard revenue","account_type":"REVENUE"},
    ]:
        created=client.post("/api/v1/accounts",headers=HEADERS_A,json=payload)
        assert created.status_code==201,created.text
    invoice=client.post("/internal/v1/integrations/parts/orders/invoices",
        headers={"X-Tenant-ID":tenant_id,"X-ERP-Service-Token":"finance-test-internal-token"},
        json={"tenant_id":tenant_id,"order_external_id":"905",
              "customer_external_id":"parts-customer-fulfillment-905","amount_minor":45000,
              "currency":"IRR","invoice_date":"2026-12-31","invoice_number":"ST-FUL-GUARD-905",
              "idempotency_key":"parts-order-invoice:fulfillment-905",
              "receivable_account_code":"FUL-GUARD-AR","revenue_account_code":"FUL-GUARD-REV"})
    assert invoice.status_code==201,invoice.text
    invoice_id=invoice.json()["id"]
    posted=client.post(f"/api/v1/customer-invoices/{invoice_id}/post",headers=HEADERS_A)
    assert posted.status_code==201,posted.text
    allocation=client.post(f"/api/v1/customer-invoices/{invoice_id}/parts-payment-allocations",
        headers=HEADERS_A,json={"payment_event_id":payment_event_id,"amount_minor":45000,
                               "idempotency_key":"alloc-after-fulfillment-905"})
    assert allocation.status_code==409
    assert "already consumed" in allocation.json()["detail"]


def test_seller_settlement_approval_reserves_payable_and_blocks_overcommit():
    payable = client.post("/api/v1/accounts", headers=HEADERS_A, json={
        "code": "21S777", "name": "Seller 777 payable", "account_type": "LIABILITY",
    })
    bank = client.post("/api/v1/accounts", headers=HEADERS_A, json={
        "code": "SET-BANK-777", "name": "Settlement bank", "account_type": "ASSET",
    })
    assert payable.status_code == 201 and bank.status_code == 201

    accrued = client.post("/api/v1/journal-entries", headers=HEADERS_A, json={
        "reference": "seller-payable-accrual-777",
        "source": "settlement-test", "source_id": "seller-777-accrual",
        "currency": "IRR",
        "lines": [
            {"account_id": payable.json()["id"], "debit": 0, "credit": 10000},
            {"account_id": bank.json()["id"], "debit": 10000, "credit": 0},
        ],
    })
    assert accrued.status_code == 201, accrued.text

    first = client.post("/api/v1/settlements", headers=HEADERS_A, json={
        "partner_id": "777", "amount_minor": 7000, "currency": "IRR",
        "destination_ref": "seller-bank-777-a", "idempotency_key": "seller-settle-777-a",
    })
    second = client.post("/api/v1/settlements", headers=HEADERS_A, json={
        "partner_id": "777", "amount_minor": 7000, "currency": "IRR",
        "destination_ref": "seller-bank-777-b", "idempotency_key": "seller-settle-777-b",
    })
    assert first.status_code == 201 and second.status_code == 201

    approved = client.post(
        f"/api/v1/settlements/{first.json()['id']}/approve", headers=HEADERS_A
    )
    assert approved.status_code == 200 and approved.json()["status"] == "APPROVED"

    overcommit = client.post(
        f"/api/v1/settlements/{second.json()['id']}/approve", headers=HEADERS_A
    )
    assert overcommit.status_code == 409
    assert "Insufficient unreserved" in overcommit.json()["detail"]

    paid = client.post(
        f"/api/v1/settlements/{first.json()['id']}/paid?bank_account_code=SET-BANK-777",
        headers=HEADERS_A,
    )
    assert paid.status_code == 200 and paid.json()["status"] == "PAID"
    duplicate = client.post(
        f"/api/v1/settlements/{first.json()['id']}/paid?bank_account_code=SET-BANK-777",
        headers=HEADERS_A,
    )
    assert duplicate.status_code == 200 and duplicate.json()["duplicate"] is True

    journals = client.get("/api/v1/journal-entries", headers=HEADERS_A).json()
    settlement_entries = [
        item for item in journals
        if item["source"] == "SETTLEMENT_PAID" and item["source_id"] == str(first.json()["id"])
    ]
    assert len(settlement_entries) == 1


def test_balance_sheet_and_general_ledger_are_balanced_and_tenant_scoped():
    headers = HEADERS_A
    created = {}
    for code, name, kind in [
        ("BS100", "Cash for report", "ASSET"),
        ("BS300", "Capital for report", "EQUITY"),
        ("BS400", "Revenue for report", "REVENUE"),
        ("BS500", "Expense for report", "EXPENSE"),
    ]:
        response = client.post("/api/v1/accounts", headers=headers,
            json={"code": code, "name": name, "account_type": kind, "currency": "IRX"})
        assert response.status_code == 201
        created[code] = response.json()["id"]

    def post(reference, debit_id, credit_id, amount):
        return client.post("/api/v1/journal-entries", headers=headers, json={
            "reference": reference, "source": "finance-report-test", "source_id": reference,
            "description": reference, "currency": "IRX",
            "lines": [{"account_id": debit_id, "debit": amount, "credit": 0},
                      {"account_id": credit_id, "debit": 0, "credit": amount}],
        })

    assert post("bs-capital-1", created["BS100"], created["BS300"], 10000).status_code == 201
    assert post("bs-revenue-1", created["BS100"], created["BS400"], 4000).status_code == 201
    assert post("bs-expense-1", created["BS500"], created["BS100"], 2000).status_code == 201

    today = datetime.now(timezone.utc).date().isoformat()
    report = client.get("/api/v1/reports/balance-sheet",
        headers=headers, params={"as_of": today})
    assert report.status_code == 200
    totals = next(row for row in report.json()["totals_by_currency"] if row["currency"] == "IRX")
    assert totals["assets_minor"] == 12000
    assert totals["current_earnings_minor"] == 2000
    assert totals["balanced"] is True
    other_tenant = client.get("/api/v1/reports/balance-sheet",
        headers=HEADERS_B, params={"as_of": today})
    assert other_tenant.status_code == 200
    assert not any(row["currency"] == "IRX" for row in other_tenant.json()["totals_by_currency"])

    ledger = client.get(f"/api/v1/reports/general-ledger/{created['BS100']}",
        headers=headers, params={"start_date": today, "end_date": today})
    assert ledger.status_code == 200
    assert ledger.json()["opening_balance_minor"] == 0
    assert ledger.json()["closing_balance_minor"] == 12000
    assert len(ledger.json()["entries"]) == 3
    foreign_ledger = client.get(f"/api/v1/reports/general-ledger/{created['BS100']}",
        headers=HEADERS_B, params={"start_date": today, "end_date": today})
    assert foreign_ledger.status_code == 404


def test_vendor_payables_aging_is_currency_and_tenant_scoped():
    tenant_a=uuid.UUID(HEADERS_A["X-Tenant-ID"])
    tenant_b=uuid.UUID(HEADERS_B["X-Tenant-ID"])
    now=datetime.now(timezone.utc)
    with TestingSession() as db:
        db.add_all([
            main.VendorBill(tenant_id=tenant_a,supplier_id="aging-supplier-a",
                invoice_number="AGING-PAST-DUE",invoice_date=now-timedelta(days=60),
                due_date=now-timedelta(days=40),amount_minor=10000,paid_minor=2500,
                currency="IRR",expense_account_code="5000",payable_account_code="2000",
                status="POSTED",idempotency_key="aging-payables-a-1"),
            main.VendorBill(tenant_id=tenant_a,supplier_id="aging-supplier-a",
                invoice_number="AGING-NO-DUE",invoice_date=now,
                due_date=None,amount_minor=5000,paid_minor=0,
                currency="IRR",expense_account_code="5000",payable_account_code="2000",
                status="POSTED",idempotency_key="aging-payables-a-2"),
            main.VendorBill(tenant_id=tenant_b,supplier_id="aging-supplier-b",
                invoice_number="AGING-FOREIGN",invoice_date=now-timedelta(days=60),
                due_date=now-timedelta(days=40),amount_minor=99000,paid_minor=0,
                currency="IRR",expense_account_code="5000",payable_account_code="2000",
                status="POSTED",idempotency_key="aging-payables-b-1"),
        ])
        db.commit()
    response=client.get("/api/v1/vendor-bills/aging",headers=HEADERS_A)
    assert response.status_code==200
    buckets=response.json()["buckets"]
    assert buckets["days_31_60"]["IRR"]=={"amount_minor":7500,"bill_count":1}
    assert buckets["not_due"]["IRR"]=={"amount_minor":5000,"bill_count":1}
    assert client.get("/api/v1/vendor-bills/aging",headers=HEADERS_B).json()["buckets"]["days_31_60"]["IRR"]=={"amount_minor":99000,"bill_count":1}

def test_settlement_available_balance_uses_posted_payable_and_approved_reservations():
    payable=client.post("/api/v1/accounts",headers=HEADERS_A,json={"code":"21S808","name":"Seller 808 payable","account_type":"LIABILITY"})
    revenue=client.post("/api/v1/accounts",headers=HEADERS_A,json={"code":"4108","name":"Control revenue","account_type":"REVENUE"})
    assert payable.status_code==201 and revenue.status_code==201
    posted=client.post("/api/v1/journal-entries",headers=HEADERS_A,json={
        "reference":"seller-808-earned","source":"test","source_id":"seller-808-earned-1","currency":"IRR",
        "lines":[{"account_id":payable.json()["id"],"debit":0,"credit":12000},
                 {"account_id":revenue.json()["id"],"debit":12000,"credit":0}]
    })
    assert posted.status_code==201
    available=client.get("/api/v1/settlements/available",headers=HEADERS_A).json()
    row=next(x for x in available if x["partner_id"]=="808")
    assert row["payable_minor"]==12000 and row["reserved_minor"]==0 and row["available_minor"]==12000
    request=client.post("/api/v1/settlements",headers=HEADERS_A,json={
        "partner_id":"808","amount_minor":5000,"currency":"IRR","destination_ref":"bank-ref-808","idempotency_key":"settle-808-0001"
    })
    assert request.status_code==201
    approved=client.post(f"/api/v1/settlements/{request.json()['id']}/approve",headers=HEADERS_A)
    assert approved.status_code==200
    after=client.get("/api/v1/settlements/available",headers=HEADERS_A).json()
    row=next(x for x in after if x["partner_id"]=="808")
    assert row["reserved_minor"]==5000 and row["available_minor"]==7000

