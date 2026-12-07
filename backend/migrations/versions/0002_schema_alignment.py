from alembic import op
import sqlalchemy as sa

revision = '0002_schema_alignment'
down_revision = '0001_initial'
branch_labels = None
depends_on = None


def _tables(bind):
    return set(sa.inspect(bind).get_table_names())


def _columns(bind, table):
    return {c['name'] for c in sa.inspect(bind).get_columns(table)}


def _add_column(bind, table, column):
    if column.name not in _columns(bind, table):
        op.add_column(table, column)


def _create_table_if_missing(bind, name, *columns, **kwargs):
    if name not in _tables(bind):
        op.create_table(name, *columns, **kwargs)


def upgrade():
    bind = op.get_bind()

    # 0001 was intentionally small in v4.0. The ORM models grew afterwards.
    # This migration aligns an already-created v4 database without deleting data.
    if 'suppliers' in _tables(bind):
        _add_column(bind, 'suppliers', sa.Column('description', sa.Text(), nullable=False, server_default=''))
        _add_column(bind, 'suppliers', sa.Column('owner_user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=True))
        op.execute(sa.text("ALTER TABLE suppliers ALTER COLUMN description DROP DEFAULT"))

    if 'orders' in _tables(bind):
        _add_column(bind, 'orders', sa.Column('payment_status', sa.String(30), nullable=False, server_default='UNPAID'))
        op.execute(sa.text("ALTER TABLE orders ALTER COLUMN payment_status DROP DEFAULT"))

    _create_table_if_missing(
        bind, 'quotes',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('rfq_id', sa.Integer(), sa.ForeignKey('rfqs.id'), nullable=False),
        sa.Column('supplier_id', sa.Integer(), sa.ForeignKey('suppliers.id'), nullable=False),
        sa.Column('unit_price', sa.Numeric(14, 2), nullable=False),
        sa.Column('delivery_days', sa.Integer(), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('status', sa.String(30), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
    )

    _create_table_if_missing(
        bind, 'order_items',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('order_id', sa.Integer(), sa.ForeignKey('orders.id'), nullable=False),
        sa.Column('part_id', sa.Integer(), sa.ForeignKey('parts.id'), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False),
        sa.Column('unit_price', sa.Numeric(14, 2), nullable=False),
    )

    _create_table_if_missing(
        bind, 'favorites',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('part_id', sa.Integer(), sa.ForeignKey('parts.id'), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.UniqueConstraint('user_id', 'part_id', name='uq_favorite_user_part'),
    )

    _create_table_if_missing(
        bind, 'conversations',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('subject', sa.String(200), nullable=False),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
    )

    _create_table_if_missing(
        bind, 'conversation_members',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('conversation_id', sa.Integer(), sa.ForeignKey('conversations.id'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('last_read_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('conversation_id', 'user_id', name='uq_conversation_member'),
    )

    _create_table_if_missing(
        bind, 'messages',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('conversation_id', sa.Integer(), sa.ForeignKey('conversations.id'), nullable=False),
        sa.Column('sender_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('is_read', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
    )

    _create_table_if_missing(
        bind, 'notifications',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('kind', sa.String(40), nullable=False),
        sa.Column('is_read', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
    )

    _create_table_if_missing(
        bind, 'supplier_memory',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('supplier_id', sa.Integer(), sa.ForeignKey('suppliers.id'), nullable=False),
        sa.Column('customer_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('preferred_brands', sa.Text(), nullable=False),
        sa.Column('preferred_categories', sa.Text(), nullable=False),
        sa.Column('notes', sa.Text(), nullable=False),
        sa.Column('last_contact_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
        sa.UniqueConstraint('supplier_id', 'customer_id', name='uq_supplier_memory_pair'),
    )


def downgrade():
    # Non-destructive rollback: only remove the columns introduced by this migration.
    bind = op.get_bind()
    if 'orders' in _tables(bind) and 'payment_status' in _columns(bind, 'orders'):
        op.drop_column('orders', 'payment_status')
    if 'suppliers' in _tables(bind):
        cols = _columns(bind, 'suppliers')
        if 'owner_user_id' in cols:
            op.drop_column('suppliers', 'owner_user_id')
        if 'description' in cols:
            op.drop_column('suppliers', 'description')
