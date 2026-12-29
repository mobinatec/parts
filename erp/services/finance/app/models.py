import enum
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, Enum, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

class Base(DeclarativeBase):
    pass

def utcnow():
    return datetime.now(timezone.utc)

class AccountType(str, enum.Enum):
    ASSET="ASSET"; LIABILITY="LIABILITY"; EQUITY="EQUITY"; REVENUE="REVENUE"; EXPENSE="EXPENSE"
class JournalStatus(str, enum.Enum):
    POSTED="POSTED"; REVERSED="REVERSED"
class SettlementStatus(str, enum.Enum):
    PENDING="PENDING"; APPROVED="APPROVED"; PAID="PAID"; CANCELLED="CANCELLED"

class TenantScoped:
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)

class LedgerAccount(TenantScoped, Base):
    __tablename__="erp_ledger_accounts"
    id: Mapped[int]=mapped_column(BigInteger().with_variant(Integer,"sqlite"),primary_key=True,autoincrement=True)
    code: Mapped[str]=mapped_column(String(32),nullable=False)
    name: Mapped[str]=mapped_column(String(160),nullable=False)
    account_type: Mapped[AccountType]=mapped_column(Enum(AccountType),nullable=False)
    currency: Mapped[str]=mapped_column(String(3),default="IRR",nullable=False)
    active: Mapped[bool]=mapped_column(Boolean,default=True,nullable=False)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow,nullable=False)
    __table_args__=(UniqueConstraint("tenant_id","code",name="uq_erp_account_tenant_code"),)

class JournalEntry(TenantScoped, Base):
    __tablename__="erp_journal_entries"
    id: Mapped[int]=mapped_column(BigInteger().with_variant(Integer,"sqlite"),primary_key=True,autoincrement=True)
    reference: Mapped[str]=mapped_column(String(100),nullable=False)
    source: Mapped[str]=mapped_column(String(50),nullable=False)
    source_id: Mapped[str]=mapped_column(String(140),nullable=False)
    description: Mapped[str]=mapped_column(Text,default="",nullable=False)
    currency: Mapped[str]=mapped_column(String(3),default="IRR",nullable=False)
    status: Mapped[JournalStatus]=mapped_column(Enum(JournalStatus),default=JournalStatus.POSTED,nullable=False)
    reversal_of_id: Mapped[int|None]=mapped_column(ForeignKey("erp_journal_entries.id",ondelete="RESTRICT"))
    actor_subject: Mapped[str]=mapped_column(String(160),nullable=False)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow,nullable=False)
    lines: Mapped[list["JournalLine"]]=relationship(back_populates="entry",cascade="all, delete-orphan",lazy="selectin")
    __table_args__=(UniqueConstraint("tenant_id","reference",name="uq_erp_journal_tenant_ref"),UniqueConstraint("tenant_id","source","source_id",name="uq_erp_journal_source"),)

class JournalLine(TenantScoped, Base):
    __tablename__="erp_journal_lines"
    id: Mapped[int]=mapped_column(BigInteger().with_variant(Integer,"sqlite"),primary_key=True,autoincrement=True)
    entry_id: Mapped[int]=mapped_column(ForeignKey("erp_journal_entries.id",ondelete="RESTRICT"),nullable=False)
    account_id: Mapped[int]=mapped_column(ForeignKey("erp_ledger_accounts.id",ondelete="RESTRICT"),nullable=False)
    debit: Mapped[int]=mapped_column(BigInteger,default=0,nullable=False)
    credit: Mapped[int]=mapped_column(BigInteger,default=0,nullable=False)
    memo: Mapped[str]=mapped_column(String(250),default="",nullable=False)
    entry: Mapped[JournalEntry]=relationship(back_populates="lines")
    __table_args__=(CheckConstraint("debit >= 0 AND credit >= 0 AND NOT (debit > 0 AND credit > 0) AND (debit > 0 OR credit > 0)",name="ck_erp_journal_line_side"),Index("ix_erp_journal_line_account","tenant_id","account_id"),)

class PartnerContract(TenantScoped, Base):
    __tablename__="erp_partner_contracts"
    id: Mapped[int]=mapped_column(BigInteger().with_variant(Integer,"sqlite"),primary_key=True,autoincrement=True)
    partner_id: Mapped[str]=mapped_column(String(120),nullable=False)
    name: Mapped[str]=mapped_column(String(180),nullable=False)
    model: Mapped[str]=mapped_column(String(24),default="marketplace",nullable=False)
    commission_bps: Mapped[int]=mapped_column(Integer,default=0,nullable=False)
    fixed_fee_minor: Mapped[int]=mapped_column(BigInteger,default=0,nullable=False)
    active: Mapped[bool]=mapped_column(Boolean,default=True,nullable=False)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow,nullable=False)
    __table_args__=(CheckConstraint("commission_bps BETWEEN 0 AND 10000",name="ck_erp_contract_bps"),CheckConstraint("fixed_fee_minor >= 0",name="ck_erp_contract_fee"),)

