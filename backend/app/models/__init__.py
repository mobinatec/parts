from datetime import datetime
from sqlalchemy import String, Integer, Boolean, DateTime, ForeignKey, Text, Numeric, Float, JSON, func, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

class Base(DeclarativeBase): pass

class User(Base):
    __tablename__='users'
    id: Mapped[int]=mapped_column(primary_key=True)
    phone: Mapped[str]=mapped_column(String(20), unique=True, index=True)
    full_name: Mapped[str]=mapped_column(String(120))
    email: Mapped[str | None]=mapped_column(String(254), nullable=True, index=True)
    username: Mapped[str | None]=mapped_column(String(40), nullable=True, unique=True, index=True)
    company_name: Mapped[str]=mapped_column(String(180), default='')
    city: Mapped[str]=mapped_column(String(100), default='')
    address: Mapped[str]=mapped_column(Text, default='')
    postal_code: Mapped[str]=mapped_column(String(20), default='')
    notes: Mapped[str]=mapped_column(Text, default='')
    password_hash: Mapped[str]=mapped_column(String(255))
    role: Mapped[str]=mapped_column(String(30), default='CUSTOMER', index=True)
    is_active: Mapped[bool]=mapped_column(Boolean, default=True)
    account_status: Mapped[str]=mapped_column(String(24), default='ACTIVE', index=True)
    status_reason: Mapped[str]=mapped_column(Text, default='')
    status_updated_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())

class Vehicle(Base):
    __tablename__='vehicles'
    id: Mapped[int]=mapped_column(primary_key=True)
    brand: Mapped[str]=mapped_column(String(80), index=True)
    model: Mapped[str]=mapped_column(String(100), index=True)
    year_from: Mapped[int | None]=mapped_column(Integer, nullable=True)
    year_to: Mapped[int | None]=mapped_column(Integer, nullable=True)
    engine: Mapped[str]=mapped_column(String(80), default='')
    image_url: Mapped[str]=mapped_column(String(500), default='')
    is_active: Mapped[bool]=mapped_column(Boolean, default=True)
    brand_latin: Mapped[str | None]=mapped_column(String(100), nullable=True)
    model_latin: Mapped[str | None]=mapped_column(String(120), nullable=True)
    trim: Mapped[str | None]=mapped_column(String(120), nullable=True)
    generation: Mapped[str | None]=mapped_column(String(100), nullable=True)
    year_from_shamsi: Mapped[int | None]=mapped_column(Integer, nullable=True)
    year_to_shamsi: Mapped[int | None]=mapped_column(Integer, nullable=True)
    year_from_gregorian: Mapped[int | None]=mapped_column(Integer, nullable=True)
    year_to_gregorian: Mapped[int | None]=mapped_column(Integer, nullable=True)
    model_year_gregorian: Mapped[int | None]=mapped_column(Integer, nullable=True)
    engine_code: Mapped[str | None]=mapped_column(String(100), nullable=True)
    transmission: Mapped[str | None]=mapped_column(String(80), nullable=True)
    body_type: Mapped[str | None]=mapped_column(String(80), nullable=True)
    aliases: Mapped[str | None]=mapped_column(Text, nullable=True)

class Part(Base):
    __tablename__='parts'
    id: Mapped[int]=mapped_column(primary_key=True)
    name: Mapped[str]=mapped_column(String(180), index=True)
    oem: Mapped[str]=mapped_column(String(80), unique=True, index=True)
    category: Mapped[str]=mapped_column(String(100), index=True)
    brand: Mapped[str]=mapped_column(String(100), default='')
    price: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    price_on_request: Mapped[bool]=mapped_column(Boolean, default=False)
    price_mode: Mapped[str]=mapped_column(String(24), default='FIXED')
    compare_at_price: Mapped[float|None]=mapped_column(Numeric(14,2), nullable=True)
    pricing_group: Mapped[str]=mapped_column(String(120), default='', index=True)
    stock: Mapped[int]=mapped_column(Integer, default=0)
    warranty: Mapped[str]=mapped_column(String(80), default='')
    description: Mapped[str]=mapped_column(Text, default='')
    image_url: Mapped[str]=mapped_column(String(500), default='')
    active: Mapped[bool]=mapped_column(Boolean, default=True)
    category_id: Mapped[int | None]=mapped_column(ForeignKey('categories.id'), nullable=True, index=True)
    brand_id: Mapped[int | None]=mapped_column(ForeignKey('part_brands.id'), nullable=True, index=True)
    manufacturer_country: Mapped[str]=mapped_column(String(80), default='')
    authenticity_status: Mapped[str]=mapped_column(String(40), default='UNKNOWN')
    technical_specs: Mapped[str]=mapped_column(Text, default='')
    wholesale_price: Mapped[float | None]=mapped_column(Numeric(14,2), nullable=True)
    wholesale_min_qty: Mapped[int]=mapped_column(Integer, default=1)
    sales_mode: Mapped[str]=mapped_column(String(24), default='BOTH')
    cart_enabled: Mapped[bool]=mapped_column(Boolean, nullable=False, default=True, server_default='true')
    cart_disabled_reason: Mapped[str]=mapped_column(Text, nullable=False, default='')
    custom_attributes: Mapped[str]=mapped_column(Text, default='{}')
    approval_status: Mapped[str]=mapped_column(String(24), nullable=False, default='APPROVED', index=True)
    approval_note: Mapped[str]=mapped_column(Text, nullable=False, default='')
    reviewed_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    reviewed_by: Mapped[int|None]=mapped_column(ForeignKey('users.id'), nullable=True)


