import os
import secrets
import uuid
import hashlib
import hmac
import json
import time
from typing import Literal
from datetime import date, datetime, time as datetime_time, timedelta, timezone
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .database import engine, SessionLocal
from .models import Base, LedgerAccount, JournalEntry, JournalLine, PartnerContract, Settlement, IntegrationEvent, PartsPaymentReference, PartsPaymentAllocation, BankStatementLine, VendorBill, VendorBillPayment, CustomerInvoice, CustomerReceipt, AccountType, JournalStatus, SettlementStatus, BusinessPartner, FiscalPeriod, FiscalPeriodEvent

SERVICE_TOKEN=os.environ["ERP_INTERNAL_SERVICE_TOKEN"]
PARTS_INTEGRATION_SECRET=os.getenv("STATOUR_FINANCE_INTEGRATION_SECRET","").strip()
app=FastAPI(title="ERP Finance",version="0.1.0",docs_url=None,redoc_url=None)

@app.on_event("startup")
def initialize_schema():
    # Alembic runs before the production process; create_all remains a local-dev/test convenience.
    runtime = os.getenv("ERP_ENV", os.getenv("ENVIRONMENT", "development")).lower()
    if runtime != "production":
        Base.metadata.create_all(bind=engine)


def db_session():
    db=SessionLocal()
    try: yield db
    finally: db.close()

def tenant_context(x_erp_service_token:str|None=Header(default=None),x_tenant_id:str|None=Header(default=None),x_erp_subject:str|None=Header(default=None),x_tenant_role:str|None=Header(default=None)):
    if not x_erp_service_token or not secrets.compare_digest(x_erp_service_token,SERVICE_TOKEN):
        raise HTTPException(401,"Trusted ERP gateway required")
    try: tenant_id=uuid.UUID(str(x_tenant_id))
    except (ValueError,TypeError,AttributeError): raise HTTPException(400,"Valid tenant context required")
    if not x_erp_subject or len(x_erp_subject)>160: raise HTTPException(401,"Verified user context required")
    return {"tenant_id":tenant_id,"subject":x_erp_subject,"role":x_tenant_role or "viewer"}

def can_write(ctx=Depends(tenant_context)):
    if ctx["role"] not in {"owner","admin","finance"}: raise HTTPException(403,"Finance write permission required")
    return ctx

def can_admin(ctx=Depends(tenant_context)):
    if ctx["role"] not in {"owner", "admin"}:
        raise HTTPException(403, "Finance administrator permission required")
    return ctx


def _assert_posting_period_open(db: Session, tenant_id: uuid.UUID):
    # Backward compatibility: tenants without configured fiscal periods remain in legacy mode.
    has_periods = db.scalar(select(FiscalPeriod.id).where(FiscalPeriod.tenant_id == tenant_id).limit(1))
    if not has_periods:
        return None
    posting_date = datetime.now(timezone.utc).date()
    period = db.scalar(
        select(FiscalPeriod)
        .where(
            FiscalPeriod.tenant_id == tenant_id,
            FiscalPeriod.starts_on <= posting_date,
            FiscalPeriod.ends_on >= posting_date,
        )
        .with_for_update()
    )
    if period is None:
        raise HTTPException(409, f"No fiscal period covers posting date {posting_date.isoformat()}.")
    if period.status != "OPEN":
        raise HTTPException(409, f"Fiscal period {period.period_key} is closed; journal posting is blocked.")
    return period


def _fiscal_period_dict(period: FiscalPeriod):
    return {
        "id": period.id,
        "period_key": period.period_key,
        "starts_on": period.starts_on.isoformat(),
        "ends_on": period.ends_on.isoformat(),
        "status": period.status,
        "created_at": period.created_at.isoformat(),
        "closed_at": period.closed_at.isoformat() if period.closed_at else None,
        "closed_by": period.closed_by,
        "close_reason": period.close_reason,
        "closed_journal_count": period.closed_journal_count,
        "closed_debit_total": period.closed_debit_total,
        "closed_credit_total": period.closed_credit_total,
        "reopened_at": period.reopened_at.isoformat() if period.reopened_at else None,
        "reopened_by": period.reopened_by,
        "reopen_reason": period.reopen_reason,
    }

class AccountIn(BaseModel):
    code:str=Field(min_length=1,max_length=32)
    name:str=Field(min_length=1,max_length=160)
    account_type:Literal["ASSET","LIABILITY","EQUITY","REVENUE","EXPENSE"]
    currency:str=Field(default="IRR",min_length=3,max_length=3)
class LineIn(BaseModel):
    account_id:int=Field(gt=0)
    debit:int=Field(default=0,ge=0)
    credit:int=Field(default=0,ge=0)
    memo:str=Field(default="",max_length=250)
class JournalIn(BaseModel):
    reference:str=Field(min_length=1,max_length=100)
    source:str=Field(min_length=1,max_length=50)
    source_id:str=Field(min_length=1,max_length=140)
    description:str=Field(default="",max_length=4000)
    currency:str=Field(default="IRR",min_length=3,max_length=3)
    lines:list[LineIn]=Field(min_length=2,max_length=100)
class ContractIn(BaseModel):
    partner_id:str=Field(min_length=1,max_length=120)
    name:str=Field(min_length=1,max_length=180)
    model:Literal["marketplace","reseller","hybrid","partnership","commission","fixed_fee","revenue_share"]="marketplace"
    commission_bps:int=Field(default=0,ge=0,le=10000)
    fixed_fee_minor:int=Field(default=0,ge=0)
class StatementLineIn(BaseModel):
    external_line_id:str=Field(min_length=1,max_length=160)
    value_date:date
    amount_minor:int
    currency:str=Field(default="IRR",min_length=3,max_length=3)
    external_reference:str=Field(default="",max_length=180)
    description:str=Field(default="",max_length=500)

class StatementImportIn(BaseModel):
    bank_account_code:str=Field(min_length=1,max_length=32)
    lines:list[StatementLineIn]=Field(min_length=1,max_length=500)

class ReconciliationMatchIn(BaseModel):
    journal_line_id:int=Field(gt=0)

class FiscalPeriodIn(BaseModel):
    period_key: str = Field(min_length=1, max_length=24, pattern=r"^[A-Za-z0-9._-]+$")
    starts_on: date
    ends_on: date


class FiscalPeriodActionIn(BaseModel):
    reason: str = Field(min_length=10, max_length=1000)


class PartsBusinessPartnerInput(BaseModel):
    tenant_id: uuid.UUID
    external_id: str = Field(min_length=1, max_length=160)
    partner_type: Literal["customer", "supplier"]
    name: str = Field(min_length=1, max_length=200)
    company_name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=100)
    address: str | None = None
    postal_code: str | None = Field(default=None, max_length=20)
    active: bool = True


class PartsOrderInvoiceInput(BaseModel):
    tenant_id: uuid.UUID
    order_external_id: str = Field(min_length=1, max_length=140)
    customer_external_id: str = Field(min_length=1, max_length=160)
    amount_minor: int = Field(gt=0)
    currency: str = Field(min_length=3, max_length=3)
    invoice_date: date
    invoice_number: str = Field(min_length=1, max_length=120)
    idempotency_key: str = Field(min_length=8, max_length=140)
    receivable_account_code: str = Field(min_length=1, max_length=32)
    revenue_account_code: str = Field(min_length=1, max_length=32)


class PartsPaymentAllocationIn(BaseModel):
    payment_event_id: str = Field(min_length=1, max_length=140)
    amount_minor: int = Field(gt=0)
    idempotency_key: str = Field(min_length=8, max_length=140)


class VendorBillIn(BaseModel):
    supplier_id: str = Field(min_length=1, max_length=120)
    invoice_number: str = Field(min_length=1, max_length=120)
    source_reference: str = Field(default="", max_length=140)
    invoice_date: date
    due_date: date | None = None
    amount_minor: int = Field(gt=0)
    currency: str = Field(default="IRR", min_length=3, max_length=3)
    expense_account_code: str = Field(min_length=1, max_length=32)
    payable_account_code: str = Field(min_length=1, max_length=32)
    idempotency_key: str = Field(min_length=8, max_length=140)


class VendorBillPaymentIn(BaseModel):
    amount_minor: int = Field(gt=0)
    bank_account_code: str = Field(min_length=1, max_length=32)
    payment_reference: str = Field(default="", max_length=180)
    idempotency_key: str = Field(min_length=8, max_length=140)




class CustomerInvoiceIn(BaseModel):
    customer_id: str = Field(min_length=1, max_length=120)
    invoice_number: str = Field(min_length=1, max_length=120)
    source_reference: str = Field(default="", max_length=140)
    invoice_date: date
    due_date: date | None = None
    amount_minor: int = Field(gt=0)
    currency: str = Field(default="IRR", min_length=3, max_length=3)
    receivable_account_code: str = Field(min_length=1, max_length=32)
    revenue_account_code: str = Field(min_length=1, max_length=32)
    idempotency_key: str = Field(min_length=8, max_length=140)


class CustomerReceiptIn(BaseModel):
    amount_minor: int = Field(gt=0)
    bank_account_code: str = Field(min_length=1, max_length=32)
    receipt_reference: str = Field(default="", max_length=180)
    idempotency_key: str = Field(min_length=8, max_length=140)


class SettlementIn(BaseModel):
    partner_id:str=Field(min_length=1,max_length=120)
    amount_minor:int=Field(gt=0)
    currency:str=Field(default="IRR",min_length=3,max_length=3)
    destination_ref:str=Field(min_length=1,max_length=180)
    idempotency_key:str=Field(min_length=8,max_length=140)

def _ensure_system_account(db:Session, tenant_id:uuid.UUID, code:str, name:str, account_type:AccountType, currency:str):
    account=db.scalar(select(LedgerAccount).where(
        LedgerAccount.tenant_id==tenant_id,
        LedgerAccount.code==code,
    ))
    if account:
        if account.account_type!=account_type or account.currency!=currency:
            raise ValueError(f"Configured account {code} has an incompatible type or currency")
        if not account.active:
            raise ValueError(f"Configured account {code} is inactive")
        return account
    account=LedgerAccount(
        tenant_id=tenant_id,code=code,name=name,
        account_type=account_type,currency=currency,active=True,
    )
    db.add(account)
    db.flush()
    return account



def _minor(data:dict,key:str)->int:
    value=data.get(key)
    if isinstance(value,bool) or not isinstance(value,int) or value<0:
        raise ValueError(f"{key} must be a non-negative integer")
    return value