class Settlement(TenantScoped, Base):
    __tablename__="erp_settlements"
    id: Mapped[int]=mapped_column(BigInteger().with_variant(Integer,"sqlite"),primary_key=True,autoincrement=True)
    partner_id: Mapped[str]=mapped_column(String(120),nullable=False)
    amount_minor: Mapped[int]=mapped_column(BigInteger,nullable=False)
    currency: Mapped[str]=mapped_column(String(3),default="IRR",nullable=False)
    status: Mapped[SettlementStatus]=mapped_column(Enum(SettlementStatus),default=SettlementStatus.PENDING,nullable=False)
    idempotency_key: Mapped[str]=mapped_column(String(140),nullable=False)
    destination_ref: Mapped[str]=mapped_column(String(180),nullable=False)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow,nullable=False)
    __table_args__=(UniqueConstraint("tenant_id","idempotency_key",name="uq_erp_settlement_idempotency"),CheckConstraint("amount_minor > 0",name="ck_erp_settlement_positive"),)

class IntegrationEvent(TenantScoped, Base):
    __tablename__="erp_finance_events"
    id: Mapped[int]=mapped_column(BigInteger().with_variant(Integer,"sqlite"),primary_key=True,autoincrement=True)
    event_id: Mapped[str]=mapped_column(String(140),nullable=False)
    event_type: Mapped[str]=mapped_column(String(100),nullable=False)
    payload: Mapped[dict]=mapped_column(JSON,nullable=False)
    status: Mapped[str]=mapped_column(String(24),default="RECEIVED",nullable=False)
    received_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow,nullable=False)
    __table_args__=(UniqueConstraint("tenant_id","event_id",name="uq_erp_finance_event"),)


class BankStatementLine(TenantScoped, Base):
    __tablename__="erp_bank_statement_lines"
    id: Mapped[int]=mapped_column(BigInteger().with_variant(Integer,"sqlite"),primary_key=True,autoincrement=True)
    bank_account_id: Mapped[int]=mapped_column(ForeignKey("erp_ledger_accounts.id",ondelete="RESTRICT"),nullable=False)
    external_line_id: Mapped[str]=mapped_column(String(160),nullable=False)
    value_date: Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False)
    amount_minor: Mapped[int]=mapped_column(BigInteger,nullable=False)
    currency: Mapped[str]=mapped_column(String(3),nullable=False)
    external_reference: Mapped[str]=mapped_column(String(180),default="",nullable=False)
    description: Mapped[str]=mapped_column(String(500),default="",nullable=False)
    matched_journal_line_id: Mapped[int|None]=mapped_column(ForeignKey("erp_journal_lines.id",ondelete="RESTRICT"),nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow,nullable=False)
    __table_args__=(
        UniqueConstraint("tenant_id","bank_account_id","external_line_id",name="uq_erp_statement_external_line"),
        UniqueConstraint("tenant_id","matched_journal_line_id",name="uq_erp_statement_matched_journal_line"),
        CheckConstraint("amount_minor != 0",name="ck_erp_statement_nonzero_amount"),
        Index("ix_erp_statement_reconciliation","tenant_id","bank_account_id","matched_journal_line_id"),
    )