class PricingPolicy(Base):
    __tablename__='pricing_policies'
    id: Mapped[int]=mapped_column(primary_key=True)
    scope_type: Mapped[str]=mapped_column(String(24), index=True)
    scope_value: Mapped[str]=mapped_column(String(180), default='')
    price_mode: Mapped[str]=mapped_column(String(24), default='FIXED')
    price: Mapped[float|None]=mapped_column(Numeric(14,2), nullable=True)
    discount_type: Mapped[str]=mapped_column(String(16), default='PERCENT')
    discount_value: Mapped[float|None]=mapped_column(Numeric(14,2), nullable=True)
    is_active: Mapped[bool]=mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    __table_args__=(UniqueConstraint('scope_type','scope_value',name='uq_pricing_policy_scope'),)


class Supplier(Base):
    __tablename__='suppliers'
    id: Mapped[int]=mapped_column(primary_key=True)
    name: Mapped[str]=mapped_column(String(180), unique=True)
    city: Mapped[str]=mapped_column(String(80), index=True)
    verified: Mapped[bool]=mapped_column(Boolean, default=False)
    rating: Mapped[float]=mapped_column(Numeric(3,2), default=0)
    delivery_days: Mapped[int]=mapped_column(Integer, default=3)
    phone: Mapped[str]=mapped_column(String(20), default='')
    description: Mapped[str]=mapped_column(Text, default='')
    owner_user_id: Mapped[int|None]=mapped_column(ForeignKey('users.id'), nullable=True, index=True)

class RFQ(Base):
    __tablename__='rfqs'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    part_id: Mapped[int]=mapped_column(ForeignKey('parts.id'))
    vehicle_id: Mapped[int | None]=mapped_column(ForeignKey('vehicles.id'), nullable=True, index=True)
    quantity: Mapped[int]=mapped_column(Integer, default=1)
    note: Mapped[str]=mapped_column(Text, default='')
    status: Mapped[str]=mapped_column(String(30), default='OPEN', index=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())

class VehiclePartFitment(Base):
    __tablename__='vehicle_part_fitments'
    id: Mapped[int]=mapped_column(primary_key=True)
    vehicle_id: Mapped[int]=mapped_column(ForeignKey('vehicles.id', ondelete='CASCADE'), index=True)
    part_id: Mapped[int]=mapped_column(ForeignKey('parts.id', ondelete='CASCADE'), index=True)
    note: Mapped[str]=mapped_column(Text, default='')
    verified: Mapped[bool]=mapped_column(Boolean, default=False)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())
    __table_args__=(UniqueConstraint('vehicle_id','part_id',name='uq_vehicle_part_fitment'),)

class Quote(Base):
    __tablename__='quotes'
    id: Mapped[int]=mapped_column(primary_key=True)
    rfq_id: Mapped[int]=mapped_column(ForeignKey('rfqs.id'))
    supplier_id: Mapped[int]=mapped_column(ForeignKey('suppliers.id'))
    unit_price: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    delivery_days: Mapped[int]=mapped_column(Integer, default=3)
    note: Mapped[str]=mapped_column(Text, default='')
    status: Mapped[str]=mapped_column(String(30), default='PENDING')
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())

class Order(Base):
    __tablename__='orders'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    total: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    status: Mapped[str]=mapped_column(String(30), default='PENDING', index=True)
    payment_status: Mapped[str]=mapped_column(String(30), default='UNPAID')
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())
    subtotal: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    discount: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    shipping_cost: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    shipping_name: Mapped[str]=mapped_column(String(120), default='')
    shipping_phone: Mapped[str]=mapped_column(String(24), default='')
    shipping_city: Mapped[str]=mapped_column(String(100), default='')
    shipping_address: Mapped[str]=mapped_column(Text, default='')
    shipping_postal_code: Mapped[str]=mapped_column(String(20), default='')
    shipping_method: Mapped[str]=mapped_column(String(40), default='STANDARD')
    shipping_carrier: Mapped[str]=mapped_column(String(100), default='')
    tracking_code: Mapped[str]=mapped_column(String(120), default='')
    customer_note: Mapped[str]=mapped_column(Text, default='')
    coupon_code: Mapped[str]=mapped_column(String(40), default='')

class OrderItem(Base):
    __tablename__='order_items'
    id: Mapped[int]=mapped_column(primary_key=True)
    order_id: Mapped[int]=mapped_column(ForeignKey('orders.id'))
    part_id: Mapped[int]=mapped_column(ForeignKey('parts.id'))
    quantity: Mapped[int]=mapped_column(Integer, default=1)
    unit_price: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    product_name: Mapped[str]=mapped_column(String(180), default='')
    product_oem: Mapped[str]=mapped_column(String(80), default='')
    seller_store_id: Mapped[int|None]=mapped_column(ForeignKey('marketplace_stores.id'), nullable=True, index=True)
    marketplace_offer_id: Mapped[int|None]=mapped_column(ForeignKey('marketplace_offers.id'), nullable=True, index=True)
    platform_commission: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    seller_net: Mapped[float]=mapped_column(Numeric(14,2), default=0)