def _post_fulfilled_order(db:Session,tenant_id:uuid.UUID,event_id:str,payload:dict):
    _assert_posting_period_open(db, tenant_id)
    data=payload.get("data") or {}
    if not isinstance(data,dict): raise ValueError("Fulfillment data must be an object")
    order_id=data.get("order_id")
    if isinstance(order_id,bool) or not isinstance(order_id,int) or order_id<=0: raise ValueError("A valid order_id is required")
    payment_event_id=str(data.get("payment_event_id","")).strip()
    if not payment_event_id: raise ValueError("payment_event_id is required")
    payment_event=db.scalar(select(IntegrationEvent).where(IntegrationEvent.tenant_id==tenant_id,IntegrationEvent.event_id==payment_event_id,IntegrationEvent.status=="POSTED"))
    payment_journal=db.scalar(select(JournalEntry).where(JournalEntry.tenant_id==tenant_id,JournalEntry.source=="PARTS_PAYMENT",JournalEntry.source_id==payment_event_id,JournalEntry.status==JournalStatus.POSTED))
    if not payment_event or not payment_journal: raise ValueError("Verified payment journal is not posted; fulfillment requires review")
    payment_data=(payment_event.payload or {}).get("data") or {}
    if payment_data.get("order_id")!=order_id: raise ValueError("Referenced payment belongs to a different order")
    amount=_minor(data,"amount_minor")
    if amount<=0 or amount!=sum(line.debit for line in payment_journal.lines): raise ValueError("Fulfillment amount does not match the confirmed payment")
    subtotal=_minor(data,"subtotal_minor"); discount=_minor(data,"discount_minor"); shipping=_minor(data,"shipping_cost_minor")
    if shipping!=0: raise ValueError("Shipping revenue allocation is not configured")
    if subtotal-discount!=amount: raise ValueError("Order subtotal, discount and paid amount do not reconcile")
    items=data.get("items")
    if not isinstance(items,list) or not items: raise ValueError("Fulfillment requires order items")
    gross_total=0; marketplace=False; payable_by_store={}; revenue_minor=0
    for item in items:
        if not isinstance(item,dict): raise ValueError("Each fulfillment item must be an object")
        gross=_minor(item,"gross_minor"); commission=_minor(item,"platform_commission_minor"); seller_net=_minor(item,"seller_net_minor")
        if gross<=0: raise ValueError("Item gross must be positive")
        store_id=item.get("seller_store_id")
        if store_id is None:
            if commission or seller_net: raise ValueError("Direct-sale item cannot contain marketplace allocation")
            revenue_minor+=gross
        else:
            marketplace=True
            if isinstance(store_id,bool) or not isinstance(store_id,int) or store_id<=0: raise ValueError("Invalid seller_store_id")
            if commission+seller_net!=gross: raise ValueError("Seller net plus platform commission must equal item gross")
            payable_by_store[store_id]=payable_by_store.get(store_id,0)+seller_net
            revenue_minor+=commission
        gross_total+=gross
    if marketplace and discount: raise ValueError("Marketplace discount allocation requires an approved policy")
    if gross_total!=subtotal: raise ValueError("Fulfillment item gross total does not match order subtotal")
    if not marketplace: revenue_minor=subtotal-discount
    if revenue_minor+sum(payable_by_store.values())!=amount: raise ValueError("Fulfillment allocations do not reconcile to the paid amount")
    currency=str(data.get("currency","IRR")).upper()
    if len(currency)!=3 or not currency.isalpha(): raise ValueError("Invalid fulfillment currency")
    if payment_journal.currency!=currency or str(payment_data.get("currency","IRR")).upper()!=currency:
        raise ValueError("Fulfillment currency does not match the confirmed payment")
    advances=_ensure_system_account(db,tenant_id,"2205","Customer order advances",AccountType.LIABILITY,currency)
    revenue=_ensure_system_account(db,tenant_id,"4100","Sales and marketplace commission revenue",AccountType.REVENUE,currency)
    lines=[JournalLine(tenant_id=tenant_id,account_id=advances.id,debit=amount,credit=0,memo=f"Release customer advance for order {order_id}")]
    if revenue_minor: lines.append(JournalLine(tenant_id=tenant_id,account_id=revenue.id,debit=0,credit=revenue_minor,memo="Recognized sales and marketplace commission"))
    for store_id,net in sorted(payable_by_store.items()):
        if not net: continue
        account=_ensure_system_account(db,tenant_id,f"21S{store_id}",f"Marketplace seller payable - store {store_id}",AccountType.LIABILITY,currency)
        lines.append(JournalLine(tenant_id=tenant_id,account_id=account.id,debit=0,credit=net,memo=f"Seller settlement payable - store {store_id}"))
    digest=hashlib.sha256(event_id.encode()).hexdigest()[:24].upper()
    db.add(JournalEntry(tenant_id=tenant_id,reference=f"FUL-{digest}",source="ORDER_FULFILLMENT",source_id=event_id,
        description=f"Recognize fulfilled order {order_id}",currency=currency,actor_subject="system:parts-integration",lines=lines))



def _post_refund(db:Session,tenant_id:uuid.UUID,event_id:str,payload:dict):
    _assert_posting_period_open(db, tenant_id)
    data=payload.get("data") or {}
    if not isinstance(data,dict): raise ValueError("Refund data must be an object")
    order_id=data.get("order_id")
    if isinstance(order_id,bool) or not isinstance(order_id,int) or order_id<=0: raise ValueError("A valid order_id is required")
    payment_event_id=str(data.get("payment_event_id","")).strip()
    refund_reference=str(data.get("refund_reference","")).strip()
    if not payment_event_id or not refund_reference: raise ValueError("Payment event and external refund reference are required")
    payment_event=db.scalar(select(IntegrationEvent).where(
        IntegrationEvent.tenant_id==tenant_id,IntegrationEvent.event_id==payment_event_id,
        IntegrationEvent.event_type=="commerce.payment.confirmed",IntegrationEvent.status=="POSTED").with_for_update())
    payment_journal=db.scalar(select(JournalEntry).where(
        JournalEntry.tenant_id==tenant_id,JournalEntry.source=="PARTS_PAYMENT",
        JournalEntry.source_id==payment_event_id,JournalEntry.status==JournalStatus.POSTED))
    if not payment_event or not payment_journal: raise ValueError("Original verified payment is not posted")
    payment_data=(payment_event.payload or {}).get("data") or {}
    if payment_data.get("order_id")!=order_id: raise ValueError("Refund payment belongs to a different order")
    fulfillment_events=db.scalars(select(IntegrationEvent).where(
        IntegrationEvent.tenant_id==tenant_id,
        IntegrationEvent.event_type=="commerce.order.fulfilled",
        IntegrationEvent.status=="POSTED")).all()
    if any(((row.payload or {}).get("data") or {}).get("order_id")==order_id for row in fulfillment_events):
        raise ValueError("Delivered/fulfilled order refunds require seller and revenue reversal review")
    amount=_minor(data,"amount_minor")
    paid_amount=payment_data.get("amount_minor")
    if isinstance(paid_amount,bool) or not isinstance(paid_amount,int) or paid_amount<=0: raise ValueError("Original payment amount is invalid")
    currency=str(data.get("currency","IRR")).upper()
    if currency!=payment_journal.currency or currency!=str(payment_data.get("currency","IRR")).upper():
        raise ValueError("Refund currency does not match the original payment")
    prior=db.scalars(select(IntegrationEvent).where(
        IntegrationEvent.tenant_id==tenant_id,
        IntegrationEvent.event_type=="commerce.payment.refunded",
        IntegrationEvent.status=="POSTED")).all()
    already_refunded=0
    for prior_event in prior:
        prior_data=(prior_event.payload or {}).get("data") or {}
        if prior_data.get("payment_event_id")==payment_event_id:
            already_refunded+=int(prior_data.get("amount_minor") or 0)
    if amount<=0 or already_refunded+amount>paid_amount:
        raise ValueError("Refund amount must be positive and cumulative refunds cannot exceed the confirmed payment")
    clearing=_ensure_system_account(db,tenant_id,"1105","Gateway clearing",AccountType.ASSET,currency)
    advances=_ensure_system_account(db,tenant_id,"2205","Customer order advances",AccountType.LIABILITY,currency)
    digest=hashlib.sha256(event_id.encode()).hexdigest()[:24].upper()
    db.add(JournalEntry(tenant_id=tenant_id,reference=f"REF-{digest}",source="PARTS_REFUND",source_id=event_id,
        description=f"Verified external refund for order {order_id}; reference={refund_reference}",
        currency=currency,actor_subject="system:parts-integration",lines=[
            JournalLine(tenant_id=tenant_id,account_id=advances.id,debit=amount,credit=0,memo="Reverse unfulfilled customer advance"),
            JournalLine(tenant_id=tenant_id,account_id=clearing.id,debit=0,credit=amount,memo="Verified refund paid through gateway"),
        ]))


def _post_confirmed_payment(db:Session, tenant_id:uuid.UUID, event_id:str, payload:dict):
    _assert_posting_period_open(db, tenant_id)
    data=payload.get("data") or {}
    if not isinstance(data,dict):
        raise ValueError("Payment event data must be an object")
    order_id=data.get("order_id")
    if isinstance(order_id,bool) or not isinstance(order_id,int) or order_id<=0:
        raise ValueError("Payment order_id must be a positive integer")
    transaction_id=data.get("payment_transaction_id")
    if isinstance(transaction_id,bool) or not isinstance(transaction_id,(str,int)) or not str(transaction_id).strip():
        raise ValueError("Payment transaction reference is required")
    amount=data.get("amount_minor")
    if isinstance(amount,bool) or not isinstance(amount,int) or amount<=0:
        raise ValueError("Payment amount_minor must be a positive integer")
    currency=str(data.get("currency","IRR")).upper()
    if len(currency)!=3 or not currency.isalpha():
        raise ValueError("Payment currency must be a three-letter code")
    gateway=str(data.get("gateway","zarinpal")).strip().lower()[:40]
    if not gateway:
        raise ValueError("Payment gateway is required")
    transaction_id=str(transaction_id).strip()
    prior_transaction=db.scalar(select(PartsPaymentReference).where(
        PartsPaymentReference.tenant_id==tenant_id,
        PartsPaymentReference.gateway==gateway,
        PartsPaymentReference.transaction_id==transaction_id))
    if prior_transaction:
        raise ValueError("Provider transaction reference was already recorded under another event")
    db.add(PartsPaymentReference(
        tenant_id=tenant_id,gateway=gateway,transaction_id=transaction_id,
        event_id=event_id,order_id=order_id,amount_minor=amount,currency=currency))
    db.flush()
    clearing=_ensure_system_account(db,tenant_id,"1105",f"Gateway clearing - {gateway}",AccountType.ASSET,currency)
    advances=_ensure_system_account(db,tenant_id,"2205","Customer order advances",AccountType.LIABILITY,currency)
    digest=hashlib.sha256(event_id.encode()).hexdigest()[:24].upper()
    entry=JournalEntry(
        tenant_id=tenant_id,
        reference=f"PAY-{digest}",
        source="PARTS_PAYMENT",
        source_id=event_id,
        description=f"Confirmed customer payment; order={data.get('order_id','unknown')}; payment={data.get('payment_transaction_id','unknown')}",
        currency=currency,
        actor_subject="system:parts-integration",
    )
    entry.lines=[
        JournalLine(tenant_id=tenant_id,account_id=clearing.id,debit=amount,credit=0,memo="Verified gateway receipt"),
        JournalLine(tenant_id=tenant_id,account_id=advances.id,debit=0,credit=amount,memo="Customer advance pending fulfillment"),
    ]
    db.add(entry)
    return entry


@app.post("/internal/v1/integrations/parts/orders/invoices", status_code=201)
def create_parts_order_invoice(payload: PartsOrderInvoiceInput,
                                x_tenant_id: str = Header(...),
                                x_erp_service_token: str = Header(default="")):
    """Create an idempotent DRAFT invoice from a sanitized Parts order; never post cash or settlement."""
    if not SERVICE_TOKEN or not hmac.compare_digest(x_erp_service_token, SERVICE_TOKEN):
        raise HTTPException(401, "ERP service authentication required")
    try:
        header_tenant = uuid.UUID(x_tenant_id)
    except ValueError:
        raise HTTPException(400, "Invalid tenant header")
    if header_tenant != payload.tenant_id:
        raise HTTPException(403, "Payload tenant does not match authenticated tenant")
    currency = payload.currency.upper()
    if len(currency) != 3 or not currency.isalpha():
        raise HTTPException(422, "Invoice currency must be a three-letter code")
    with SessionLocal.begin() as db:
        partner = db.scalar(select(BusinessPartner).where(
            BusinessPartner.tenant_id == payload.tenant_id,
            BusinessPartner.source_system == "parts",
            BusinessPartner.external_id == payload.customer_external_id,
            BusinessPartner.partner_type == "customer",
            BusinessPartner.active.is_(True),
        ))
        if not partner:
            raise HTTPException(409, "Active mapped Parts customer is required before invoicing")
        existing = db.scalar(select(CustomerInvoice).where(
            CustomerInvoice.tenant_id == payload.tenant_id,
            CustomerInvoice.idempotency_key == payload.idempotency_key,
        ).with_for_update())
        if existing:
            if (existing.source_reference != f"parts-order:{payload.order_external_id}"
                    or existing.customer_id != str(partner.id)):
                raise HTTPException(409, "Idempotency key is already bound to another source order/customer")
            if existing.amount_minor != payload.amount_minor or existing.currency != currency:
                raise HTTPException(409, "Source order amount or currency changed after invoice creation")
            return {"id": existing.id, "status": existing.status, "duplicate": True,
                    "source_reference": existing.source_reference}
        receivable = db.scalar(select(LedgerAccount).where(
            LedgerAccount.tenant_id == payload.tenant_id,
            LedgerAccount.code == payload.receivable_account_code.strip(),
            LedgerAccount.active.is_(True),
        ))
        revenue = db.scalar(select(LedgerAccount).where(
            LedgerAccount.tenant_id == payload.tenant_id,
            LedgerAccount.code == payload.revenue_account_code.strip(),
            LedgerAccount.active.is_(True),
        ))
        if not receivable or receivable.account_type != AccountType.ASSET or receivable.currency != currency:
            raise HTTPException(422, "Configured accounts receivable account is invalid for this tenant/currency")
        if not revenue or revenue.account_type != AccountType.REVENUE or revenue.currency != currency:
            raise HTTPException(422, "Configured revenue account is invalid for this tenant/currency")
        row = CustomerInvoice(
            tenant_id=payload.tenant_id, customer_id=str(partner.id),
            invoice_number=payload.invoice_number.strip(),
            source_reference=f"parts-order:{payload.order_external_id}",
            invoice_date=datetime.combine(payload.invoice_date, datetime_time.min, tzinfo=timezone.utc),
            amount_minor=payload.amount_minor, currency=currency,
            receivable_account_code=receivable.code, revenue_account_code=revenue.code,
            idempotency_key=payload.idempotency_key,
        )
        db.add(row)
        try:
            db.flush()
        except IntegrityError:
            raise HTTPException(409, "Parts order invoice number or idempotency key already exists")
        return {"id": row.id, "status": row.status, "duplicate": False,
                "source_reference": row.source_reference}


