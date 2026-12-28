"""Initial isolated finance core with a minimal Iranian chart of accounts."""
from alembic import op
from sqlalchemy import table, column, String, Boolean
from app.db import Base
from app import models
revision="0001_finance_core"
down_revision=None
branch_labels=None
depends_on=None

def upgrade():
    Base.metadata.create_all(bind=op.get_bind())
    accounts=table("ledger_accounts",column("code",String),column("name",String),column("account_type",String),column("currency",String),column("is_active",Boolean))
    op.bulk_insert(accounts,[
        {"code":"1000","name":"موجودی نزد ارائه‌دهنده پرداخت","account_type":"ASSET","currency":"IRR","is_active":True},
        {"code":"1100","name":"مطالبات از خریداران","account_type":"ASSET","currency":"IRR","is_active":True},
        {"code":"2000","name":"بدهی به شرکای فروشنده","account_type":"LIABILITY","currency":"IRR","is_active":True},
        {"code":"2100","name":"بدهی کارمزد قابل پرداخت","account_type":"LIABILITY","currency":"IRR","is_active":True},
        {"code":"3000","name":"حقوق مالکانه","account_type":"EQUITY","currency":"IRR","is_active":True},
        {"code":"4000","name":"درآمد کارمزد پلتفرم","account_type":"REVENUE","currency":"IRR","is_active":True},
        {"code":"5000","name":"هزینه‌های عملیاتی","account_type":"EXPENSE","currency":"IRR","is_active":True},
    ])

def downgrade():
    # Deliberately non-destructive: financial data must never be dropped by a routine downgrade.
    pass