class PaymentTransaction(Base):
    __tablename__='payment_transactions'
    id: Mapped[int]=mapped_column(primary_key=True)
    order_id: Mapped[int]=mapped_column(ForeignKey('orders.id'), index=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'), index=True)
    gateway: Mapped[str]=mapped_column(String(30), default='ZARINPAL')
    authority: Mapped[str]=mapped_column(String(100), unique=True, index=True)
    ref_id: Mapped[str]=mapped_column(String(100), default='')
    amount: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    status: Mapped[str]=mapped_column(String(30), default='PENDING', index=True)
    message: Mapped[str]=mapped_column(Text, default='')
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())
    verified_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)

class FinanceOutboxEvent(Base):
    __tablename__='finance_outbox_events'
    id: Mapped[int]=mapped_column(primary_key=True)
    event_id: Mapped[str]=mapped_column(String(64), unique=True, index=True)
    event_type: Mapped[str]=mapped_column(String(100), index=True)
    tenant_id: Mapped[str|None]=mapped_column(String(36), nullable=True, index=True)
    payload: Mapped[dict]=mapped_column(JSON, nullable=False)
    status: Mapped[str]=mapped_column(String(20), default='PENDING', index=True)
    attempts: Mapped[int]=mapped_column(Integer, default=0)
    available_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now(), index=True)
    locked_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    delivered_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    last_error: Mapped[str]=mapped_column(Text, default='')
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())

class StoreCoupon(Base):
    __tablename__='store_coupons'
    id: Mapped[int]=mapped_column(primary_key=True)
    code: Mapped[str]=mapped_column(String(40), unique=True, index=True)
    discount_type: Mapped[str]=mapped_column(String(20), default='PERCENT')
    discount_value: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    min_order_total: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    max_uses: Mapped[int]=mapped_column(Integer, default=0)
    used_count: Mapped[int]=mapped_column(Integer, default=0)
    is_active: Mapped[bool]=mapped_column(Boolean, default=True)
    expires_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())

class Favorite(Base):
    __tablename__='favorites'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    part_id: Mapped[int]=mapped_column(ForeKey('parts.id')) if False else mapped_column(ForeignKey('parts.id'))
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())
    __table_args__=(UniqueConstraint('user_id','part_id',name='uq_favorite_user_part'),)

class Conversation(Base):
    __tablename__='conversations'
    id: Mapped[int]=mapped_column(primary_key=True)
    subject: Mapped[str]=mapped_column(String(200), default='گفتگوی جدید')
    created_by: Mapped[int]=mapped_column(ForeignKey('users.id'))
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

class ConversationMember(Base):
    __tablename__='conversation_members'
    id: Mapped[int]=mapped_column(primary_key=True)
    conversation_id: Mapped[int]=mapped_column(ForeignKey('conversations.id'))
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    last_read_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    __table_args__=(UniqueConstraint('conversation_id','user_id',name='uq_conversation_member'),)

class Message(Base):
    __tablename__='messages'
    id: Mapped[int]=mapped_column(primary_key=True)
    conversation_id: Mapped[int]=mapped_column(ForeignKey('conversations.id'), index=True)
    sender_id: Mapped[int]=mapped_column(ForeignKey('users.id'), index=True)
    body: Mapped[str]=mapped_column(Text)
    message_type: Mapped[str]=mapped_column(String(12), nullable=False, default='text')
    media_url: Mapped[str]=mapped_column(String(500), nullable=False, default='')
    edited_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    deleted_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    is_read: Mapped[bool]=mapped_column(Boolean, default=False, index=True)
    delivered_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    read_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now(), index=True)

class Notification(Base):
    __tablename__='notifications'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'), index=True)
    title: Mapped[str]=mapped_column(String(200))
    body: Mapped[str]=mapped_column(Text, default='')
    kind: Mapped[str]=mapped_column(String(40), default='INFO')
    is_read: Mapped[bool]=mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())

class SupportTicket(Base):
    __tablename__='support_tickets'
    id: Mapped[int]=mapped_column(primary_key=True)
    ticket_number: Mapped[str]=mapped_column(String(24), unique=True, index=True, default='')
    user_id: Mapped[int|None]=mapped_column(ForeignKey('users.id'), nullable=True, index=True)
    assigned_to_id: Mapped[int|None]=mapped_column(ForeignKey('users.id'), nullable=True, index=True)
    requester_name: Mapped[str]=mapped_column(String(120))
    requester_phone: Mapped[str]=mapped_column(String(24), index=True)
    requester_email: Mapped[str]=mapped_column(String(254), default='')
    subject: Mapped[str]=mapped_column(String(180))
    category: Mapped[str]=mapped_column(String(40), default='GENERAL', index=True)
    status: Mapped[str]=mapped_column(String(32), default='NEW', index=True)
    priority: Mapped[str]=mapped_column(String(20), default='NORMAL', index=True)
    first_response_due_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    first_responded_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    resolved_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    last_activity_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now(), index=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now(), index=True)
    updated_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

class SupportTicketMessage(Base):
    __tablename__='support_ticket_messages'
    id: Mapped[int]=mapped_column(primary_key=True)
    ticket_id: Mapped[int]=mapped_column(ForeignKey('support_tickets.id', ondelete='CASCADE'), index=True)
    author_user_id: Mapped[int|None]=mapped_column(ForeignKey('users.id'), nullable=True, index=True)
    author_name: Mapped[str]=mapped_column(String(120))
    body: Mapped[str]=mapped_column(Text)
    is_internal: Mapped[bool]=mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now(), index=True)

