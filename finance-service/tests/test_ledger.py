import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DATABASE_URL","sqlite://")
os.environ.setdefault("INTEGRATION_SECRET","test-integration-secret-at-least-32-bytes")
os.environ.setdefault("FINANCE_ADMIN_TOKEN","test-admin-token-at-least-32-characters")
os.environ.setdefault("ENVIRONMENT","test")

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from app.db import Base
from app.models import LedgerAccount, AccountType, JournalEntry
from app.ledger import post_entry, LedgerError

@pytest.fixture()
def db():
    engine=create_engine("sqlite://",connect_args={"check_same_thread":False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()

def accounts(db):
    db.add_all([
        LedgerAccount(code="1000",name="Cash",account_type=AccountType.ASSET,currency="IRR"),
        LedgerAccount(code="4000",name="Revenue",account_type=AccountType.REVENUE,currency="IRR"),
    ])
    db.flush()
    return db.query(LedgerAccount).order_by(LedgerAccount.id).all()

def test_balanced_journal_posts_and_persists(db):
    cash,revenue=accounts(db)
    entry=post_entry(db,reference="T-001",source="test",source_id="1",description="test",lines=[
        {"account_id":cash.id,"debit":125000,"credit":0},
        {"account_id":revenue.id,"debit":0,"credit":125000},
    ])
    db.commit()
    assert entry.id is not None
    assert sum(x.debit for x in entry.lines)==sum(x.credit for x in entry.lines)==125000

def test_unbalanced_journal_is_rejected(db):
    cash,revenue=accounts(db)
    with pytest.raises(LedgerError,match="not balanced"):
        post_entry(db,reference="T-002",source="test",source_id="2",description="bad",lines=[
            {"account_id":cash.id,"debit":100,"credit":0},
            {"account_id":revenue.id,"debit":0,"credit":90},
        ])

def test_inactive_account_is_rejected(db):
    cash,revenue=accounts(db)
    revenue.is_active=False
    with pytest.raises(LedgerError,match="inactive"):
        post_entry(db,reference="T-003",source="test",source_id="3",description="inactive",lines=[
            {"account_id":cash.id,"debit":100,"credit":0},
            {"account_id":revenue.id,"debit":0,"credit":100},
        ])

def test_mixed_currency_is_rejected(db):
    cash,revenue=accounts(db)
    revenue.currency="USD"
    with pytest.raises(LedgerError,match="currency"):
        post_entry(db,reference="T-004",source="test",source_id="4",description="currency",lines=[
            {"account_id":cash.id,"debit":100,"credit":0},
            {"account_id":revenue.id,"debit":0,"credit":100},
        ])
