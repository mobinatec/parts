import enum
import uuid
from datetime import date, datetime, timezone
from sqlalchemy import BigInteger, Boolean, CheckConstraint, Date, DateTime, Enum, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, Uuid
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

class PartsPaymentReference(TenantScoped, Base):
    """Unique provider transaction identity; prevents distinct event IDs double-posting one payment."""
    __tablename__="erp_parts_payment_references"
    id: Mapped[int]=mapped_column(BigInteger().with_variant(Integer,"sqlite"),primary_key=True,autoincrement=True)
    gateway: Mapped[str]=mapped_column(String(40),nullable=False)
    transaction_id: Mapped[str]=mapped_column(String(160),nullable=False)
    event_id: Mapped[str]=mapped_column(String(140),nullable=False)
    order_id: Mapped[int]=mapped_column(BigInteger,nullable=False)
    amount_minor: Mapped[int]=mapped_column(BigInteger,nullable=False)
    currency: Mapped[str]=mapped_column(String(3),nullable=False)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow,nullable=False)
    __table_args__=(
        UniqueConstraint("tenant_id","gateway","transaction_id",name="uq_parts_payment_provider_transaction"),
        UniqueConstraint("tenant_id","event_id",name="uq_parts_payment_reference_event"),
        CheckConstraint("order_id > 0 AND amount_minor > 0",name="ck_parts_payment_reference_positive"),
    )


class PartsPaymentAllocation(TenantScoped, Base):
    """Immutable allocation of an already-recorded gateway advance to a posted invoice."""
    __tablename__="erp_parts_payment_allocations"
    id: Mapped[int]=mapped_column(BigInteger().with_variant(Integer,"sqlite"),primary_key=True,autoincrement=True)
    payment_reference_id: Mapped[int]=mapped_column(ForeignKey("erp_parts_payment_references.id",ondelete="RESTRICT"),nullable=False)
    invoice_id: Mapped[int]=mapped_column(ForeignKey("erp_customer_invoices.id",ondelete="RESTRICT"),nullable=False)
    amount_minor: Mapped[int]=mapped_column(BigInteger,nullable=False)
    idempotency_key: Mapped[str]=mapped_column(String(140),nullable=False)
    journal_entry_id: Mapped[int]=mapped_column(ForeignKey("erp_journal_entries.id",ondelete="RESTRICT"),nullable=False)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow,nullable=False)
    __table_args__=(
        UniqueConstraint("tenant_id","idempotency_key",name="uq_parts_payment_allocation_idempotency"),
        CheckConstraint("amount_minor > 0",name="ck_parts_payment_allocation_positive"),
        Index("ix_parts_payment_allocation_source","tenant_id","payment_reference_id"),
        Index("ix_parts_payment_allocation_invoice","tenant_id","invoice_id"),
    )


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
        UniqueConstraint("tenant_id", "source_system", "external_id",
                         name="uq_erp_business_partner_source"),
        Index("ix_erp_business_partner_type_active", "tenant_id", "partner_type", "active"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_system: Mapped[str] = mapped_column(String(40), nullable=False, default="parts")
    external_id: Mapped[str] = mapped_column(String(160), nullable=False)
    partner_type: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    company_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class FiscalPeriod(TenantScoped, Base):
    __tablename__ = "erp_fiscal_periods"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    period_key: Mapped[str] = mapped_column(String(24), nullable=False)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="OPEN")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    close_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    closed_journal_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    closed_debit_total: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    closed_credit_total: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    closed_totals_by_currency: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    reopened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reopened_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    reopen_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    __table_args__ = (
        UniqueConstraint("tenant_id", "period_key", name="uq_erp_fiscal_period_tenant_key"),
        CheckConstraint("starts_on <= ends_on", name="ck_erp_fiscal_period_dates"),
        CheckConstraint("status IN ('OPEN', 'CLOSED')", name="ck_erp_fiscal_period_status"),
        Index("ix_erp_fiscal_period_range", "tenant_id", "starts_on", "ends_on"),
    )


class FiscalPeriodEvent(TenantScoped, Base):
    __tablename__ = "erp_fiscal_period_events"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    fiscal_period_id: Mapped[int] = mapped_column(ForeignKey("erp_fiscal_periods.id", ondelete="RESTRICT"), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_subject: Mapped[str] = mapped_column(String(160), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    journal_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    debit_total: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    credit_total: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    totals_by_currency: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        Index("ix_erp_fiscal_period_events_tenant_period", "tenant_id", "fiscal_period_id", "occurred_at"),
        CheckConstraint("action IN ('CLOSED', 'REOPENED')", name="ck_erp_fiscal_period_event_action"),
    )