class SupplierMemory(Base):
    __tablename__='supplier_memory'
    id: Mapped[int]=mapped_column(primary_key=True)
    supplier_id: Mapped[int]=mapped_column(ForeignKey('suppliers.id'), index=True)
    customer_id: Mapped[int]=mapped_column(ForeignKey('users.id'), index=True)
    preferred_brands: Mapped[str]=mapped_column(Text, default='')
    preferred_categories: Mapped[str]=mapped_column(Text, default='')
    notes: Mapped[str]=mapped_column(Text, default='')
    last_contact_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    __table_args__=(UniqueConstraint('supplier_id','customer_id',name='uq_supplier_memory_pair'),)

class AuditLog(Base):
    __tablename__='audit_logs'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int|None]=mapped_column(ForeignKey('users.id'), nullable=True)
    action: Mapped[str]=mapped_column(String(100))
    resource: Mapped[str]=mapped_column(String(100))
    ip: Mapped[str]=mapped_column(String(64), default='')
    user_agent: Mapped[str]=mapped_column(String(500), default='')
    actor_name: Mapped[str]=mapped_column(String(120), default='')
    actor_role: Mapped[str]=mapped_column(String(30), default='')
    method: Mapped[str]=mapped_column(String(10), default='')
    path: Mapped[str]=mapped_column(String(500), default='')
    status_code: Mapped[int]=mapped_column(Integer, default=0)
    duration_ms: Mapped[float]=mapped_column(Float, default=0)
    severity: Mapped[str]=mapped_column(String(12), default='INFO', index=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now(), index=True)


class Category(Base):
    __tablename__ = 'categories'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    slug: Mapped[str] = mapped_column(String(140), unique=True, index=True)
    description: Mapped[str] = mapped_column(Text, default='')
    image_url: Mapped[str] = mapped_column(String(500), default='')
    parent_id: Mapped[int | None] = mapped_column(ForeignKey('categories.id'), nullable=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class PartBrand(Base):
    __tablename__ = 'part_brands'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    slug: Mapped[str] = mapped_column(String(140), unique=True, index=True)
    country: Mapped[str] = mapped_column(String(80), default='')
    description: Mapped[str] = mapped_column(Text, default='')
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SiteContent(Base):
    __tablename__ = 'site_contents'
    id: Mapped[int] = mapped_column(primary_key=True)
    content_key: Mapped[str] = mapped_column(String(180), unique=True, index=True)
    value: Mapped[str] = mapped_column(Text, default='')
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class SupplierInventory(Base):
    __tablename__='supplier_inventory'
    id: Mapped[int]=mapped_column(primary_key=True)
    supplier_id: Mapped[int]=mapped_column(ForeignKey('suppliers.id', ondelete='CASCADE'), index=True)
    part_id: Mapped[int]=mapped_column(ForeignKey('parts.id', ondelete='CASCADE'), index=True)
    stock: Mapped[int]=mapped_column(Integer, default=0)
    unit_price: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    sku: Mapped[str]=mapped_column(String(100), default='')
    condition: Mapped[str]=mapped_column(String(30), default='NEW')
    note: Mapped[str]=mapped_column(Text, default='')
    approval_status: Mapped[str]=mapped_column(String(24), nullable=False, default='APPROVED', index=True)
    approval_note: Mapped[str]=mapped_column(Text, nullable=False, default='')
    reviewed_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    reviewed_by: Mapped[int|None]=mapped_column(ForeignKey('users.id'), nullable=True)
    updated_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    __table_args__=(UniqueConstraint('supplier_id','part_id',name='uq_supplier_inventory_part'),)


class PartImageRequest(Base):
    __tablename__='part_image_requests'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'), index=True)
    image_url: Mapped[str]=mapped_column(String(500))
    description: Mapped[str]=mapped_column(Text, default='')
    status: Mapped[str]=mapped_column(String(30), default='PENDING_REVIEW', index=True)
    admin_note: Mapped[str]=mapped_column(Text, default='')
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())


class CustomerVehicle(Base):
    __tablename__='customer_vehicles'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    vehicle_id: Mapped[int]=mapped_column(ForeignKey('vehicles.id'), index=True)
    nickname: Mapped[str]=mapped_column(String(100), default='')
    vin: Mapped[str]=mapped_column(String(17), default='', index=True)
    plate_number: Mapped[str]=mapped_column(String(30), default='')
    model_year: Mapped[int|None]=mapped_column(Integer, nullable=True)
    mileage_km: Mapped[int]=mapped_column(Integer, default=0)
    notes: Mapped[str]=mapped_column(Text, default='')
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())

class VehiclePartServiceRecord(Base):
    __tablename__='vehicle_part_service_records'
    id: Mapped[int]=mapped_column(primary_key=True)
    customer_vehicle_id: Mapped[int]=mapped_column(ForeignKey('customer_vehicles.id',ondelete='CASCADE'),index=True)
    part_id: Mapped[int|None]=mapped_column(ForeignKey('parts.id'),nullable=True,index=True)
    part_name: Mapped[str]=mapped_column(String(180),default='')
    brand: Mapped[str]=mapped_column(String(100),default='')
    supplier_name: Mapped[str]=mapped_column(String(180),default='')
    installed_at: Mapped[datetime|None]=mapped_column(DateTime,nullable=True)
    mileage_km: Mapped[int]=mapped_column(Integer,default=0)
    next_due_km: Mapped[int|None]=mapped_column(Integer,nullable=True)
    satisfaction: Mapped[int|None]=mapped_column(Integer,nullable=True)
    notes: Mapped[str]=mapped_column(Text,default='')
    created_at: Mapped[datetime]=mapped_column(DateTime,server_default=func.now())