@app.post("/internal/v1/integrations/parts/partners", status_code=201)
def import_parts_business_partner(payload: PartsBusinessPartnerInput,
                                  x_tenant_id: str = Header(...),
                                  x_erp_service_token: str = Header(default="")):
    if not SERVICE_TOKEN or not hmac.compare_digest(x_erp_service_token, SERVICE_TOKEN):
        raise HTTPException(401, "ERP service authentication required")
    try:
        header_tenant = uuid.UUID(x_tenant_id)
    except ValueError:
        raise HTTPException(400, "Invalid tenant header")
    if header_tenant != payload.tenant_id:
        raise HTTPException(403, "Payload tenant does not match authenticated tenant")
    with SessionLocal.begin() as db:
        row = db.scalar(select(BusinessPartner).where(
            BusinessPartner.tenant_id == payload.tenant_id,
            BusinessPartner.source_system == "parts",
            BusinessPartner.external_id == payload.external_id,
        ).with_for_update())
        created = row is None
        if row and row.partner_type != payload.partner_type:
            raise HTTPException(409, "Parts external ID is already registered as a different partner type")
        if row is None:
            row = BusinessPartner(
                tenant_id=payload.tenant_id, source_system="parts",
                external_id=payload.external_id, partner_type=payload.partner_type,
                name=payload.name.strip(), company_name=payload.company_name,
                phone=payload.phone, email=payload.email, city=payload.city,
                address=payload.address, postal_code=payload.postal_code, active=payload.active,
            )
            db.add(row)
        else:
            row.name = payload.name.strip()
            row.company_name = payload.company_name
            row.phone = payload.phone
            row.email = payload.email
            row.city = payload.city
            row.address = payload.address
            row.postal_code = payload.postal_code
            row.active = payload.active
        db.flush()
        return {"partner_id": str(row.id), "external_id": row.external_id,
                "partner_type": row.partner_type, "active": row.active, "created": created}



@app.post("/internal/v1/integrations/parts/events",status_code=202)
async def ingest_parts_event(
    request:Request,
    x_statour_timestamp:str=Header(...),
    x_statour_signature:str=Header(...),
    db:Session=Depends(db_session),
):
    if len(PARTS_INTEGRATION_SECRET)<32:
        raise HTTPException(503,"Parts integration secret is not configured")
    raw=await request.body()
    if len(raw)>1_000_000: raise HTTPException(413,"Event payload too large")
    try: timestamp=int(x_statour_timestamp)
    except ValueError: raise HTTPException(401,"Invalid event timestamp")
    if abs(int(time.time())-timestamp)>300: raise HTTPException(401,"Expired integration request")
    expected=hmac.new(PARTS_INTEGRATION_SECRET.encode(),x_statour_timestamp.encode()+b"."+raw,hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected,x_statour_signature): raise HTTPException(401,"Invalid integration signature")
    try: payload=json.loads(raw)
    except Exception: raise HTTPException(400,"Invalid event JSON")
    if not isinstance(payload,dict): raise HTTPException(422,"Event must be a JSON object")
    event_id=str(payload.get("event_id","")).strip()
    event_type=str(payload.get("event_type","")).strip()
    try: tenant_id=uuid.UUID(str(payload.get("tenant_id","")))
    except (ValueError,TypeError,AttributeError): raise HTTPException(422,"A valid tenant_id is required")
    if not event_id or not event_type or len(event_id)>140 or len(event_type)>100:
        raise HTTPException(422,"event_id and event_type are required")
    existing=db.scalar(select(IntegrationEvent).where(IntegrationEvent.tenant_id==tenant_id,IntegrationEvent.event_id==event_id))
    if existing: return {"accepted":True,"duplicate":True,"event_id":event_id,"status":existing.status}
    event=IntegrationEvent(tenant_id=tenant_id,event_id=event_id,event_type=event_type,payload=payload,status="RECEIVED")
    db.add(event)
    try:
        if event_type=="commerce.payment.confirmed":
            _post_confirmed_payment(db,tenant_id,event_id,payload)
            event.status="POSTED"
        elif event_type=="commerce.order.fulfilled":
            _post_fulfilled_order(db,tenant_id,event_id,payload)
            event.status="POSTED"
        elif event_type=="commerce.payment.refunded":
            _post_refund(db,tenant_id,event_id,payload)
            event.status="POSTED"
        else:
            event.status="NEEDS_REVIEW"
        db.commit()
    except ValueError as exc:
        db.rollback()
        # Preserve the authenticated event for manual review; never silently drop it.
        event=IntegrationEvent(tenant_id=tenant_id,event_id=event_id,event_type=event_type,payload=payload,status="NEEDS_REVIEW")
        db.add(event)
        try: db.commit()
        except IntegrityError: db.rollback()
        return {"accepted":True,"duplicate":False,"event_id":event_id,"status":"NEEDS_REVIEW","reason":str(exc)}
    except IntegrityError:
        db.rollback()
        existing=db.scalar(select(IntegrationEvent).where(IntegrationEvent.tenant_id==tenant_id,IntegrationEvent.event_id==event_id))
        if existing: return {"accepted":True,"duplicate":True,"event_id":event_id,"status":existing.status}
        raise HTTPException(409,"Finance event could not be committed")
    return {"accepted":True,"duplicate":False,"event_id":event_id,"status":event.status}


@app.get("/health")
def health():
    with engine.connect() as c: c.exec_driver_sql("SELECT 1")
    return {"status":"ok","service":"erp-finance","database":"ok"}

@app.get("/api/v1/meta")
def metadata(ctx=Depends(tenant_context)):
    return {"service":"erp-finance","module":"finance","tenant_id":str(ctx["tenant_id"])}

@app.get("/api/v1/fiscal-periods")
def list_fiscal_periods(ctx=Depends(tenant_context), db: Session = Depends(db_session)):
    rows = db.scalars(
        select(FiscalPeriod)
        .where(FiscalPeriod.tenant_id == ctx["tenant_id"])
        .order_by(FiscalPeriod.starts_on.desc(), FiscalPeriod.id.desc())
    ).all()
    return [_fiscal_period_dict(row) for row in rows]


@app.post("/api/v1/fiscal-periods", status_code=201)
def create_fiscal_period(payload: FiscalPeriodIn, ctx=Depends(can_admin), db: Session = Depends(db_session)):
    if payload.starts_on > payload.ends_on:
        raise HTTPException(422, "Fiscal period start date must not be after its end date.")
    overlap = db.scalar(
        select(FiscalPeriod).where(
            FiscalPeriod.tenant_id == ctx["tenant_id"],
            FiscalPeriod.starts_on <= payload.ends_on,
            FiscalPeriod.ends_on >= payload.starts_on,
        )
    )
    if overlap:
        raise HTTPException(409, f"Fiscal period overlaps existing period {overlap.period_key}.")
    row = FiscalPeriod(
        tenant_id=ctx["tenant_id"],
        period_key=payload.period_key.strip(),
        starts_on=payload.starts_on,
        ends_on=payload.ends_on,
        status="OPEN",
    )
    db.add(row)
    try:
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Fiscal period key already exists for this tenant.")
    return _fiscal_period_dict(row)


@app.post("/api/v1/fiscal-periods/{period_id}/close")
def close_fiscal_period(period_id: int, payload: FiscalPeriodActionIn, ctx=Depends(can_admin), db: Session = Depends(db_session)):
    row = db.scalar(
        select(FiscalPeriod)
        .where(FiscalPeriod.id == period_id, FiscalPeriod.tenant_id == ctx["tenant_id"])
        .with_for_update()
    )
    if not row:
        raise HTTPException(404, "Fiscal period not found.")
    if row.status != "OPEN":
        raise HTTPException(409, "Fiscal period is already closed.")
    start_at = datetime.combine(row.starts_on, datetime_time.min, tzinfo=timezone.utc)
    end_at = datetime.combine(row.ends_on + timedelta(days=1), datetime_time.min, tzinfo=timezone.utc)
    journal_count = db.scalar(
        select(func.count()).select_from(JournalEntry).where(
            JournalEntry.tenant_id == ctx["tenant_id"],
            JournalEntry.created_at >= start_at,
            JournalEntry.created_at < end_at,
        )
    ) or 0
    debit_total = db.scalar(
        select(func.coalesce(func.sum(JournalLine.debit), 0))
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .where(
            JournalLine.tenant_id == ctx["tenant_id"],
            JournalEntry.tenant_id == ctx["tenant_id"],
            JournalEntry.created_at >= start_at,
            JournalEntry.created_at < end_at,
        )
    ) or 0
    credit_total = db.scalar(
        select(func.coalesce(func.sum(JournalLine.credit), 0))
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .where(
            JournalLine.tenant_id == ctx["tenant_id"],
            JournalEntry.tenant_id == ctx["tenant_id"],
            JournalEntry.created_at >= start_at,
            JournalEntry.created_at < end_at,
        )
    ) or 0
    if int(debit_total) != int(credit_total):
        raise HTTPException(409, "Fiscal period cannot close because its journal totals are not balanced.")
    row.status = "CLOSED"
    row.closed_at = datetime.now(timezone.utc)
    row.closed_by = ctx["subject"]
    row.close_reason = payload.reason.strip()
    row.closed_journal_count = int(journal_count)
    row.closed_debit_total = int(debit_total)
    row.closed_credit_total = int(credit_total)
    db.add(FiscalPeriodEvent(
        tenant_id=ctx["tenant_id"],
        fiscal_period_id=row.id,
        action="CLOSED",
        actor_subject=ctx["subject"],
        reason=payload.reason.strip(),
        journal_count=int(journal_count),
        debit_total=int(debit_total),
        credit_total=int(credit_total),
    ))
    db.commit()
    db.refresh(row)
    return _fiscal_period_dict(row)


@app.post("/api/v1/fiscal-periods/{period_id}/reopen")
def reopen_fiscal_period(period_id: int, payload: FiscalPeriodActionIn, ctx=Depends(can_admin), db: Session = Depends(db_session)):
    row = db.scalar(
        select(FiscalPeriod)
        .where(FiscalPeriod.id == period_id, FiscalPeriod.tenant_id == ctx["tenant_id"])
        .with_for_update()
    )
    if not row:
        raise HTTPException(404, "Fiscal period not found.")
    if row.status != "CLOSED":
        raise HTTPException(409, "Only a closed fiscal period can be reopened.")
    row.status = "OPEN"
    row.reopened_at = datetime.now(timezone.utc)
    row.reopened_by = ctx["subject"]
    row.reopen_reason = payload.reason.strip()
    db.add(FiscalPeriodEvent(
        tenant_id=ctx["tenant_id"],
        fiscal_period_id=row.id,
        action="REOPENED",
        actor_subject=ctx["subject"],
        reason=payload.reason.strip(),
        journal_count=row.closed_journal_count,
        debit_total=row.closed_debit_total,
        credit_total=row.closed_credit_total,
    ))
    db.commit()
    db.refresh(row)
    return _fiscal_period_dict(row)


