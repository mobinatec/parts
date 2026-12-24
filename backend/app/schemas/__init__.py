from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict
class RegisterIn(BaseModel):
    phone:str=Field(min_length=10,max_length=20); full_name:str=Field(min_length=2,max_length=120); password:str=Field(min_length=8,max_length=128); role:str=Field(default='CUSTOMER')
class LoginIn(BaseModel): phone:str; password:str
class RefreshIn(BaseModel): refresh_token:str
class TokenOut(BaseModel): access_token:str; refresh_token:str; token_type:str='bearer'
class UserOut(BaseModel):
    model_config=ConfigDict(from_attributes=True)
    id:int
    phone:str
    full_name:str
    role:str
    is_active:bool
    email:str|None=None
    username:str|None=None
    company_name:str=''
    city:str=''
    address:str=''
    postal_code:str=''
    notes:str=''
    account_status:str='ACTIVE'
    status_reason:str=''
    status_updated_at:datetime|None=None
    created_at:datetime|None=None
class PartOut(BaseModel): model_config=ConfigDict(from_attributes=True); id:int; name:str; oem:str; category:str; brand:str; price:float; price_on_request:bool=False; stock:int; warranty:str; description:str; image_url:str=''; manufacturer_country:str=''; authenticity_status:str='UNKNOWN'; technical_specs:str=''; price_mode:str='FIXED'; compare_at_price:float|None=None; pricing_group:str=''; wholesale_price:float|None=None; wholesale_min_qty:int=1; sales_mode:str='BOTH'; cart_enabled:bool=True; cart_disabled_reason:str=''; custom_attributes:str='{}'
class VehicleOut(BaseModel):
    model_config=ConfigDict(from_attributes=True)
    id:int
    brand:str
    model:str
    year_from:int|None=None
    year_to:int|None=None
    engine:str
    image_url:str=''
    brand_latin:str|None=None
    model_latin:str|None=None
    trim:str|None=None
    generation:str|None=None
    year_from_shamsi:int|None=None
    year_to_shamsi:int|None=None
    year_from_gregorian:int|None=None
    year_to_gregorian:int|None=None
    model_year_gregorian:int|None=None
    engine_code:str|None=None
    transmission:str|None=None
    body_type:str|None=None
    aliases:str|None=None
class SupplierOut(BaseModel): model_config=ConfigDict(from_attributes=True); id:int; name:str; city:str; verified:bool; rating:float; delivery_days:int; phone:str; description:str; owner_user_id:int|None=None; account_is_active:bool=False
class RFQIn(BaseModel): part_id:int; vehicle_id:int|None=None; quantity:int=Field(default=1,ge=1,le=100000); note:str=Field(default='',max_length=2000)
class RFQQuoteOut(BaseModel):
    id:int
    supplier_id:int
    supplier_name:str
    verified:bool=False
    rating:float=0
    unit_price:float
    delivery_days:int
    note:str=''
    status:str='PENDING'
    created_at:str|None=None
class RFQOut(BaseModel):
    id:int
    part_id:int
    part_name:str
    vehicle_id:int|None=None
    quantity:int
    note:str
    status:str
    created_at:str
    quotes:list[RFQQuoteOut]=Field(default_factory=list)
class OrderIn(BaseModel): total:float=Field(gt=0)
class FavoriteIn(BaseModel): part_id:int
class MessageCreate(BaseModel): recipient_user_id:int; body:str=Field(min_length=1,max_length=5000); subject:str=Field(default='گفتگوی جدید',max_length=200)
class MessageReply(BaseModel): body:str=Field(min_length=1,max_length=5000)
class MessageOut(BaseModel): id:int; conversation_id:int; sender_id:int; body:str; is_read:bool; created_at:str
class ConversationOut(BaseModel): id:int; subject:str; other_user_id:int|None=None; other_user_name:str=''; last_message:str=''; unread_count:int=0; updated_at:str
class RoleRegisterOut(BaseModel): role:str; label:str; description:str
class NotificationOut(BaseModel): id:int; title:str; body:str; kind:str; is_read:bool; created_at:str
class SupplierMemoryIn(BaseModel): preferred_brands:str=''; preferred_categories:str=''; notes:str=Field(default='',max_length=5000)
class SupplierMemoryOut(BaseModel): model_config=ConfigDict(from_attributes=True); id:int; supplier_id:int; customer_id:int; preferred_brands:str; preferred_categories:str; notes:str; last_contact_at:object|None; updated_at:object|None