class VehicleOwnershipTransfer(Base):
    __tablename__='vehicle_ownership_transfers'
    id: Mapped[int]=mapped_column(primary_key=True)
    customer_vehicle_id: Mapped[int]=mapped_column(ForeignKey('customer_vehicles.id',ondelete='CASCADE'),index=True)
    from_user_id: Mapped[int]=mapped_column(ForeignKey('users.id'),index=True)
    token: Mapped[str]=mapped_column(String(100),unique=True,index=True)
    expires_at: Mapped[datetime]=mapped_column(DateTime)
    used_at: Mapped[datetime|None]=mapped_column(DateTime,nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime,server_default=func.now())

class VinLookupRequest(Base):
    __tablename__='vin_lookup_requests'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'), index=True)
    vin: Mapped[str]=mapped_column(String(17), index=True)
    vehicle_id: Mapped[int|None]=mapped_column(ForeignKey('vehicles.id'), nullable=True)
    brand_hint: Mapped[str]=mapped_column(String(100), default='')
    model_hint: Mapped[str]=mapped_column(String(120), default='')
    model_year: Mapped[int|None]=mapped_column(Integer, nullable=True)
    status: Mapped[str]=mapped_column(String(30), default='PENDING_VERIFICATION')
    admin_note: Mapped[str]=mapped_column(Text, default='')
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())

class PartDiagram(Base):
    __tablename__='part_diagrams'
    id: Mapped[int]=mapped_column(primary_key=True)
    part_id: Mapped[int]=mapped_column(ForeignKey('parts.id', ondelete='CASCADE'), index=True)
    title: Mapped[str]=mapped_column(String(180), default='نمای انفجاری قطعه')
    image_url: Mapped[str]=mapped_column(String(500), default='')
    markers_json: Mapped[str]=mapped_column(Text, default='[]')
    instructions: Mapped[str]=mapped_column(Text, default='')
    verified: Mapped[bool]=mapped_column(Boolean, default=False)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())
    __table_args__=(UniqueConstraint('part_id',name='uq_part_diagram_part'),)

class PartWarranty(Base):
    __tablename__='part_warranties'
    id: Mapped[int]=mapped_column(primary_key=True)
    part_id: Mapped[int]=mapped_column(ForeignKey('parts.id'), index=True)
    supplier_id: Mapped[int]=mapped_column(ForeignKey('suppliers.id'), index=True)
    order_id: Mapped[int|None]=mapped_column(ForeignKey('orders.id'), nullable=True, index=True)
    user_id: Mapped[int|None]=mapped_column(ForeignKey('users.id'), nullable=True, index=True)
    serial_number: Mapped[str]=mapped_column(String(120), unique=True, index=True)
    verification_code: Mapped[str]=mapped_column(String(80), unique=True, index=True)
    status: Mapped[str]=mapped_column(String(30), default='PENDING')
    warranty_days: Mapped[int]=mapped_column(Integer, default=0)
    purchased_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    expires_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    note: Mapped[str]=mapped_column(Text, default='')
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())

class OrderReturn(Base):
    __tablename__='order_returns'
    id: Mapped[int]=mapped_column(primary_key=True)
    order_id: Mapped[int]=mapped_column(ForeignKey('orders.id'), index=True)
    order_item_id: Mapped[int|None]=mapped_column(ForeignKey('order_items.id'), nullable=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'), index=True)
    quantity: Mapped[int]=mapped_column(Integer, default=1)
    reason: Mapped[str]=mapped_column(String(80))
    description: Mapped[str]=mapped_column(Text, default='')
    status: Mapped[str]=mapped_column(String(30), default='REQUESTED', index=True)
    admin_note: Mapped[str]=mapped_column(Text, default='')
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())


class PartImageShare(Base):
    __tablename__='part_image_shares'
    id: Mapped[int]=mapped_column(primary_key=True)
    image_request_id: Mapped[int]=mapped_column(ForeignKey('part_image_requests.id',ondelete='CASCADE'),index=True)
    supplier_id: Mapped[int]=mapped_column(ForeignKey('suppliers.id',ondelete='CASCADE'),index=True)
    suggested_part_name: Mapped[str]=mapped_column(String(180),default='')
    unit_price: Mapped[float|None]=mapped_column(Numeric(14,2),nullable=True)
    delivery_days: Mapped[int|None]=mapped_column(Integer,nullable=True)
    note: Mapped[str]=mapped_column(Text,default='')
    status: Mapped[str]=mapped_column(String(30),default='SENT')
    created_at: Mapped[datetime]=mapped_column(DateTime,server_default=func.now())
    __table_args__=(UniqueConstraint('image_request_id','supplier_id',name='uq_image_request_supplier'),)


class OrderTrackingEvent(Base):
    __tablename__='order_tracking_events'
    id: Mapped[int]=mapped_column(primary_key=True)
    order_id: Mapped[int]=mapped_column(ForeignKey('orders.id',ondelete='CASCADE'),index=True)
    status: Mapped[str]=mapped_column(String(40),index=True)
    title: Mapped[str]=mapped_column(String(180))
    description: Mapped[str]=mapped_column(Text,default='')
    carrier: Mapped[str]=mapped_column(String(100),default='')
    tracking_code: Mapped[str]=mapped_column(String(120),default='')
    created_at: Mapped[datetime]=mapped_column(DateTime,server_default=func.now())