@app.get("/api/v1/fiscal-periods/{period_id}/events")
def list_fiscal_period_events(period_id: int, ctx=Depends(tenant_context), db: Session = Depends(db_session)):
    period = db.scalar(select(FiscalPeriod.id).where(
        FiscalPeriod.id == period_id,
        FiscalPeriod.tenant_id == ctx["tenant_id"],
    ))
    if not period:
        raise HTTPException(404, "Fiscal period not found.")
    rows = db.scalars(
        select(FiscalPeriodEvent)
        .where(
            FiscalPeriodEvent.tenant_id == ctx["tenant_id"],
            FiscalPeriodEvent.fiscal_period_id == period_id,
        )
        .order_by(FiscalPeriodEvent.occurred_at.asc(), FiscalPeriodEvent.id.asc())
    ).all()
    return [{
        "id": row.id,
        "action": row.action,
        "actor_subject": row.actor_subject,
        "reason": row.reason,
        "journal_count": row.journal_count,
        "debit_total": row.debit_total,
        "credit_total": row.credit_total,
        "occurred_at": row.occurred_at.isoformat(),
    } for row in rows]


@app.get("/api/v1/accounts")
def list_accounts(ctx=Depends(tenant_context),db:Session=Depends(db_session)):
    rows=db.scalars(select(LedgerAccount).where(LedgerAccount.tenant_id==ctx["tenant_id"]).order_by(LedgerAccount.code)).all()
    totals=db.execute(select(JournalLine.account_id,func.coalesce(func.sum(JournalLine.debit-JournalLine.credit),0)).join(JournalEntry,JournalEntry.id==JournalLine.entry_id).where(JournalLine.tenant_id==ctx["tenant_id"],JournalEntry.tenant_id==ctx["tenant_id"],JournalEntry.status==JournalStatus.POSTED).group_by(JournalLine.account_id)).all()
    balances={k:int(v) for k,v in totals}
    return [{"id":x.id,"code":x.code,"name":x.name,"account_type":x.account_type.value,"currency":x.currency,"active":x.active,"balance_minor":balances.get(x.id,0)} for x in rows]

@app.post("/api/v1/accounts",status_code=201)
def create_account(payload:AccountIn,ctx=Depends(can_write),db:Session=Depends(db_session)):
    row=LedgerAccount(tenant_id=ctx["tenant_id"],code=payload.code.strip(),name=payload.name.strip(),account_type=AccountType(payload.account_type),currency=payload.currency.upper())
    db.add(row)
    try: db.commit(); db.refresh(row)
    except IntegrityError: db.rollback(); raise HTTPException(409,"Account code already exists in this tenant")
    return {"id":row.id,"code":row.code,"name":row.name,"account_type":row.account_type.value}

@app.get("/api/v1/journal-entries")
def list_journals(ctx=Depends(tenant_context),db:Session=Depends(db_session),limit:int=100):
    limit=max(1,min(limit,250))
    rows=db.scalars(select(JournalEntry).where(JournalEntry.tenant_id==ctx["tenant_id"]).order_by(JournalEntry.id.desc()).limit(limit)).all()
    return [{"id":x.id,"reference":x.reference,"source":x.source,"source_id":x.source_id,"description":x.description,"currency":x.currency,"status":x.status.value,"reversal_of_id":x.reversal_of_id,"created_at":x.created_at.isoformat(),"lines":[{"id":l.id,"account_id":l.account_id,"debit":l.debit,"credit":l.credit,"memo":l.memo} for l in x.lines]} for x in rows]

@app.post("/api/v1/journal-entries",status_code=201)
def post_journal(payload:JournalIn,ctx=Depends(can_write),db:Session=Depends(db_session)):
    _assert_posting_period_open(db, ctx["tenant_id"])
    debit=sum(x.debit for x in payload.lines); credit=sum(x.credit for x in payload.lines)
    if debit<=0 or debit!=credit: raise HTTPException(422,"Journal must balance: total debit must equal total credit")
    for line in payload.lines:
        if (line.debit>0)==(line.credit>0): raise HTTPException(422,"Each line must have exactly one positive debit or credit")
    ids={x.account_id for x in payload.lines}
    accounts=db.scalars(select(LedgerAccount).where(LedgerAccount.tenant_id==ctx["tenant_id"],LedgerAccount.id.in_(ids),LedgerAccount.active.is_(True))).all()
    by_id={x.id:x for x in accounts}
    if len(by_id)!=len(ids): raise HTTPException(422,"One or more accounts are inactive or outside this tenant")
    if any(x.currency!=payload.currency.upper() for x in accounts): raise HTTPException(422,"Journal currency must match every account currency")
    row=JournalEntry(tenant_id=ctx["tenant_id"],reference=payload.reference,source=payload.source,source_id=payload.source_id,description=payload.description,currency=payload.currency.upper(),actor_subject=ctx["subject"])
    row.lines=[JournalLine(tenant_id=ctx["tenant_id"],account_id=x.account_id,debit=x.debit,credit=x.credit,memo=x.memo) for x in payload.lines]
    db.add(row)
    try: db.commit(); db.refresh(row)
    except IntegrityError: db.rollback(); raise HTTPException(409,"Duplicate journal reference or source event")
    return {"id":row.id,"reference":row.reference,"status":row.status.value,"total_debit":debit,"total_credit":credit}

@app.post("/api/v1/journal-entries/{entry_id}/reverse",status_code=201)
def reverse_journal(entry_id:int,ctx=Depends(can_write),db:Session=Depends(db_session)):
    original=db.scalar(select(JournalEntry).where(JournalEntry.id==entry_id,JournalEntry.tenant_id==ctx["tenant_id"]).with_for_update())
    if not original: raise HTTPException(404,"Journal entry not found")
    if original.status!=JournalStatus.POSTED: raise HTTPException(409,"Only posted journals can be reversed")
    _assert_posting_period_open(db, ctx["tenant_id"])
    reversal=JournalEntry(
        tenant_id=ctx["tenant_id"],
        reference=f"REV-{original.reference}",
        source="REVERSAL",
        source_id=str(original.id),
        description=f"Reversal of {original.reference}",
        currency=original.currency,
        reversal_of_id=original.id,
        actor_subject=ctx["subject"],
    )
    reversal.lines=[JournalLine(tenant_id=ctx["tenant_id"],account_id=line.account_id,debit=line.credit,credit=line.debit,memo=("Reversal: "+line.memo)[:250]) for line in original.lines]
    original.status=JournalStatus.REVERSED
    db.add(reversal)
    try: db.commit(); db.refresh(reversal)
    except IntegrityError: db.rollback(); raise HTTPException(409,"Journal already reversed or reversal reference conflicts")
    return {"id":reversal.id,"reference":reversal.reference,"reversal_of_id":original.id,"status":reversal.status.value}


def validate_business_partner_reference(db: Session, tenant_id: uuid.UUID, partner_id: str,
                                       expected_type: str | None = None):
    """Validate UUID-backed partner references while preserving legacy external IDs."""
    try:
        partner_uuid = uuid.UUID(str(partner_id))
    except (ValueError, TypeError, AttributeError):
        return None
    partner = db.scalar(select(BusinessPartner).where(
        BusinessPartner.id == partner_uuid,
        BusinessPartner.tenant_id == tenant_id,
    ))
    if not partner or not partner.active:
        raise HTTPException(422, "Business partner is not active in this tenant")
    if expected_type and partner.partner_type != expected_type:
        raise HTTPException(422, f"Business partner must be a {expected_type}")
    return partner


@app.get("/api/v1/business-partners")
def list_business_partners(ctx=Depends(tenant_context)):
    with SessionLocal() as db:
        rows = db.scalars(select(BusinessPartner).where(
            BusinessPartner.tenant_id == ctx["tenant_id"]
        ).order_by(BusinessPartner.partner_type, BusinessPartner.name)).all()
        return [{
            "id": str(row.id), "external_id": row.external_id,
            "source_system": row.source_system, "partner_type": row.partner_type,
            "name": row.name, "company_name": row.company_name, "phone": row.phone,
            "email": row.email, "city": row.city, "address": row.address,
            "postal_code": row.postal_code, "active": row.active,
        } for row in rows]


@app.post("/api/v1/contracts",status_code=201)
def create_contract(payload:ContractIn,ctx=Depends(can_write),db:Session=Depends(db_session)):
    validate_business_partner_reference(db, ctx["tenant_id"], payload.partner_id)
    row=PartnerContract(tenant_id=ctx["tenant_id"],partner_id=payload.partner_id,name=payload.name,model=payload.model,commission_bps=payload.commission_bps,fixed_fee_minor=payload.fixed_fee_minor)
    db.add(row); db.commit(); db.refresh(row)
    return {"id":row.id,"partner_id":row.partner_id,"model":row.model,"commission_bps":row.commission_bps}

@app.get("/api/v1/contracts")
def list_contracts(ctx=Depends(tenant_context),db:Session=Depends(db_session)):
    rows=db.scalars(select(PartnerContract).where(PartnerContract.tenant_id==ctx["tenant_id"]).order_by(PartnerContract.id.desc())).all()
    return [{"id":x.id,"partner_id":x.partner_id,"name":x.name,"model":x.model,"commission_bps":x.commission_bps,"fixed_fee_minor":x.fixed_fee_minor,"active":x.active} for x in rows]

@app.post("/api/v1/settlements",status_code=201)
def create_settlement(payload:SettlementIn,ctx=Depends(can_write),db:Session=Depends(db_session)):
    old=db.scalar(select(Settlement).where(Settlement.tenant_id==ctx["tenant_id"],Settlement.idempotency_key==payload.idempotency_key))
    if old: return {"id":old.id,"status":old.status.value,"duplicate":True}
    validate_business_partner_reference(db, ctx["tenant_id"], payload.partner_id)
    row=Settlement(tenant_id=ctx["tenant_id"],partner_id=payload.partner_id,amount_minor=payload.amount_minor,currency=payload.currency.upper(),destination_ref=payload.destination_ref,idempotency_key=payload.idempotency_key)
    db.add(row)
    try: db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback(); old=db.scalar(select(Settlement).where(Settlement.tenant_id==ctx["tenant_id"],Settlement.idempotency_key==payload.idempotency_key))
        if old: return {"id":old.id,"status":old.status.value,"duplicate":True}
        raise HTTPException(409,"Settlement could not be created")
    return {"id":row.id,"status":row.status.value,"duplicate":False}

@app.get("/api/v1/settlements/available")
def list_available_settlements(ctx=Depends(tenant_context),db:Session=Depends(db_session)):
    accounts=db.scalars(select(LedgerAccount).where(
        LedgerAccount.tenant_id==ctx["tenant_id"], LedgerAccount.code.like("21S%"),
        LedgerAccount.account_type==AccountType.LIABILITY, LedgerAccount.active.is_(True),
    ).order_by(LedgerAccount.code)).all()
    result=[]
    for account in accounts:
        partner_id=account.code[3:]
        if not partner_id: continue
        balance=db.scalar(select(func.coalesce(func.sum(JournalLine.credit-JournalLine.debit),0)).join(
            JournalEntry,JournalEntry.id==JournalLine.entry_id
        ).where(JournalLine.tenant_id==ctx["tenant_id"],JournalLine.account_id==account.id,
            JournalEntry.tenant_id==ctx["tenant_id"],JournalEntry.status==JournalStatus.POSTED)) or 0
        reserved=db.scalar(select(func.coalesce(func.sum(Settlement.amount_minor),0)).where(
            Settlement.tenant_id==ctx["tenant_id"],Settlement.partner_id==partner_id,
            Settlement.currency==account.currency,Settlement.status==SettlementStatus.APPROVED)) or 0
        result.append({"partner_id":partner_id,"account_code":account.code,"currency":account.currency,
            "payable_minor":int(balance),"reserved_minor":int(reserved),
            "available_minor":max(0,int(balance)-int(reserved))})
    return result


@app.get("/api/v1/settlements")
def list_settlements(ctx=Depends(tenant_context),db:Session=Depends(db_session)):
    rows=db.scalars(select(Settlement).where(Settlement.tenant_id==ctx["tenant_id"]).order_by(Settlement.id.desc())).all()
    return [{"id":x.id,"partner_id":x.partner_id,"amount_minor":x.amount_minor,"currency":x.currency,"status":x.status.value,"destination_ref":x.destination_ref,"created_at":x.created_at.isoformat()} for x in rows]

