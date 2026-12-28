import enum
from datetime import datetime, timezone
from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, Enum, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

ID_TYPE = BigInteger().with_variant(Integer, "sqlite")
from .db import Base

def utcnow():
    return datetime.now(timezone.utc)

class AccountType(str, enum.Enum):
    ASSET="ASSET"; LIABILITY="LIABILITY"; EQUITY="EQUITY"; REVENUE="REVENUE"; EXPENSE="EXPENSE"
class EntryStatus(str, enum.Enum):
    POSTED="POSTED"; REVERSED="REVERSED"
class PayoutStatus(str, enum.Enum):
    PENDING="PENDING"; APPROVED="APPROVED"; PROCESSING="PROCESSING"; PAID="PAID"; FAILED="FAILED"; CANCELLED="CANCELLED"

class LedgerAccount(Base):
    __tablename__="ledger_accounts"
    id: Mapped[int]=mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str]=mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str]=mapped_column(String(160), nullable=False)
    account_type: Mapped[AccountType]=mapped_column(Enum(AccountType), nullable=False)
    currency: Mapped[str]=mapped_column(String(3), default="IRR", nullable=False)
    is_active: Mapped[bool]=mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

class JournalEntry(Base):
    __tablename__="journal_entries"
    id: Mapped[int]=mapped_column(ID_TYPE, primary_key=True, autoincrement=True)
    reference: Mapped[str]=mapped_column(String(100), unique=True, nullable=False)
    source: Mapped[str]=mapped_column(String(40), nullable=False)
    source_id: Mapped[str]=mapped_column(String(120), nullable=False)
    description: Mapped[str]=mapped_column(Text, default="", nullable=False)
    currency: Mapped[str]=mapped_column(String(3), default="IRR", nullable=False)
    status: Mapped[EntryStatus]=mapped_column(Enum(EntryStatus), default=EntryStatus.POSTED, nullable=False)
    reversal_of_id: Mapped[int|None]=mapped_column(ForeignKey("journal_entries.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    lines: Mapped[list["JournalLine"]]=relationship(back_populates="entry", cascade="all, delete-orphan", lazy="selectin")
    __table_args__=(UniqueConstraint("source","source_id",name="uq_journal_source_event"),)

class JournalLine(Base):
    __tablename__="journal_lines"
    id: Mapped[int]=mapped_column(ID_TYPE, primary_key=True, autoincrement=True)
    entry_id: Mapped[int]=mapped_column(ForeignKey("journal_entries.id", ondelete="RESTRICT"), nullable=False)
    account_id: Mapped[int]=mapped_column(ForeignKey("ledger_accounts.id", ondelete="RESTRICT"), nullable=False)
    debit: Mapped[int]=mapped_column(BigInteger, default=0, nullable=False)
    credit: Mapped[int]=mapped_column(BigInteger, default=0, nullable=False)
    memo: Mapped[str]=mapped_column(String(250), default="", nullable=False)
    entry: Mapped[JournalEntry]=relationship(back_populates="lines")
    __table_args__=(
        Index("ix_journal_lines_account","account_id"),
        CheckConstraint("debit >= 0 AND credit >= 0 AND NOT (debit > 0 AND credit > 0)",name="ck_journal_line_one_side"),
    )

class IntegrationEvent(Base):
    __tablename__="integration_events"
    id: Mapped[int]=mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[str]=mapped_column(String(120), unique=True, nullable=False)
    event_type: Mapped[str]=mapped_column(String(100), nullable=False)
    payload: Mapped[dict]=mapped_column(JSON, nullable=False)
    status: Mapped[str]=mapped_column(String(20), default="RECEIVED", nullable=False)
    received_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

class PartnerContract(Base):
    __tablename__="partner_contracts"
    id: Mapped[int]=mapped_column(Integer, primary_key=True, autoincrement=True)
    partner_id: Mapped[str]=mapped_column(String(100), index=True, nullable=False)
    name: Mapped[str]=mapped_column(String(160), nullable=False)
    commission_bps: Mapped[int]=mapped_column(Integer, nullable=False)
    fixed_fee_rial: Mapped[int]=mapped_column(BigInteger, default=0, nullable=False)
    active: Mapped[bool]=mapped_column(Boolean, default=True, nullable=False)
    valid_from: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    valid_until: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    __table_args__=(CheckConstraint("commission_bps BETWEEN 0 AND 10000",name="ck_contract_bps"),CheckConstraint("fixed_fee_rial >= 0",name="ck_contract_fixed_fee"),)

class Settlement(Base):
    __tablename__="settlements"
    id: Mapped[int]=mapped_column(BigInteger, primary_key=True, autoincrement=True)
    partner_id: Mapped[str]=mapped_column(String(100), index=True, nullable=False)
    amount_rial: Mapped[int]=mapped_column(BigInteger, nullable=False)
    status: Mapped[PayoutStatus]=mapped_column(Enum(PayoutStatus), default=PayoutStatus.PENDING, nullable=False)
    idempotency_key: Mapped[str]=mapped_column(String(120), unique=True, nullable=False)
    destination_ref: Mapped[str]=mapped_column(String(160), nullable=False)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    approved_at: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    paid_at: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    __table_args__=(CheckConstraint("amount_rial > 0",name="ck_settlement_positive"),)


class FinanceAdminUser(Base):
    __tablename__="finance_admin_users"
    id: Mapped[int]=mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str]=mapped_column(String(80), unique=True, nullable=False)
    password_hash: Mapped[str]=mapped_column(String(256), nullable=False)
    role: Mapped[str]=mapped_column(String(32), default="ADMIN", nullable=False)
    is_active: Mapped[bool]=mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

class FinanceAdminSession(Base):
    __tablename__="finance_admin_sessions"
    id: Mapped[int]=mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("finance_admin_users.id", ondelete="CASCADE"), index=True, nullable=False)
    token_hash: Mapped[str]=mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