class WorkshopProfile(Base):
    __tablename__='workshop_profiles'
    id: Mapped[int]=mapped_column(primary_key=True)
    owner_user_id: Mapped[int]=mapped_column(ForeignKey('users.id'),unique=True,index=True)
    name: Mapped[str]=mapped_column(String(180))
    city: Mapped[str]=mapped_column(String(100),default='')
    phone: Mapped[str]=mapped_column(String(20),default='')
    address: Mapped[str]=mapped_column(Text,default='')
    verified: Mapped[bool]=mapped_column(Boolean,default=False)
    created_at: Mapped[datetime]=mapped_column(DateTime,server_default=func.now())

class WorkshopJob(Base):
    __tablename__='workshop_jobs'
    id: Mapped[int]=mapped_column(primary_key=True)
    workshop_id: Mapped[int]=mapped_column(ForeignKey('workshop_profiles.id',ondelete='CASCADE'),index=True)
    customer_user_id: Mapped[int]=mapped_column(ForeignKey('users.id'),index=True)
    customer_vehicle_id: Mapped[int]=mapped_column(ForeignKey('customer_vehicles.id'),index=True)
    title: Mapped[str]=mapped_column(String(180))
    description: Mapped[str]=mapped_column(Text,default='')
    status: Mapped[str]=mapped_column(String(40),default='REQUESTED',index=True)
    estimated_cost: Mapped[float]=mapped_column(Numeric(14,2),default=0)
    notes: Mapped[str]=mapped_column(Text,default='')
    created_at: Mapped[datetime]=mapped_column(DateTime,server_default=func.now())
    updated_at: Mapped[datetime]=mapped_column(DateTime,server_default=func.now(),onupdate=func.now())


class PluginConfiguration(Base):
    __tablename__='plugin_configurations'
    id: Mapped[int]=mapped_column(primary_key=True)
    name: Mapped[str]=mapped_column(String(80),unique=True,index=True)
    encrypted_config: Mapped[str]=mapped_column(Text)
    enabled: Mapped[bool]=mapped_column(Boolean,default=False)
    updated_by: Mapped[int|None]=mapped_column(ForeignKey('users.id'),nullable=True)
    updated_at: Mapped[datetime]=mapped_column(DateTime,server_default=func.now(),onupdate=func.now())


class MarketPrice(Base):
    __tablename__='market_prices'
    id: Mapped[int]=mapped_column(primary_key=True)
    part_id: Mapped[int]=mapped_column(ForeignKey('parts.id',ondelete='CASCADE'),index=True)
    store_name: Mapped[str]=mapped_column(String(180))
    url: Mapped[str]=mapped_column(String(1200))
    title: Mapped[str]=mapped_column(String(300),default='')
    description: Mapped[str]=mapped_column(Text,default='')
    brand: Mapped[str]=mapped_column(String(180),default='')
    sku: Mapped[str]=mapped_column(String(120),default='')
    image_url: Mapped[str]=mapped_column(String(1200),default='')
    competitor_price: Mapped[float|None]=mapped_column(Numeric(14,2),nullable=True)
    currency: Mapped[str]=mapped_column(String(12),default='')
    availability: Mapped[str]=mapped_column(String(40),default='')
    verified: Mapped[bool]=mapped_column(Boolean,default=False)
    status: Mapped[str]=mapped_column(String(24),default='PENDING')
    checked_at: Mapped[datetime|None]=mapped_column(DateTime,nullable=True)

class MarketPriceHistory(Base):
    __tablename__='market_price_history'
    id: Mapped[int]=mapped_column(primary_key=True)
    source_id: Mapped[int]=mapped_column(ForeignKey('market_prices.id',ondelete='CASCADE'),index=True)
    price: Mapped[float|None]=mapped_column(Numeric(14,2),nullable=True)
    currency: Mapped[str]=mapped_column(String(12),default='')
    status: Mapped[str]=mapped_column(String(24))
    checked_at: Mapped[datetime]=mapped_column(DateTime,server_default=func.now())

class MissingPartRequest(Base):
    __tablename__='missing_part_requests'
    id: Mapped[int]=mapped_column(primary_key=True)
    part_name: Mapped[str]=mapped_column(String(180))
    oem: Mapped[str]=mapped_column(String(80),default='')
    vehicle: Mapped[str]=mapped_column(String(160),default='')
    contact: Mapped[str]=mapped_column(String(120))
    phone: Mapped[str]=mapped_column(String(24))
    note: Mapped[str]=mapped_column(Text,default='')
    status: Mapped[str]=mapped_column(String(24),default='NEW',index=True)
    admin_note: Mapped[str]=mapped_column(Text,default='')
    response_note: Mapped[str]=mapped_column(Text,default='')
    assigned_to: Mapped[str]=mapped_column(String(120),default='')
    quoted_price: Mapped[float|None]=mapped_column(Numeric(14,2),nullable=True)
    ip: Mapped[str]=mapped_column(String(64),default='')
    tracking_code: Mapped[str]=mapped_column(String(24),unique=True,index=True,default='')
    guest_id: Mapped[str]=mapped_column(String(36),default='',index=True)
    user_id: Mapped[int|None]=mapped_column(ForeignKey('users.id'),nullable=True,index=True)
    quantity: Mapped[int]=mapped_column(Integer,default=1)
    image_url: Mapped[str]=mapped_column(String(700),default='')
    created_at: Mapped[datetime]=mapped_column(DateTime,server_default=func.now())