@app.post("/api/v1/settlements/{settlement_id}/approve")
def approve_settlement(settlement_id:int,ctx=Depends(can_write),db:Session=Depends(db_session)):
    row=db.scalar(select(Settlement).where(Settlement.id==settlement_id,Settlement.tenant_id==ctx["tenant_id"]).with_for_update())
    if not row: raise HTTPException(404,"Settlement not found")
    if row.status==SettlementStatus.APPROVED: return {"id":row.id,"status":row.status.value,"duplicate":True}
    if row.status!=SettlementStatus.PENDING: raise HTTPException(409,"Only pending settlements can be approved")
    partner_code=f"21S{row.partner_id}" if str(row.partner_id).isdigit() else ""
    payable=db.scalar(select(LedgerAccount).where(
        LedgerAccount.tenant_id==ctx["tenant_id"], LedgerAccount.code==partner_code,
        LedgerAccount.active.is_(True)).with_for_update()) if partner_code else None
    # Serialize all approvals/payments for this seller through the payable account row.
    # Locking only the settlement row is insufficient: two different pending settlements
    # could otherwise both observe the same unreserved balance and over-approve it.
    if not payable or payable.account_type!=AccountType.LIABILITY or payable.currency!=row.currency:
        raise HTTPException(409,"No matching seller payable account exists for this partner and currency")
    balance=db.scalar(select(func.coalesce(func.sum(JournalLine.credit-JournalLine.debit),0)).join(JournalEntry,JournalEntry.id==JournalLine.entry_id).where(
        JournalLine.tenant_id==ctx["tenant_id"],JournalLine.account_id==payable.id,
        JournalEntry.tenant_id==ctx["tenant_id"],JournalEntry.status==JournalStatus.POSTED,
    )) or 0
    reserved=db.scalar(select(func.coalesce(func.sum(Settlement.amount_minor),0)).where(
        Settlement.tenant_id==ctx["tenant_id"],Settlement.partner_id==row.partner_id,
        Settlement.currency==row.currency,Settlement.status==SettlementStatus.APPROVED,
    )) or 0
    if int(balance)-int(reserved)<row.amount_minor: raise HTTPException(409,"Insufficient unreserved seller payable balance")
    row.status=SettlementStatus.APPROVED
    db.commit()
    return {"id":row.id,"status":row.status.value,"duplicate":False}


@app.post("/api/v1/settlements/{settlement_id}/paid")
def mark_settlement_paid(settlement_id:int,bank_account_code:str,ctx=Depends(can_write),db:Session=Depends(db_session)):
    row=db.scalar(select(Settlement).where(Settlement.id==settlement_id,Settlement.tenant_id==ctx["tenant_id"]).with_for_update())
    if not row: raise HTTPException(404,"Settlement not found")
    if row.status==SettlementStatus.PAID: return {"id":row.id,"status":row.status.value,"duplicate":True}
    if row.status!=SettlementStatus.APPROVED: raise HTTPException(409,"Settlement must be approved before it can be marked paid")
    _assert_posting_period_open(db, ctx["tenant_id"])
    partner_code=f"21S{row.partner_id}" if str(row.partner_id).isdigit() else ""
    payable=db.scalar(select(LedgerAccount).where(
        LedgerAccount.tenant_id==ctx["tenant_id"], LedgerAccount.code==partner_code,
        LedgerAccount.active.is_(True)).with_for_update()) if partner_code else None
    bank=db.scalar(select(LedgerAccount).where(LedgerAccount.tenant_id==ctx["tenant_id"],LedgerAccount.code==bank_account_code.strip(),LedgerAccount.active.is_(True)))
    if not payable or payable.account_type!=AccountType.LIABILITY or payable.currency!=row.currency:
        raise HTTPException(409,"Seller payable account is unavailable")
    if not bank or bank.account_type!=AccountType.ASSET or bank.currency!=row.currency:
        raise HTTPException(409,"An active bank/cash asset account with matching currency is required")
    balance=db.scalar(select(func.coalesce(func.sum(JournalLine.credit-JournalLine.debit),0)).join(JournalEntry,JournalEntry.id==JournalLine.entry_id).where(
        JournalLine.tenant_id==ctx["tenant_id"],JournalLine.account_id==payable.id,
        JournalEntry.tenant_id==ctx["tenant_id"],JournalEntry.status==JournalStatus.POSTED,
    )) or 0
    if int(balance)<row.amount_minor: raise HTTPException(409,"Seller payable balance is insufficient")
    entry=JournalEntry(tenant_id=ctx["tenant_id"],reference=f"SET-{row.id}",source="SETTLEMENT_PAID",source_id=str(row.id),
        description=f"Seller settlement paid to {row.partner_id}; destination={row.destination_ref}",currency=row.currency,actor_subject=ctx["subject"],
        lines=[
            JournalLine(tenant_id=ctx["tenant_id"],account_id=payable.id,debit=row.amount_minor,credit=0,memo="Settle seller payable"),
            JournalLine(tenant_id=ctx["tenant_id"],account_id=bank.id,debit=0,credit=row.amount_minor,memo="Bank/cash disbursement recorded"),
        ])
    row.status=SettlementStatus.PAID
    db.add(entry)
    try: db.commit()
    except IntegrityError: db.rollback(); raise HTTPException(409,"Settlement payment journal already exists or could not be posted")
    return {"id":row.id,"status":row.status.value,"journal_reference":entry.reference,"duplicate":False}



@app.post("/api/v1/bank-reconciliation/import",status_code=201)
def import_bank_statement(payload:StatementImportIn,ctx=Depends(can_write),db:Session=Depends(db_session)):
    bank=db.scalar(select(LedgerAccount).where(
        LedgerAccount.tenant_id==ctx["tenant_id"],LedgerAccount.code==payload.bank_account_code.strip(),
        LedgerAccount.active.is_(True)))
    if not bank or bank.account_type!=AccountType.ASSET:
        raise HTTPException(422,"An active bank/cash asset account is required")
    imported=0; duplicates=0; seen={}
    for item in payload.lines:
        currency=item.currency.upper()
        if currency!=bank.currency: raise HTTPException(422,"Statement currency must match the bank account")
        if item.amount_minor==0: raise HTTPException(422,"Statement amount must be non-zero; use positive for inflow and negative for outflow")
        external_id=item.external_line_id.strip()
        if not external_id: raise HTTPException(422,"external_line_id cannot be blank")
        if external_id in seen:
            if seen[external_id]!=(item.amount_minor,currency,item.value_date): raise HTTPException(409,"Duplicate external ID has conflicting rows in this import")
            duplicates+=1
            continue
        seen[external_id]=(item.amount_minor,currency,item.value_date)
        line=db.scalar(select(BankStatementLine).where(
            BankStatementLine.tenant_id==ctx["tenant_id"],BankStatementLine.bank_account_id==bank.id,
            BankStatementLine.external_line_id==external_id))
        if line:
            duplicates+=1
            if line.amount_minor!=item.amount_minor or line.currency!=currency or line.value_date.date()!=item.value_date:
                raise HTTPException(409,"An existing external statement ID has conflicting data")
            continue
        db.add(BankStatementLine(tenant_id=ctx["tenant_id"],bank_account_id=bank.id,
            external_line_id=external_id,
            value_date=datetime.combine(item.value_date,datetime_time.min,tzinfo=timezone.utc),
            amount_minor=item.amount_minor,currency=currency,
            external_reference=item.external_reference.strip(),description=item.description.strip()))
        imported+=1
    try: db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"Statement import conflicts with an existing line; retry to inspect duplicates")
    return {"bank_account_code":bank.code,"imported":imported,"duplicates":duplicates}

@app.get("/api/v1/bank-reconciliation/lines")
def list_bank_statement_lines(status:str="UNMATCHED",bank_account_code:str|None=None,limit:int=100,
                              ctx=Depends(tenant_context),db:Session=Depends(db_session)):
    status=status.upper()
    if status not in {"UNMATCHED","MATCHED","ALL"}: raise HTTPException(422,"status must be UNMATCHED, MATCHED or ALL")
    query=select(BankStatementLine).where(BankStatementLine.tenant_id==ctx["tenant_id"])
    if status=="UNMATCHED": query=query.where(BankStatementLine.matched_journal_line_id.is_(None))
    elif status=="MATCHED": query=query.where(BankStatementLine.matched_journal_line_id.is_not(None))
    if bank_account_code:
        bank=db.scalar(select(LedgerAccount).where(LedgerAccount.tenant_id==ctx["tenant_id"],LedgerAccount.code==bank_account_code))
        if not bank: raise HTTPException(404,"Bank account not found")
        query=query.where(BankStatementLine.bank_account_id==bank.id)
    rows=db.scalars(query.order_by(BankStatementLine.value_date.desc(),BankStatementLine.id.desc()).limit(max(1,min(limit,500)))).all()
    return [{"id":x.id,"bank_account_id":x.bank_account_id,"external_line_id":x.external_line_id,
        "value_date":x.value_date.date().isoformat(),"amount_minor":x.amount_minor,"currency":x.currency,
        "external_reference":x.external_reference,"description":x.description,
        "status":"MATCHED" if x.matched_journal_line_id else "UNMATCHED",
        "matched_journal_line_id":x.matched_journal_line_id} for x in rows]

@app.post("/api/v1/bank-reconciliation/lines/{statement_line_id}/match")
def match_bank_statement_line(statement_line_id:int,payload:ReconciliationMatchIn,
                              ctx=Depends(can_write),db:Session=Depends(db_session)):
    statement=db.scalar(select(BankStatementLine).where(
        BankStatementLine.id==statement_line_id,BankStatementLine.tenant_id==ctx["tenant_id"]).with_for_update())
    if not statement: raise HTTPException(404,"Statement line not found")
    if statement.matched_journal_line_id: raise HTTPException(409,"Statement line is already matched")
    journal_line=db.scalar(select(JournalLine).where(
        JournalLine.id==payload.journal_line_id,JournalLine.tenant_id==ctx["tenant_id"]))
    if not journal_line: raise HTTPException(404,"Journal line not found")
    entry=db.scalar(select(JournalEntry).where(
        JournalEntry.id==journal_line.entry_id,JournalEntry.tenant_id==ctx["tenant_id"]))
    if not entry or entry.status!=JournalStatus.POSTED:
        raise HTTPException(409,"Only lines in a currently POSTED journal can be reconciled")
    if journal_line.account_id!=statement.bank_account_id:
        raise HTTPException(422,"Journal line must use the same bank account")
    if entry.currency!=statement.currency:
        raise HTTPException(422,"Journal currency does not match statement currency")
    ledger_amount=int(journal_line.debit)-int(journal_line.credit)
    if ledger_amount!=statement.amount_minor:
        raise HTTPException(422,"Statement amount does not equal the journal line's signed bank movement")
    statement.matched_journal_line_id=journal_line.id
    try: db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"Journal line has already been matched to another statement line")
    return {"id":statement.id,"status":"MATCHED","journal_line_id":journal_line.id,"journal_reference":entry.reference}


@app.get("/api/v1/events")
def list_events(ctx=Depends(tenant_context),db:Session=Depends(db_session),limit:int=100,status:str|None=None):
    limit=max(1,min(limit,250))
    query=select(IntegrationEvent).where(IntegrationEvent.tenant_id==ctx["tenant_id"])
    if status:
        query=query.where(IntegrationEvent.status==status.upper())
    rows=db.scalars(query.order_by(IntegrationEvent.id.desc()).limit(limit)).all()
    return [{"id":x.id,"event_id":x.event_id,"event_type":x.event_type,"status":x.status,"received_at":x.received_at.isoformat(),"payload":x.payload} for x in rows]


@app.post("/api/v1/events",status_code=202)
def receive_event(payload:dict,ctx=Depends(can_write),db:Session=Depends(db_session)):
    event_id=str(payload.get("event_id","")).strip(); event_type=str(payload.get("event_type","")).strip()
    if not event_id or not event_type or len(event_id)>140 or len(event_type)>100: raise HTTPException(422,"event_id and event_type are required")
    existing=db.scalar(select(IntegrationEvent).where(IntegrationEvent.tenant_id==ctx["tenant_id"],IntegrationEvent.event_id==event_id))
    if existing: return {"accepted":True,"duplicate":True,"event_id":event_id}
    db.add(IntegrationEvent(tenant_id=ctx["tenant_id"],event_id=event_id,event_type=event_type,payload=payload))
    try: db.commit()
    except IntegrityError: db.rollback(); return {"accepted":True,"duplicate":True,"event_id":event_id}
    return {"accepted":True,"duplicate":False,"event_id":event_id}


