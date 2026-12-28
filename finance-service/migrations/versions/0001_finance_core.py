"""Initial isolated finance core with a minimal Iranian chart of accounts."""
from alembic import op
from sqlalchemy import insert
from app.db import Base
from app import models
from app.models import LedgerAccount, AccountType
revision="0001_finance_core"
down_revision=None
branch_labels=None
depends_on=None

def upgrade():
    Base.metadata.create_all(bind=op.get_bind())
    accounts=[
        {"code":"1000","name":"موجودی نزد ارائه‌دهنده پرداخت","account_type":AccountType.ASSET,"currency":"IRR","is_active":True},
        {"code":"1100","name":"مطالبات از خریداران","account_type":AccountType.ASSET,"currency":"IRR","is_active":True},
        {"code":"2000","name":"بدهی به شرکای فروشنده","account_type":AccountType.LIABILITY,"currency":"IRR","is_active":True},
        {"code":"2100","name":"بدهی کارمزد قابل پرداخت","account_type":AccountType.LIABILITY,"currency":"IRR","is_active":True},
        {"code":"3000","name":"حقوق مالکانه","account_type":AccountType.EQUITY,"currency":"IRR","is_active":True},
        {"code":"4000","name":"درآمد کارمزد پلتفرم","account_type":AccountType.REVENUE,"currency":"IRR","is_active":True},
        {"code":"5000","name":"هزینه‌های عملیاتی","account_type":AccountType.EXPENSE,"currency":"IRR","is_active":True},
    ]
    op.get_bind().execute(insert(LedgerAccount),accounts)

def downgrade():
    # Deliberately non-destructive: financial data must never be dropped by a routine downgrade.
    pass
