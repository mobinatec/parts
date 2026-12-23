from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from ..db import get_db
from ..models import User, AuditLog, Supplier
from ..schemas import RegisterIn, LoginIn, RefreshIn, TokenOut, UserOut, RoleRegisterOut
from ..core.security import hash_password, verify_password, make_access, make_refresh, decode_refresh
from ..core.rate_limit import check_limit
from ..core.deps import current_user

class ProfileUpdateIn(BaseModel):
    full_name: str|None = Field(default=None,min_length=2,max_length=120)
    email: str|None = Field(default=None,max_length=254)
    company_name: str|None = Field(default=None,max_length=180)
    city: str|None = Field(default=None,max_length=100)
    address: str|None = Field(default=None,max_length=2000)
    postal_code: str|None = Field(default=None,max_length=20)
    notes: str|None = Field(default=None,max_length=2000)

router=APIRouter(prefix='/auth',tags=['Authentication'])
ROLES={'CUSTOMER':'مشتری','SHOPKEEPER':'مغازه‌دار','SUPPLIER':'تأمین‌کننده','SUPPLIER_ADMIN':'مدیر تأمین‌کننده','STAFF':'کارشناس','ADMIN':'مدیر سیستم','SUPER_ADMIN':'مدیر ارشد'}
@router.get('/roles',response_model=list[RoleRegisterOut])
async def roles():
    return [{'role':k,'label':v,'description':('حساب خرید و استعلام قطعات' if k=='CUSTOMER' else 'مدیریت فروشگاه مستقل و عرضه مستقیم قطعات' if k=='SHOPKEEPER' else 'حساب حرفه‌ای تامین و فروش قطعات' if k=='SUPPLIER' else 'مدیریت شرکت و کارکنان تامین‌کننده' if k=='SUPPLIER_ADMIN' else 'عملیات و پشتیبانی داخلی' if k=='STAFF' else 'مدیریت پلتفرم' if k=='ADMIN' else 'کنترل کامل سیستم')} for k,v in ROLES.items() if k in ('CUSTOMER','SUPPLIER','SHOPKEEPER')]
@router.post('/register',response_model=TokenOut)
async def register(data:RegisterIn,request:Request,db:AsyncSession=Depends(get_db)):
    await check_limit(request,'register',10,60)
    if await db.scalar(select(User).where(User.phone==data.phone)): raise HTTPException(409,'این شماره قبلاً ثبت شده است')
    if data.role == 'SHOPKEEPER': raise HTTPException(422,'برای ساخت حساب مغازه‌دار از فرم «فروشگاهت رو بساز» استفاده کنید')
    role=data.role if data.role in ('CUSTOMER','SUPPLIER') else 'CUSTOMER'
    u=User(phone=data.phone.strip(),full_name=data.full_name.strip(),password_hash=hash_password(data.password),role=role);db.add(u);await db.flush()
    if role == 'SUPPLIER':
        supplier = await db.scalar(select(Supplier).where(Supplier.phone == u.phone))
        if supplier and supplier.owner_user_id is None:
            supplier.owner_user_id = u.id
        else:
            db.add(Supplier(name=f'{u.full_name} - {u.phone}', city='', verified=False, rating=0, delivery_days=0, phone=u.phone, description='پروفایل اولیه تأمین‌کننده؛ تکمیل اطلاعات شرکت در مرحله بعد.', owner_user_id=u.id))
    db.add(AuditLog(user_id=u.id,action='REGISTER',resource='USER',ip=request.client.host if request.client else '',user_agent=request.headers.get('user-agent','')));await db.commit()
    return TokenOut(access_token=make_access(str(u.id),u.role),refresh_token=make_refresh(str(u.id)))
@router.post('/login',response_model=TokenOut)
async def login(data:LoginIn,request:Request,db:AsyncSession=Depends(get_db)):
    await check_limit(request,'login',20,60);u=await db.scalar(select(User).where(User.phone==data.phone.strip()))
    if not u or not verify_password(data.password,u.password_hash):raise HTTPException(401,'شماره موبایل یا رمز عبور صحیح نیست')
    if not u.is_active or getattr(u,'account_status','ACTIVE')!='ACTIVE':raise HTTPException(403,'حساب کاربری شما غیرفعال یا تعلیق شده است؛ با پشتیبانی تماس بگیرید')
    return TokenOut(access_token=make_access(str(u.id),u.role),refresh_token=make_refresh(str(u.id)))
@router.post('/refresh',response_model=TokenOut)
async def refresh(data:RefreshIn,db:AsyncSession=Depends(get_db)):
    try:p=decode_refresh(data.refresh_token)
    except Exception:raise HTTPException(401,'Refresh token نامعتبر یا منقضی شده است')
    u=await db.scalar(select(User).where(User.id==int(p['sub']),User.is_active==True))
    if not u:raise HTTPException(401,'کاربر فعال نیست')
    return TokenOut(access_token=make_access(str(u.id),u.role),refresh_token=make_refresh(str(u.id)))
@router.get('/me',response_model=UserOut)
async def me(user=Depends(current_user)):return user

@router.put('/me',response_model=UserOut)
async def update_me(data:ProfileUpdateIn,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    changes=data.model_dump(exclude_unset=True)
    if not changes:
        return user
    for field,value in changes.items():
        if isinstance(value,str):
            value=value.strip()
        if field=='full_name' and (not value or len(value)<2):
            raise HTTPException(422,'نام و نام خانوادگی باید حداقل دو نویسه داشته باشد')
        if field=='email':
            value=value or None
            if value and ('@' not in value or value.startswith('@') or value.endswith('@')):
                raise HTTPException(422,'آدرس ایمیل معتبر نیست')
            if value:
                existing=await db.scalar(select(User).where(User.email==value,User.id!=user.id))
                if existing:
                    raise HTTPException(409,'این ایمیل قبلاً برای حساب دیگری ثبت شده است')
        setattr(user,field,value)
    await db.commit()
    await db.refresh(user)
    return user

@router.post('/logout')
async def logout():return {'ok':True,'message':'خروج انجام شد'}