@app.get("/api/v1/reports/trial-balance")
def trial_balance(ctx=Depends(tenant_context), db: Session = Depends(db_session)):
    tenant_id = ctx["tenant_id"]
    accounts = db.scalars(select(LedgerAccount).where(
        LedgerAccount.tenant_id == tenant_id).order_by(LedgerAccount.code)).all()
    aggregates = db.execute(
        select(JournalLine.account_id, func.coalesce(func.sum(JournalLine.debit), 0),
               func.coalesce(func.sum(JournalLine.credit), 0))
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .where(JournalLine.tenant_id == tenant_id, JournalEntry.tenant_id == tenant_id,
               JournalEntry.status == JournalStatus.POSTED)
        .group_by(JournalLine.account_id)
    ).all()
    totals = {account_id: (int(debit), int(credit)) for account_id, debit, credit in aggregates}
    rows = []
    by_currency = {}
    for account in accounts:
        debit, credit = totals.get(account.id, (0, 0))
        normal_debit = account.account_type in {AccountType.ASSET, AccountType.EXPENSE}
        row = {"account_id": account.id, "code": account.code, "name": account.name,
               "account_type": account.account_type.value, "currency": account.currency,
               "debit_total": debit, "credit_total": credit,
               "normal_balance_minor": debit - credit if normal_debit else credit - debit}
        rows.append(row)
        bucket = by_currency.setdefault(account.currency, {"debit_total": 0, "credit_total": 0})
        bucket["debit_total"] += debit
        bucket["credit_total"] += credit
    return {"accounts": rows, "totals_by_currency": [
        {"currency": currency, **values, "balanced": values["debit_total"] == values["credit_total"]}
        for currency, values in sorted(by_currency.items())
    ]}


@app.get("/api/v1/reports/income-statement")
def income_statement(start_date: date, end_date: date, ctx=Depends(tenant_context),
                     db: Session = Depends(db_session)):
    if end_date < start_date or (end_date - start_date).days > 3660:
        raise HTTPException(422, "Date range must be valid and no longer than ten years")
    start_at = datetime.combine(start_date, datetime_time.min, tzinfo=timezone.utc)
    end_at = datetime.combine(end_date + timedelta(days=1),
                              datetime_time.min, tzinfo=timezone.utc)
    aggregates = db.execute(
        select(JournalLine.account_id, func.coalesce(func.sum(JournalLine.debit), 0),
               func.coalesce(func.sum(JournalLine.credit), 0))
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .where(JournalLine.tenant_id == ctx["tenant_id"], JournalEntry.tenant_id == ctx["tenant_id"],
               JournalEntry.status == JournalStatus.POSTED,
               JournalEntry.created_at >= start_at, JournalEntry.created_at < end_at)
        .group_by(JournalLine.account_id)
    ).all()
    totals = {account_id: (int(debit), int(credit)) for account_id, debit, credit in aggregates}
    account_ids = list(totals)
    accounts = db.scalars(select(LedgerAccount).where(
        LedgerAccount.tenant_id == ctx["tenant_id"], LedgerAccount.id.in_(account_ids),
        LedgerAccount.account_type.in_([AccountType.REVENUE, AccountType.EXPENSE]))).all() if account_ids else []
    rows = []
    by_currency = {}
    for account in accounts:
        debit, credit = totals.get(account.id, (0, 0))
        amount = credit - debit if account.account_type == AccountType.REVENUE else debit - credit
        rows.append({"account_id": account.id, "code": account.code, "name": account.name,
                     "account_type": account.account_type.value, "currency": account.currency,
                     "activity_minor": amount})
        bucket = by_currency.setdefault(account.currency, {"revenue_minor": 0, "expense_minor": 0})
        bucket["revenue_minor" if account.account_type == AccountType.REVENUE else "expense_minor"] += amount
    return {"start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
            "accounts": rows, "totals_by_currency": [
                {"currency": currency, **values,
                 "net_income_minor": values["revenue_minor"] - values["expense_minor"]}
                for currency, values in sorted(by_currency.items())
            ]}



@app.get("/api/v1/reports/balance-sheet")
def balance_sheet(as_of: date, ctx=Depends(tenant_context), db: Session=Depends(db_session)):
    """Tenant-scoped balance sheet with current-period earnings included in equity."""
    cutoff = datetime.combine(as_of + timedelta(days=1), datetime_time.min, tzinfo=timezone.utc)
    aggregates = db.execute(
        select(JournalLine.account_id,
               func.coalesce(func.sum(JournalLine.debit), 0),
               func.coalesce(func.sum(JournalLine.credit), 0))
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .where(JournalLine.tenant_id == ctx["tenant_id"],
               JournalEntry.tenant_id == ctx["tenant_id"],
               JournalEntry.status == JournalStatus.POSTED,
               JournalEntry.created_at < cutoff)
        .group_by(JournalLine.account_id)
    ).all()
    totals = {int(account_id): (int(debit), int(credit))
              for account_id, debit, credit in aggregates}
    accounts = db.scalars(select(LedgerAccount).where(
        LedgerAccount.tenant_id == ctx["tenant_id"],
        LedgerAccount.account_type.in_([AccountType.ASSET, AccountType.LIABILITY, AccountType.EQUITY,
                                        AccountType.REVENUE, AccountType.EXPENSE]),
    ).order_by(LedgerAccount.code)).all()
    sections = {"assets": [], "liabilities": [], "equity": []}
    buckets = {}
    for account in accounts:
        debit, credit = totals.get(account.id, (0, 0))
        bucket = buckets.setdefault(account.currency, {"assets_minor": 0, "liabilities_minor": 0,
            "equity_minor": 0, "revenue_minor": 0, "expense_minor": 0})
        if account.account_type == AccountType.ASSET:
            amount = debit - credit
            bucket["assets_minor"] += amount
            section = "assets"
        elif account.account_type == AccountType.LIABILITY:
            amount = credit - debit
            bucket["liabilities_minor"] += amount
            section = "liabilities"
        elif account.account_type == AccountType.EQUITY:
            amount = credit - debit
            bucket["equity_minor"] += amount
            section = "equity"
        elif account.account_type == AccountType.REVENUE:
            bucket["revenue_minor"] += credit - debit
            continue
        else:
            bucket["expense_minor"] += debit - credit
            continue
        sections[section].append({"account_id": account.id, "code": account.code,
            "name": account.name, "currency": account.currency, "balance_minor": amount})
    totals_by_currency = []
    for currency, bucket in sorted(buckets.items()):
        earnings = bucket["revenue_minor"] - bucket["expense_minor"]
        bucket["equity_including_earnings_minor"] = bucket["equity_minor"] + earnings
        difference = bucket["assets_minor"] - bucket["liabilities_minor"] - bucket["equity_minor"] - earnings
        totals_by_currency.append({"currency": currency, **bucket, "current_earnings_minor": earnings,
                                   "difference_minor": difference, "balanced": difference == 0})
        if earnings:
            sections["equity"].append({"account_id": None, "code": "CURRENT_EARNINGS",
                "name": "سود و زیان انباشته تا تاریخ گزارش", "currency": currency,
                "balance_minor": earnings})
    return {"as_of": as_of.isoformat(), "sections": sections,
            "totals_by_currency": totals_by_currency}


@app.get("/api/v1/reports/general-ledger/{account_id}")
def general_ledger(account_id: int, start_date: date, end_date: date,
                   ctx=Depends(tenant_context), db: Session=Depends(db_session), limit: int=250):
    if end_date < start_date or (end_date - start_date).days > 3660:
        raise HTTPException(422, "Date range must be valid and no longer than ten years")
    limit = max(1, min(limit, 500))
    tenant_id = ctx["tenant_id"]
    account = db.scalar(select(LedgerAccount).where(
        LedgerAccount.id == account_id, LedgerAccount.tenant_id == tenant_id))
    if not account:
        raise HTTPException(404, "Ledger account not found")
    start_at = datetime.combine(start_date, datetime_time.min, tzinfo=timezone.utc)
    end_at = datetime.combine(end_date + timedelta(days=1), datetime_time.min, tzinfo=timezone.utc)
    base = select(JournalLine, JournalEntry).join(
        JournalEntry, JournalEntry.id == JournalLine.entry_id
    ).where(JournalLine.tenant_id == tenant_id, JournalEntry.tenant_id == tenant_id,
            JournalLine.account_id == account_id, JournalEntry.status == JournalStatus.POSTED)
    opening = db.execute(select(
        func.coalesce(func.sum(JournalLine.debit), 0),
        func.coalesce(func.sum(JournalLine.credit), 0)
    ).select_from(JournalLine).join(JournalEntry, JournalEntry.id == JournalLine.entry_id).where(
        JournalLine.tenant_id == tenant_id, JournalEntry.tenant_id == tenant_id,
        JournalLine.account_id == account_id, JournalEntry.status == JournalStatus.POSTED,
        JournalEntry.created_at < start_at)).one()
    opening_debit, opening_credit = int(opening[0]), int(opening[1])
    rows = db.execute(base.where(JournalEntry.created_at >= start_at,
        JournalEntry.created_at < end_at).order_by(JournalEntry.created_at, JournalEntry.id,
        JournalLine.id).limit(limit)).all()
    normal_debit = account.account_type in {AccountType.ASSET, AccountType.EXPENSE}
    running = opening_debit - opening_credit if normal_debit else opening_credit - opening_debit
    entries = []
    for line, journal in rows:
        running += line.debit - line.credit if normal_debit else line.credit - line.debit
        entries.append({"journal_entry_id": journal.id, "reference": journal.reference,
            "source": journal.source, "description": journal.description,
            "created_at": journal.created_at.isoformat(), "debit_minor": line.debit,
            "credit_minor": line.credit, "memo": line.memo, "running_balance_minor": running})
    return {"account": {"id": account.id, "code": account.code, "name": account.name,
            "account_type": account.account_type.value, "currency": account.currency},
            "start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
            "opening_balance_minor": opening_debit - opening_credit if normal_debit else opening_credit - opening_debit,
            "entries": entries, "closing_balance_minor": running, "limit": limit,
            "truncated": len(entries) == limit}


@app.post("/api/v1/vendor-bills", status_code=201)
def create_vendor_bill(payload: VendorBillIn, ctx=Depends(can_write), db: Session=Depends(db_session)):
    tenant_id=ctx["tenant_id"]
    existing=db.scalar(select(VendorBill).where(
        VendorBill.tenant_id==tenant_id, VendorBill.idempotency_key==payload.idempotency_key))
    if existing:
        return {"id":existing.id,"status":existing.status,"duplicate":True}
    validate_business_partner_reference(db, tenant_id, payload.supplier_id, "supplier")
    currency=payload.currency.upper()
    expense=db.scalar(select(LedgerAccount).where(
        LedgerAccount.tenant_id==tenant_id, LedgerAccount.code==payload.expense_account_code.strip(),
        LedgerAccount.active.is_(True)))
    payable=db.scalar(select(LedgerAccount).where(
        LedgerAccount.tenant_id==tenant_id, LedgerAccount.code==payload.payable_account_code.strip(),
        LedgerAccount.active.is_(True)))
    if not expense or expense.account_type not in {AccountType.EXPENSE,AccountType.ASSET} or expense.currency!=currency:
        raise HTTPException(422,"Expense or inventory asset account is invalid for this tenant/currency")
    if not payable or payable.account_type!=AccountType.LIABILITY or payable.currency!=currency:
        raise HTTPException(422,"Accounts payable must be an active liability account in the bill currency")
    row=VendorBill(tenant_id=tenant_id,supplier_id=payload.supplier_id.strip(),
        invoice_number=payload.invoice_number.strip(),source_reference=payload.source_reference.strip(),
        invoice_date=datetime.combine(payload.invoice_date,datetime_time.min,tzinfo=timezone.utc),
        due_date=datetime.combine(payload.due_date,datetime_time.min,tzinfo=timezone.utc) if payload.due_date else None,
        amount_minor=payload.amount_minor,currency=currency,
        expense_account_code=expense.code,payable_account_code=payable.code,
        idempotency_key=payload.idempotency_key)
    db.add(row)
    try:
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback()
        old=db.scalar(select(VendorBill).where(VendorBill.tenant_id==tenant_id,
            VendorBill.idempotency_key==payload.idempotency_key))
        if old: return {"id":old.id,"status":old.status,"duplicate":True}
        raise HTTPException(409,"Supplier invoice number already exists or bill could not be created")
    return {"id":row.id,"status":row.status,"duplicate":False}


