from alembic import op
import sqlalchemy as sa
revision='0001_initial'; down_revision=None; branch_labels=None; depends_on=None
def upgrade():
    op.create_table('users', sa.Column('id',sa.Integer(),primary_key=True), sa.Column('phone',sa.String(20),nullable=False), sa.Column('full_name',sa.String(120),nullable=False), sa.Column('password_hash',sa.String(255),nullable=False), sa.Column('role',sa.String(30),nullable=False), sa.Column('is_active',sa.Boolean(),nullable=False), sa.Column('created_at',sa.DateTime(),server_default=sa.func.now()), sa.UniqueConstraint('phone'))
    op.create_index('ix_users_phone','users',['phone'],unique=False); op.create_index('ix_users_role','users',['role'],unique=False)
    op.create_table('vehicles', sa.Column('id',sa.Integer(),primary_key=True), sa.Column('brand',sa.String(80),nullable=False), sa.Column('model',sa.String(100),nullable=False), sa.Column('year_from',sa.Integer(),nullable=False), sa.Column('year_to',sa.Integer(),nullable=False), sa.Column('engine',sa.String(80),nullable=False))
    op.create_index('ix_vehicles_brand','vehicles',['brand']); op.create_index('ix_vehicles_model','vehicles',['model'])
    op.create_table('parts', sa.Column('id',sa.Integer(),primary_key=True), sa.Column('name',sa.String(180),nullable=False), sa.Column('oem',sa.String(80),nullable=False), sa.Column('category',sa.String(100),nullable=False), sa.Column('brand',sa.String(100),nullable=False), sa.Column('price',sa.Numeric(14,2),nullable=False), sa.Column('stock',sa.Integer(),nullable=False), sa.Column('warranty',sa.String(80),nullable=False), sa.Column('description',sa.Text(),nullable=False), sa.Column('active',sa.Boolean(),nullable=False), sa.UniqueConstraint('oem'))
    op.create_index('ix_parts_name','parts',['name']); op.create_index('ix_parts_oem','parts',['oem']); op.create_index('ix_parts_category','parts',['category'])
    op.create_table('suppliers', sa.Column('id',sa.Integer(),primary_key=True), sa.Column('name',sa.String(180),nullable=False), sa.Column('city',sa.String(80),nullable=False), sa.Column('verified',sa.Boolean(),nullable=False), sa.Column('rating',sa.Numeric(3,2),nullable=False), sa.Column('delivery_days',sa.Integer(),nullable=False), sa.Column('phone',sa.String(20),nullable=False), sa.UniqueConstraint('name'))
    op.create_index('ix_suppliers_city','suppliers',['city'])
    op.create_table('rfqs', sa.Column('id',sa.Integer(),primary_key=True), sa.Column('user_id',sa.Integer(),sa.ForeignKey('users.id'),nullable=False), sa.Column('part_id',sa.Integer(),sa.ForeignKey('parts.id'),nullable=False), sa.Column('quantity',sa.Integer(),nullable=False), sa.Column('note',sa.Text(),nullable=False), sa.Column('status',sa.String(30),nullable=False), sa.Column('created_at',sa.DateTime(),server_default=sa.func.now()))
    op.create_index('ix_rfqs_status','rfqs',['status'])
    op.create_table('orders', sa.Column('id',sa.Integer(),primary_key=True), sa.Column('user_id',sa.Integer(),sa.ForeignKey('users.id'),nullable=False), sa.Column('total',sa.Numeric(14,2),nullable=False), sa.Column('status',sa.String(30),nullable=False), sa.Column('created_at',sa.DateTime(),server_default=sa.func.now()))
    op.create_index('ix_orders_status','orders',['status'])
    op.create_table('audit_logs', sa.Column('id',sa.Integer(),primary_key=True), sa.Column('user_id',sa.Integer(),sa.ForeignKey('users.id'),nullable=True), sa.Column('action',sa.String(100),nullable=False), sa.Column('resource',sa.String(100),nullable=False), sa.Column('ip',sa.String(64),nullable=False), sa.Column('user_agent',sa.String(500),nullable=False), sa.Column('created_at',sa.DateTime(),server_default=sa.func.now()))
def downgrade():
    for t in ['audit_logs','orders','rfqs','suppliers','parts','vehicles','users']: op.drop_table(t)