class VendorBill(TenantScoped, Base):
    __tablename__ = "erp_vendor_bills"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    supplier_id: Mapped[str] = mapped_column(String(120), nullable=False)
    invoice_number: Mapped[str] = mapped_column(String(120), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(140), default="", nullable=False)
    invoice_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="IRR")
    expense_account_code: Mapped[str] = mapped_column(String(32), nullable=False)
    payable_account_code: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="DRAFT")
    journal_entry_id: Mapped[int | None] = mapped_column(ForeignKey("erp_journal_entries.id", ondelete="RESTRICT"))
    paid_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    idempotency_key: Mapped[str] = mapped_column(String(140), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        UniqueConstraint("tenant_id", "supplier_id", "invoice_number", name="uq_vendor_bill_invoice"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_vendor_bill_idempotency"),
        CheckConstraint("amount_minor > 0 AND paid_minor >= 0 AND paid_minor <= amount_minor", name="ck_vendor_bill_amounts"),
    )


class VendorBillPayment(TenantScoped, Base):
    __tablename__ = "erp_vendor_bill_payments"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    bill_id: Mapped[int] = mapped_column(ForeignKey("erp_vendor_bills.id", ondelete="RESTRICT"), nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    bank_account_code: Mapped[str] = mapped_column(String(32), nullable=False)
    payment_reference: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(140), nullable=False)
    journal_entry_id: Mapped[int] = mapped_column(ForeignKey("erp_journal_entries.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_vendor_bill_payment_idempotency"),
        CheckConstraint("amount_minor > 0", name="ck_vendor_bill_payment_positive"),
    )


class CustomerInvoice(TenantScoped, Base):
    __tablename__ = "erp_customer_invoices"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    customer_id: Mapped[str] = mapped_column(String(120), nullable=False)
    invoice_number: Mapped[str] = mapped_column(String(120), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(140), default="", nullable=False)
    invoice_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="IRR")
    receivable_account_code: Mapped[str] = mapped_column(String(32), nullable=False)
    revenue_account_code: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="DRAFT")
    journal_entry_id: Mapped[int | None] = mapped_column(ForeignKey("erp_journal_entries.id", ondelete="RESTRICT"))
    received_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    idempotency_key: Mapped[str] = mapped_column(String(140), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        UniqueConstraint("tenant_id", "customer_id", "invoice_number", name="uq_customer_invoice_number"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_customer_invoice_idempotency"),
        CheckConstraint("amount_minor > 0 AND received_minor >= 0 AND received_minor <= amount_minor", name="ck_customer_invoice_amounts"),
    )


class CustomerReceipt(TenantScoped, Base):
    __tablename__ = "erp_customer_receipts"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("erp_customer_invoices.id", ondelete="RESTRICT"), nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    bank_account_code: Mapped[str] = mapped_column(String(32), nullable=False)
    receipt_reference: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(140), nullable=False)
    journal_entry_id: Mapped[int] = mapped_column(ForeignKey("erp_journal_entries.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_customer_receipt_idempotency"),
        CheckConstraint("amount_minor > 0", name="ck_customer_receipt_positive"),
    )


class BusinessPartner(TenantScoped, Base):
    __tablename__ = "erp_business_partners"
    __table_args__ = (
        UniqueConstraint("tenant_id", "partner_type", "external_id", name="uq_erp_business_partner_external"),
        Index("ix_erp_business_partner_name", "tenant_id", "partner_type", "name"),
    )
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    partner_type: Mapped[str] = mapped_column(String(24), nullable=False)
    external_id: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    phone: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    email: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    company_name: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    city: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    address: Mapped[str] = mapped_column(Text, default="", nullable=False)
    postal_code: Mapped[str] = mapped_column(String(20), default="", nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    attributes: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    source_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class PartsPartnerSyncState(TenantScoped, Base):
    __tablename__ = "erp_parts_partner_sync_state"
    __table_args__ = (UniqueConstraint("tenant_id", "resource", name="uq_erp_parts_partner_sync_resource"),)
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    resource: Mapped[str] = mapped_column(String(30), nullable=False)
    after_id: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    supplier_after_id: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="IDLE", nullable=False)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str] = mapped_column(String(1000), default="", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ExternalCommerceOrder(TenantScoped, Base):
    __tablename__ = "erp_external_commerce_orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "external_id", name="uq_erp_external_order"),
        Index("ix_erp_external_order_status", "tenant_id", "status", "payment_status"),
    )
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    external_id: Mapped[str] = mapped_column(String(120), nullable=False)
    customer_external_id: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    payment_status: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(20, 2), default=0, nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(20, 2), default=0, nullable=False)
    discount: Mapped[Decimal] = mapped_column(Numeric(20, 2), default=0, nullable=False)
    shipping_cost: Mapped[Decimal] = mapped_column(Numeric(20, 2), default=0, nullable=False)
    shipping_name: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    shipping_phone: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    shipping_city: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    shipping_address: Mapped[str] = mapped_column(Text, default="", nullable=False)
    items: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    source_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ExternalCommercePayment(TenantScoped, Base):
    __tablename__ = "erp_external_commerce_payments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "external_id", name="uq_erp_external_payment"),
        Index("ix_erp_external_payment_order", "tenant_id", "order_external_id"),
    )
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    external_id: Mapped[str] = mapped_column(String(120), nullable=False)
    order_external_id: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    customer_external_id: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    gateway: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    provider_reference: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 2), default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    source_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