@app.get("/api/v1/vendor-bills")
def list_vendor_bills(ctx=Depends(tenant_context),db:Session=Depends(db_session)):
    rows=db.scalars(select(VendorBill).where(VendorBill.tenant_id==ctx["tenant_id"]).order_by(VendorBill.id.desc()).limit(250)).all()
    return [{"id":x.id,"supplier_id":x.supplier_id,"invoice_number":x.invoice_number,
        "source_reference":x.source_reference,"invoice_date":x.invoice_date.date().isoformat(),
        "due_date":x.due_date.date().isoformat() if x.due_date else None,
        "amount_minor":x.amount_minor,"paid_minor":x.paid_minor,
        "outstanding_minor":x.amount_minor-x.paid_minor,"currency":x.currency,
        "status":x.status,"journal_entry_id":x.journal_entry_id} for x in rows]


@app.post("/api/v1/vendor-bills/{bill_id}/post", status_code=201)
def post_vendor_bill(bill_id:int,ctx=Depends(can_write),db:Session=Depends(db_session)):
    row=db.scalar(select(VendorBill).where(VendorBill.id==bill_id,
        VendorBill.tenant_id==ctx["tenant_id"]).with_for_update())
    if not row: raise HTTPException(404,"Supplier bill not found")
    if row.status in {"POSTED","PARTIALLY_PAID","PAID"}:
        return {"id":row.id,"status":row.status,"duplicate":True,"journal_entry_id":row.journal_entry_id}
    if row.status!="DRAFT": raise HTTPException(409,"Only draft supplier bills can be posted")
    _assert_posting_period_open(db, ctx["tenant_id"])
    expense=db.scalar(select(LedgerAccount).where(LedgerAccount.tenant_id==ctx["tenant_id"],
        LedgerAccount.code==row.expense_account_code,LedgerAccount.active.is_(True)))
    payable=db.scalar(select(LedgerAccount).where(LedgerAccount.tenant_id==ctx["tenant_id"],
        LedgerAccount.code==row.payable_account_code,LedgerAccount.active.is_(True)))
    if not expense or not payable or expense.currency!=row.currency or payable.currency!=row.currency:
        raise HTTPException(409,"Bill posting accounts are unavailable or have mismatched currency")
    if expense.account_type not in {AccountType.EXPENSE,AccountType.ASSET} or payable.account_type!=AccountType.LIABILITY:
        raise HTTPException(409,"Bill posting account types are invalid")
    entry=JournalEntry(tenant_id=ctx["tenant_id"],reference=f"VB-{row.id}",source="VENDOR_BILL",
        source_id=str(row.id),description=f"Supplier invoice {row.invoice_number} · {row.supplier_id}",
        currency=row.currency,actor_subject=ctx["subject"],lines=[
            JournalLine(tenant_id=ctx["tenant_id"],account_id=expense.id,debit=row.amount_minor,credit=0,memo="Supplier invoice expense / inventory"),
            JournalLine(tenant_id=ctx["tenant_id"],account_id=payable.id,debit=0,credit=row.amount_minor,memo="Accounts payable"),
        ])
    row.status="POSTED"; db.add(entry)
    try:
        db.flush(); row.journal_entry_id=entry.id; db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409,"Supplier bill journal already exists")
    return {"id":row.id,"status":row.status,"journal_entry_id":entry.id,"duplicate":False}


@app.post("/api/v1/vendor-bills/{bill_id}/payments", status_code=201)
def pay_vendor_bill(bill_id:int,payload:VendorBillPaymentIn,ctx=Depends(can_write),db:Session=Depends(db_session)):
    tenant_id=ctx["tenant_id"]
    existing=db.scalar(select(VendorBillPayment).where(
        VendorBillPayment.tenant_id==tenant_id,VendorBillPayment.idempotency_key==payload.idempotency_key))
    if existing:
        if existing.bill_id != bill_id:
            raise HTTPException(409,"Payment idempotency key already belongs to another supplier bill")
        return {"id":existing.id,"status":"POSTED","duplicate":True,"journal_entry_id":existing.journal_entry_id}
    row=db.scalar(select(VendorBill).where(VendorBill.id==bill_id,
        VendorBill.tenant_id==tenant_id).with_for_update())
    if not row: raise HTTPException(404,"Supplier bill not found")
    if row.status not in {"POSTED","PARTIALLY_PAID"}: raise HTTPException(409,"Only posted supplier bills can be paid")
    if payload.amount_minor>row.amount_minor-row.paid_minor:
        raise HTTPException(422,"Payment exceeds the outstanding supplier balance")
    payable=db.scalar(select(LedgerAccount).where(LedgerAccount.tenant_id==tenant_id,
        LedgerAccount.code==row.payable_account_code,LedgerAccount.active.is_(True)))
    bank=db.scalar(select(LedgerAccount).where(LedgerAccount.tenant_id==tenant_id,
        LedgerAccount.code==payload.bank_account_code.strip(),LedgerAccount.active.is_(True)))
    if not payable or payable.account_type!=AccountType.LIABILITY or payable.currency!=row.currency:
        raise HTTPException(409,"Accounts payable account is unavailable")
    if not bank or bank.account_type!=AccountType.ASSET or bank.currency!=row.currency:
        raise HTTPException(422,"Payment requires an active bank/cash asset account in the bill currency")
    _assert_posting_period_open(db, tenant_id)
    entry=JournalEntry(tenant_id=tenant_id,reference=f"VBP-{hashlib.sha256(payload.idempotency_key.encode()).hexdigest()[:24]}",
        source="VENDOR_BILL_PAYMENT",source_id=payload.idempotency_key,
        description=f"Payment to supplier {row.supplier_id} for invoice {row.invoice_number}; {payload.payment_reference}",
        currency=row.currency,actor_subject=ctx["subject"],lines=[
            JournalLine(tenant_id=tenant_id,account_id=payable.id,debit=payload.amount_minor,credit=0,memo="Reduce accounts payable"),
            JournalLine(tenant_id=tenant_id,account_id=bank.id,debit=0,credit=payload.amount_minor,memo="Supplier bank payment"),
        ])
    payment=VendorBillPayment(tenant_id=tenant_id,bill_id=row.id,amount_minor=payload.amount_minor,
        bank_account_code=bank.code,payment_reference=payload.payment_reference,
        idempotency_key=payload.idempotency_key,journal_entry_id=0)
    row.paid_minor+=payload.amount_minor
    row.status="PAID" if row.paid_minor==row.amount_minor else "PARTIALLY_PAID"
    db.add(entry); db.flush(); payment.journal_entry_id=entry.id; db.add(payment)
    try:
        db.commit(); db.refresh(payment)
    except IntegrityError:
        db.rollback(); raise HTTPException(409,"Duplicate payment key or payment could not be posted")
    return {"id":payment.id,"status":row.status,"paid_minor":row.paid_minor,
        "outstanding_minor":row.amount_minor-row.paid_minor,"journal_entry_id":entry.id,"duplicate":False}


@app.post("/api/v1/customer-invoices", status_code=201)
def create_customer_invoice(payload: CustomerInvoiceIn, ctx=Depends(can_write), db: Session=Depends(db_session)):
    tenant_id=ctx["tenant_id"]
    existing=db.scalar(select(CustomerInvoice).where(
        CustomerInvoice.tenant_id==tenant_id, CustomerInvoice.idempotency_key==payload.idempotency_key))
    if existing:
        return {"id":existing.id,"status":existing.status,"duplicate":True}
    validate_business_partner_reference(db, tenant_id, payload.customer_id, "customer")
    currency=payload.currency.upper()
    receivable=db.scalar(select(LedgerAccount).where(
        LedgerAccount.tenant_id==tenant_id, LedgerAccount.code==payload.receivable_account_code.strip(),
        LedgerAccount.active.is_(True)))
    revenue=db.scalar(select(LedgerAccount).where(
        LedgerAccount.tenant_id==tenant_id, LedgerAccount.code==payload.revenue_account_code.strip(),
        LedgerAccount.active.is_(True)))
    if not receivable or receivable.account_type!=AccountType.ASSET or receivable.currency!=currency:
        raise HTTPException(422,"Accounts receivable must be an active asset account in the invoice currency")
    if not revenue or revenue.account_type!=AccountType.REVENUE or revenue.currency!=currency:
        raise HTTPException(422,"Revenue account must be active and match invoice currency")
    row=CustomerInvoice(tenant_id=tenant_id,customer_id=payload.customer_id.strip(),
        invoice_number=payload.invoice_number.strip(),source_reference=payload.source_reference.strip(),
        invoice_date=datetime.combine(payload.invoice_date,datetime_time.min,tzinfo=timezone.utc),
        due_date=datetime.combine(payload.due_date,datetime_time.min,tzinfo=timezone.utc) if payload.due_date else None,
        amount_minor=payload.amount_minor,currency=currency,
        receivable_account_code=receivable.code,revenue_account_code=revenue.code,
        idempotency_key=payload.idempotency_key)
    db.add(row)
    try:
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback()
        old=db.scalar(select(CustomerInvoice).where(CustomerInvoice.tenant_id==tenant_id,
            CustomerInvoice.idempotency_key==payload.idempotency_key))
        if old: return {"id":old.id,"status":old.status,"duplicate":True}
        raise HTTPException(409,"Customer invoice number already exists or invoice could not be created")
    return {"id":row.id,"status":row.status,"duplicate":False}


@app.get("/api/v1/customer-invoices")
def list_customer_invoices(ctx=Depends(tenant_context),db:Session=Depends(db_session)):
    rows=db.scalars(select(CustomerInvoice).where(
        CustomerInvoice.tenant_id==ctx["tenant_id"]).order_by(CustomerInvoice.id.desc()).limit(500)).all()
    today=date.today()
    result=[]
    for x in rows:
        outstanding=x.amount_minor-x.received_minor
        overdue_days=max(0,(today-x.due_date.date()).days) if x.due_date and outstanding else 0
        result.append({"id":x.id,"customer_id":x.customer_id,"invoice_number":x.invoice_number,
            "source_reference":x.source_reference,"invoice_date":x.invoice_date.date().isoformat(),
            "due_date":x.due_date.date().isoformat() if x.due_date else None,
            "amount_minor":x.amount_minor,"received_minor":x.received_minor,
            "outstanding_minor":outstanding,"currency":x.currency,"status":x.status,
            "overdue_days":overdue_days,"journal_entry_id":x.journal_entry_id})
    return result


@app.post("/api/v1/customer-invoices/{invoice_id}/post", status_code=201)
def post_customer_invoice(invoice_id:int,ctx=Depends(can_write),db:Session=Depends(db_session)):
    row=db.scalar(select(CustomerInvoice).where(CustomerInvoice.id==invoice_id,
        CustomerInvoice.tenant_id==ctx["tenant_id"]).with_for_update())
    if not row: raise HTTPException(404,"Customer invoice not found")
    if row.status in {"POSTED","PARTIALLY_RECEIVED","PAID"}:
        return {"id":row.id,"status":row.status,"duplicate":True,"journal_entry_id":row.journal_entry_id}
    if row.status!="DRAFT": raise HTTPException(409,"Only draft customer invoices can be posted")
    _assert_posting_period_open(db, ctx["tenant_id"])
    receivable=db.scalar(select(LedgerAccount).where(LedgerAccount.tenant_id==ctx["tenant_id"],
        LedgerAccount.code==row.receivable_account_code,LedgerAccount.active.is_(True)))
    revenue=db.scalar(select(LedgerAccount).where(LedgerAccount.tenant_id==ctx["tenant_id"],
        LedgerAccount.code==row.revenue_account_code,LedgerAccount.active.is_(True)))
    if not receivable or not revenue or receivable.currency!=row.currency or revenue.currency!=row.currency:
        raise HTTPException(409,"Invoice posting accounts are unavailable or have mismatched currency")
    if receivable.account_type!=AccountType.ASSET or revenue.account_type!=AccountType.REVENUE:
        raise HTTPException(409,"Invoice posting account types are invalid")
    entry=JournalEntry(tenant_id=ctx["tenant_id"],reference=f"CI-{row.id}",source="CUSTOMER_INVOICE",
        source_id=str(row.id),description=f"Customer invoice {row.invoice_number} · {row.customer_id}",
        currency=row.currency,actor_subject=ctx["subject"],lines=[
            JournalLine(tenant_id=ctx["tenant_id"],account_id=receivable.id,debit=row.amount_minor,credit=0,memo="Accounts receivable"),
            JournalLine(tenant_id=ctx["tenant_id"],account_id=revenue.id,debit=0,credit=row.amount_minor,memo="Recognize invoice revenue"),
        ])
    row.status="POSTED"; db.add(entry)
    try:
        db.flush(); row.journal_entry_id=entry.id; db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409,"Customer invoice journal already exists")
    return {"id":row.id,"status":row.status,"journal_entry_id":entry.id,"duplicate":False}