class ProductGroup(Base):
    __tablename__='product_groups'
    id: Mapped[int]=mapped_column(primary_key=True)
    name: Mapped[str]=mapped_column(String(140), index=True)
    slug: Mapped[str]=mapped_column(String(160), unique=True, index=True)
    description: Mapped[str]=mapped_column(Text, default='')
    group_type: Mapped[str]=mapped_column(String(32), default='CUSTOM')
    criteria_json: Mapped[str]=mapped_column(Text, default='{}')
    is_active: Mapped[bool]=mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())

class PartGroupLink(Base):
    __tablename__='part_group_links'
    id: Mapped[int]=mapped_column(primary_key=True)
    part_id: Mapped[int]=mapped_column(ForeignKey('parts.id', ondelete='CASCADE'), index=True)
    group_id: Mapped[int]=mapped_column(ForeignKey('product_groups.id', ondelete='CASCADE'), index=True)
    __table_args__=(UniqueConstraint('part_id','group_id',name='uq_part_group_link'),)

class Advertisement(Base):
    __tablename__='advertisements'
    id: Mapped[int]=mapped_column(primary_key=True)
    title: Mapped[str]=mapped_column(String(180))
    subtitle: Mapped[str]=mapped_column(String(300), default='')
    image_url: Mapped[str]=mapped_column(String(700), default='')
    target_url: Mapped[str]=mapped_column(String(700), default='')
    placement: Mapped[str]=mapped_column(String(40), default='HOME_HERO', index=True)
    offer_code: Mapped[str]=mapped_column(String(80), default='')
    starts_at: Mapped[datetime | None]=mapped_column(DateTime, nullable=True)
    ends_at: Mapped[datetime | None]=mapped_column(DateTime, nullable=True)
    priority: Mapped[int]=mapped_column(Integer, default=0)
    is_active: Mapped[bool]=mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())


class MarketplaceStore(Base):
    __tablename__='marketplace_stores'
    id: Mapped[int]=mapped_column(primary_key=True)
    owner_user_id: Mapped[int]=mapped_column(ForeignKey('users.id'), unique=True, index=True)
    name: Mapped[str]=mapped_column(String(180), index=True)
    slug: Mapped[str]=mapped_column(String(180), unique=True, index=True)
    description: Mapped[str]=mapped_column(Text, default='')
    logo_url: Mapped[str]=mapped_column(Text, default='')
    phone: Mapped[str]=mapped_column(String(24), default='')
    city: Mapped[str]=mapped_column(Text, default='')
    address: Mapped[str]=mapped_column(Text, default='')
    activity_type: Mapped[str]=mapped_column(Text, default='')
    national_id: Mapped[str]=mapped_column(String(32), default='')
    registration_no: Mapped[str]=mapped_column(String(80), default='')
    payout_iban: Mapped[str]=mapped_column(String(34), default='')
    payout_name: Mapped[str]=mapped_column(String(180), default='')
    plan_code: Mapped[str]=mapped_column(String(32), default='COMMISSION')
    status: Mapped[str]=mapped_column(String(24), default='PENDING', index=True)
    commission_rate: Mapped[float]=mapped_column(Numeric(5,2), default=10)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())
    approved_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)

class MarketplaceOffer(Base):
    __tablename__='marketplace_offers'
    id: Mapped[int]=mapped_column(primary_key=True)
    store_id: Mapped[int]=mapped_column(ForeignKey('marketplace_stores.id', ondelete='CASCADE'), index=True)
    part_id: Mapped[int]=mapped_column(ForeignKey('parts.id', ondelete='CASCADE'), index=True)
    price: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    stock: Mapped[int]=mapped_column(Integer, default=0)
    warranty: Mapped[str]=mapped_column(String(100), default='')
    delivery_days: Mapped[int]=mapped_column(Integer, default=3)
    is_active: Mapped[bool]=mapped_column(Boolean, default=False, index=True)
    approval_status: Mapped[str]=mapped_column(String(24), nullable=False, default='PENDING', index=True)
    approval_note: Mapped[str]=mapped_column(Text, nullable=False, default='')
    reviewed_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    reviewed_by: Mapped[int|None]=mapped_column(ForeignKey('users.id'), nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())
    __table_args__=(UniqueConstraint('store_id','part_id',name='uq_market_offer_store_part'),)