@app.post("/api/v1/customer-invoices/{invoice_id}/parts-payment-allocations", status_code=201)
def allocate_parts_payment_to_invoice(invoice_id:int,payload:PartsPaymentAllocationIn,
                                      ctx=Depends(can_write),db:Session=Depends(db_session)):
    """Apply an existing gateway advance to its matching invoice; never debit bank/clearing again."""
    tenant_id=ctx["tenant_id"]
    existing=db.scalar(select(PartsPaymentAllocation).where(
        PartsPaymentAllocation.tenant_id==tenant_id,
        PartsPaymentAllocation.idempotency_key==payload.idempotency_key))
    if existing:
        if existing.invoice_id!=invoice_id:
            raise HTTPException(409,"Allocation idempotency key belongs to another invoice")
        return {"id":existing.id,"status":"POSTED","duplicate":True,
                "amount_minor":existing.amount_minor,"journal_entry_id":existing.journal_entry_id}
    invoice=db.scalar(select(CustomerInvoice).where(
        CustomerInvoice.id==invoice_id,CustomerInvoice.tenant_id==tenant_id).with_for_update())
    if not invoice:
        raise HTTPException(404,"Customer invoice not found")
    if invoice.status not in {"POSTED","PARTIALLY_RECEIVED"} or not invoice.journal_entry_id:
        raise HTTPException(409,"Only a posted invoice can receive an allocated Parts payment")
    payment=db.scalar(select(PartsPaymentReference).where(
        PartsPaymentReference.tenant_id==tenant_id,
        PartsPaymentReference.event_id==payload.payment_event_id).with_for_update())
    if not payment:
        raise HTTPException(404,"Verified Parts payment reference not found")
    expected_source=f"parts-order:{payment.order_id}"
    if invoice.source_reference!=expected_source:
        raise HTTPException(409,"Payment order does not match this invoice")
    fulfilled_order_events=db.scalars(select(IntegrationEvent).where(
        IntegrationEvent.tenant_id==tenant_id,
        IntegrationEvent.event_type=="commerce.order.fulfilled",
        IntegrationEvent.status=="POSTED")).all()
    if any(((row.payload or {}).get("data") or {}).get("order_id")==payment.order_id
           for row in fulfilled_order_events):
        raise HTTPException(409,"Order fulfillment has already consumed the customer advance; a second invoice allocation is prohibited")
    event=db.scalar(select(IntegrationEvent).where(
        IntegrationEvent.tenant_id==tenant_id,
        IntegrationEvent.event_id==payment.event_id,
        IntegrationEvent.event_type=="commerce.payment.confirmed",
        IntegrationEvent.status=="POSTED"))
    payment_journal=db.scalar(select(JournalEntry).where(
        JournalEntry.tenant_id==tenant_id,JournalEntry.source=="PARTS_PAYMENT",
        JournalEntry.source_id==payment.event_id,JournalEntry.status==JournalStatus.POSTED))
    if not event or not payment_journal:
        raise HTTPException(409,"Payment has not been posted to the customer advances ledger")
    if payment.currency!=invoice.currency:
        raise HTTPException(409,"Payment and invoice currencies do not match")
    allocated=int(db.scalar(select(func.coalesce(func.sum(PartsPaymentAllocation.amount_minor),0)).where(
        PartsPaymentAllocation.tenant_id==tenant_id,
        PartsPaymentAllocation.payment_reference_id==payment.id)) or 0)
    invoice_remaining=invoice.amount_minor-invoice.received_minor
    payment_remaining=payment.amount_minor-allocated
    if payload.amount_minor>invoice_remaining:
        raise HTTPException(422,"Allocation exceeds invoice outstanding balance")
    if payload.amount_minor>payment_remaining:
        raise HTTPException(422,"Allocation exceeds the unallocated gateway payment balance")
    advances=_ensure_system_account(db,tenant_id,"2205","Customer order advances",AccountType.LIABILITY,invoice.currency)
    receivable=db.scalar(select(LedgerAccount).where(
        LedgerAccount.tenant_id==tenant_id,LedgerAccount.code==invoice.receivable_account_code,
        LedgerAccount.active.is_(True)))
    if not receivable or receivable.account_type!=AccountType.ASSET or receivable.currency!=invoice.currency:
        raise HTTPException(409,"Invoice receivable account is unavailable")
    _assert_posting_period_open(db,tenant_id)
    digest=hashlib.sha256(payload.idempotency_key.encode()).hexdigest()[:24].upper()
    entry=JournalEntry(tenant_id=tenant_id,reference=f"PAL-{digest}",
        source="PARTS_PAYMENT_ALLOCATION",source_id=payload.idempotency_key,
        description=f"Apply Parts gateway advance {payment.event_id} to invoice {invoice.invoice_number}",
        currency=invoice.currency,actor_subject=ctx["subject"],lines=[
            JournalLine(tenant_id=tenant_id,account_id=advances.id,debit=payload.amount_minor,credit=0,
                        memo="Apply previously received customer advance"),
            JournalLine(tenant_id=tenant_id,account_id=receivable.id,debit=0,credit=payload.amount_minor,
                        memo="Settle invoice receivable from customer advance"),
        ])
    db.add(entry)
    try:
        db.flush()
        allocation=PartsPaymentAllocation(tenant_id=tenant_id,payment_reference_id=payment.id,
            invoice_id=invoice.id,amount_minor=payload.amount_minor,
            idempotency_key=payload.idempotency_key,journal_entry_id=entry.id)
        db.add(allocation)
        invoice.received_minor+=payload.amount_minor
        invoice.status="PAID" if invoice.received_minor==invoice.amount_minor else "PARTIALLY_RECEIVED"
        db.commit()
        db.refresh(allocation)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"Payment allocation conflicts with an existing financial record")
    return {"id":allocation.id,"status":invoice.status,"duplicate":False,
            "amount_minor":allocation.amount_minor,"received_minor":invoice.received_minor,
            "outstanding_minor":invoice.amount_minor-invoice.received_minor,
            "payment_unallocated_minor":payment_remaining-payload.amount_minor,
            "journal_entry_id":entry.id}


@app.post("/api/v1/customer-invoices/{invoice_id}/receipts", status_code=201)
def receive_customer_invoice(invoice_id:int,payload:CustomerReceiptIn,ctx=Depends(can_write),db:Session=Depends(db_session)):
    tenant_id=ctx["tenant_id"]
    existing=db.scalar(select(CustomerReceipt).where(
        CustomerReceipt.tenant_id==tenant_id,CustomerReceipt.idempotency_key==payload.idempotency_key))
    if existing:
        if existing.invoice_id!=invoice_id:
            raise HTTPException(409,"Receipt idempotency key already belongs to another customer invoice")
        return {"id":existing.id,"status":"POSTED","duplicate":True,"journal_entry_id":existing.journal_entry_id}
    row=db.scalar(select(CustomerInvoice).where(CustomerInvoice.id==invoice_id,
        CustomerInvoice.tenant_id==tenant_id).with_for_update())
    if not row: raise HTTPException(404,"Customer invoice not found")
    if row.status not in {"POSTED","PARTIALLY_RECEIVED"}:
        raise HTTPException(409,"Only posted customer invoices can receive payments")
    if payload.amount_minor>row.amount_minor-row.received_minor:
        raise HTTPException(422,"Receipt exceeds the outstanding customer balance")
    receivable=db.scalar(select(LedgerAccount).where(LedgerAccount.tenant_id==tenant_id,
        LedgerAccount.code==row.receivable_account_code,LedgerAccount.active.is_(True)))
    bank=db.scalar(select(LedgerAccount).where(LedgerAccount.tenant_id==tenant_id,
        LedgerAccount.code==payload.bank_account_code.strip(),LedgerAccount.active.is_(True)))
    if not receivable or receivable.account_type!=AccountType.ASSET or receivable.currency!=row.currency:
        raise HTTPException(409,"Accounts receivable account is unavailable")
    if not bank or bank.account_type!=AccountType.ASSET or bank.currency!=row.currency:
        raise HTTPException(422,"Receipt requires an active bank/cash asset account in the invoice currency")
    _assert_posting_period_open(db, tenant_id)
    entry=JournalEntry(tenant_id=tenant_id,
        reference=f"CIR-{hashlib.sha256(payload.idempotency_key.encode()).hexdigest()[:24]}",
        source="CUSTOMER_INVOICE_RECEIPT",source_id=payload.idempotency_key,
        description=f"Receipt from customer {row.customer_id} for invoice {row.invoice_number}; {payload.receipt_reference}",
        currency=row.currency,actor_subject=ctx["subject"],lines=[
            JournalLine(tenant_id=tenant_id,account_id=bank.id,debit=payload.amount_minor,credit=0,memo="Customer funds received"),
            JournalLine(tenant_id=tenant_id,account_id=receivable.id,debit=0,credit=payload.amount_minor,memo="Reduce accounts receivable"),
        ])
    receipt=CustomerReceipt(tenant_id=tenant_id,invoice_id=row.id,amount_minor=payload.amount_minor,
        bank_account_code=bank.code,receipt_reference=payload.receipt_reference,
        idempotency_key=payload.idempotency_key,journal_entry_id=0)
    row.received_minor+=payload.amount_minor
    row.status="PAID" if row.received_minor==row.amount_minor else "PARTIALLY_RECEIVED"
    db.add(entry); db.flush(); receipt.journal_entry_id=entry.id; db.add(receipt)
    try:
        db.commit(); db.refresh(receipt)
    except IntegrityError:
        db.rollback(); raise HTTPException(409,"Duplicate receipt key or receipt could not be posted")
    return {"id":receipt.id,"status":row.status,"received_minor":row.received_minor,
        "outstanding_minor":row.amount_minor-row.received_minor,"journal_entry_id":entry.id,"duplicate":False}


@app.get("/api/v1/vendor-bills/aging")
def vendor_payables_aging(ctx=Depends(tenant_context),db:Session=Depends(db_session)):
    rows=db.scalars(select(VendorBill).where(
        VendorBill.tenant_id==ctx["tenant_id"],
        VendorBill.status.in_(["POSTED","PARTIALLY_PAID"]))).all()
    today=date.today()
    buckets={"not_due":{},"days_1_30":{},"days_31_60":{},"days_61_90":{},"days_over_90":{}}
    for row in rows:
        outstanding=row.amount_minor-row.paid_minor
        if outstanding<=0: continue
        days=(today-row.due_date.date()).days if row.due_date else -1
        key=("not_due" if days<=0 else "days_1_30" if days<=30 else
             "days_31_60" if days<=60 else "days_61_90" if days<=90 else "days_over_90")
        bucket=buckets[key].setdefault(row.currency,{"amount_minor":0,"bill_count":0})
        bucket["amount_minor"]+=outstanding; bucket["bill_count"]+=1
    return {"as_of":today.isoformat(),"buckets":buckets}


@app.get("/api/v1/customer-invoices/aging")
def customer_receivables_aging(ctx=Depends(tenant_context),db:Session=Depends(db_session)):
    rows=db.scalars(select(CustomerInvoice).where(
        CustomerInvoice.tenant_id==ctx["tenant_id"],
        CustomerInvoice.status.in_(["POSTED","PARTIALLY_RECEIVED"]))).all()
    today=date.today()
    buckets={"not_due":{},"days_1_30":{},"days_31_60":{},"days_61_90":{},"days_over_90":{}}
    for row in rows:
        outstanding=row.amount_minor-row.received_minor
        if outstanding<=0: continue
        days=(today-row.due_date.date()).days if row.due_date else -1
        key=("not_due" if days<=0 else "days_1_30" if days<=30 else
             "days_31_60" if days<=60 else "days_61_90" if days<=90 else "days_over_90")
        bucket=buckets[key].setdefault(row.currency,{"amount_minor":0,"invoice_count":0})
        bucket["amount_minor"]+=outstanding; bucket["invoice_count"]+=1
    return {"as_of":today.isoformat(),"buckets":buckets}