class MarketplaceProduct(Base):
    __tablename__='marketplace_products'
    id: Mapped[int]=mapped_column(primary_key=True)
    store_id: Mapped[int]=mapped_column(ForeignKey('marketplace_stores.id', ondelete='CASCADE'), index=True)
    title: Mapped[str]=mapped_column(String(180), index=True)
    slug: Mapped[str]=mapped_column(String(220), unique=True, index=True)
    description: Mapped[str]=mapped_column(Text, default='')
    category: Mapped[str]=mapped_column(String(100), default='', index=True)
    brand: Mapped[str]=mapped_column(String(100), default='', index=True)
    oem: Mapped[str]=mapped_column(String(80), default='', index=True)
    sku: Mapped[str]=mapped_column(String(80), default='')
    price: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    compare_at_price: Mapped[float|None]=mapped_column(Numeric(14,2), nullable=True)
    stock: Mapped[int]=mapped_column(Integer, default=0)
    image_url: Mapped[str]=mapped_column(String(700), default='')
    warranty: Mapped[str]=mapped_column(String(100), default='')
    status: Mapped[str]=mapped_column(String(24), default='PENDING', index=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

class MarketplaceLedger(Base):
    __tablename__='marketplace_ledger'
    id: Mapped[int]=mapped_column(primary_key=True)
    store_id: Mapped[int]=mapped_column(ForeignKey('marketplace_stores.id'), index=True)
    order_id: Mapped[int|None]=mapped_column(ForeignKey('orders.id'), nullable=True, index=True)
    order_item_id: Mapped[int|None]=mapped_column(ForeignKey('order_items.id'), nullable=True, index=True)
    entry_type: Mapped[str]=mapped_column(String(24), default='SALE')
    gross_amount: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    commission_amount: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    net_amount: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    status: Mapped[str]=mapped_column(String(24), default='ON_HOLD', index=True)
    note: Mapped[str]=mapped_column(Text, default='')
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())

class MarketplacePayout(Base):
    __tablename__='marketplace_payouts'
    id: Mapped[int]=mapped_column(primary_key=True)
    store_id: Mapped[int]=mapped_column(ForeignKey('marketplace_stores.id'), index=True)
    amount: Mapped[float]=mapped_column(Numeric(14,2), default=0)
    status: Mapped[str]=mapped_column(String(24), default='REQUESTED', index=True)
    reference: Mapped[str]=mapped_column(String(120), default='')
    note: Mapped[str]=mapped_column(Text, default='')
    requested_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now())
    processed_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)


class MarketplaceSetting(Base):
    __tablename__='marketplace_settings'
    id: Mapped[int]=mapped_column(primary_key=True)
    key: Mapped[str]=mapped_column(String(80), unique=True, index=True)
    value: Mapped[str]=mapped_column(Text, default='')
    updated_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class VoicePartRequest(Base):
    __tablename__='voice_part_requests'
    id: Mapped[int]=mapped_column(primary_key=True)
    tracking_code: Mapped[str]=mapped_column(String(36),unique=True,index=True)
    guest_id: Mapped[str]=mapped_column(String(36),index=True)
    user_id: Mapped[int|None]=mapped_column(ForeignKey('users.id'),nullable=True,index=True)
    transcript: Mapped[str]=mapped_column(Text,default='')
    vehicle: Mapped[str]=mapped_column(String(200),default='')
    status: Mapped[str]=mapped_column(String(24),default='SEARCHING',index=True)
    result_json: Mapped[str]=mapped_column(Text,default='[]')
    audio_path: Mapped[str]=mapped_column(String(1200),default='')
    audio_mime: Mapped[str]=mapped_column(String(100),default='')
    audio_duration_ms: Mapped[int]=mapped_column(Integer,default=0)
    audio_expires_at: Mapped[datetime|None]=mapped_column(DateTime,nullable=True,index=True)
    transcription_error: Mapped[str|None]=mapped_column(Text,nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime,server_default=func.now(),index=True)
    updated_at: Mapped[datetime]=mapped_column(DateTime,server_default=func.now(),onupdate=func.now())


class PageView(Base):
    __tablename__='page_views'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int|None]=mapped_column(ForeignKey('users.id'), nullable=True, index=True)
    session_id: Mapped[str]=mapped_column(String(80), default='', index=True)
    path: Mapped[str]=mapped_column(String(300), index=True)
    title: Mapped[str]=mapped_column(String(180), default='')
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now(), index=True)


class AndroidRelease(Base):
    __tablename__ = "android_releases"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    version: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    version_code: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    release_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    filename: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ChatSettings(Base):
    __tablename__='chat_settings'
    id: Mapped[int]=mapped_column(primary_key=True, default=1)
    max_image_bytes: Mapped[int]=mapped_column(Integer, nullable=False, default=5242880)
    allow_edit: Mapped[bool]=mapped_column(Boolean, nullable=False, default=False)
    allow_delete: Mapped[bool]=mapped_column(Boolean, nullable=False, default=False)
    admin_review_enabled: Mapped[bool]=mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

class ChatPreference(Base):
    __tablename__='chat_preferences'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'), unique=True, index=True)
    background: Mapped[str]=mapped_column(String(32), nullable=False, default='default')
    updated_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class CommerceListing(Base):
    __tablename__='commerce_listings'
    id: Mapped[int]=mapped_column(primary_key=True)
    listing_type: Mapped[str]=mapped_column(String(24), nullable=False, index=True)
    seller_user_id: Mapped[int|None]=mapped_column(ForeignKey('users.id'), nullable=True, index=True)
    title: Mapped[str]=mapped_column(String(220), nullable=False)
    description: Mapped[str]=mapped_column(Text, nullable=False, default='')
    payload: Mapped[str]=mapped_column(Text, nullable=False, default='{}')
    status: Mapped[str]=mapped_column(String(24), nullable=False, default='PENDING', index=True)
    approval_note: Mapped[str]=mapped_column(Text, nullable=False, default='')
    reviewed_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    reviewed_by: Mapped[int|None]=mapped_column(ForeignKey('users.id'), nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, server_default=func.now(), index=True)
