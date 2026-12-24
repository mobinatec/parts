import hashlib, hmac, secrets, re
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, or_, text
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import get_db
from ..models import User, AuditLog, Supplier
from ..schemas import UserOut
from ..core.security import hash_password, verify_password, make_access, make_refresh, decode_refresh
from ..core.rate_limit import check_limit
from ..core.deps import current_user
from ..integrations import send_sms_event, get_plugin
from ..config import settings

class ProfileUpdateIn(BaseModel):
    full_name: str|None = Field(default=None,min_length=2,max_length=120)
    email: str|None = Field(default=None,max_length=254)
    company_name: str|None = Field(default=None,max_length=180)
    city: str|None = Field(default=None,max_length=100)
    address: str|None = Field(default=None,max_length=2000)
    postal_code: str|None = Field(default=None,max_length=20)
    notes: str|None = Field(default=None,max_length=2000)

class RegisterPayload(BaseModel):
    phone: str = Field(min_length=10,max_length=20)
    full_name: str = Field(min_length=2,max_length=120)
    password: str = Field(min_length=8,max_length=128)
    role: str = 'CUSTOMER'
    email: str|None = Field(default=None,max_length=254)
    username: str|None = Field(default=None,min_length=3,max_length=40)

class LoginPayload(BaseModel):
    phone: str
    password: str

class OtpSendPayload(BaseModel):
    phone: str = Field(min_length=10,max_length=20)

class OtpVerifyPayload(BaseModel):
    phone: str = Field(min_length=10,max_length=20)
    code: str = Field(min_length=6,max_length=6)
    full_name: str|None = Field(default=None,min_length=2,max_length=120)
    role: str = 'CUSTOMER'

class PasswordResetRequestPayload(BaseModel):
    phone: str = Field(min_length=10,max_length=20)

class PasswordResetConfirmPayload(BaseModel):
    phone: str = Field(min_length=10,max_length=20)
    code: str = Field(min_length=6,max_length=6)
    new_password: str = Field(min_length=8,max_length=128)

router=APIRouter(prefix='/auth',tags=['Authentication'])
ROLES={'CUSTOMER':'مشتری','SHOPKEEPER':'مغازه‌دار','SUPPLIER':'تأمین‌کننده','WORKSHOP':'تعمیرکار','SUPPLIER_ADMIN':'مدیر تأمین‌کننده','STAFF':'کارشناس','ADMIN':'مدیر سیستم','SUPER_ADMIN':'مدیر ارشد'}
PUBLIC_ROLES={'CUSTOMER','SUPPLIER','SHOPKEEPER','WORKSHOP'}

def normalize_phone(value:str)->str:
    digits=str(value or '').strip()
    for a,b in zip('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789'): digits=digits.replace(a,b)
    digits=re.sub(r'[\s()-]','',digits)
    if digits.startswith('+98'): digits='0'+digits[3:]
    elif digits.startswith('0098'): digits='0'+digits[4:]
    return digits

def otp_digest(phone,code):
    return hmac.new(settings.jwt_secret.encode(),f'{phone}:{code}'.encode(),hashlib.sha256).hexdigest()

def password_reset_digest(phone,code):
    return hmac.new(settings.jwt_secret.encode(),f'password-reset:{phone}:{code}'.encode(),hashlib.sha256).hexdigest()

async def is_native_smsir_sandbox(request:Request,db:AsyncSession)->bool:
    # Capacitor's Android WebView user-agent includes the standard "; wv" marker.
    user_agent=request.headers.get('user-agent','').lower()
    if 'android' not in user_agent or 'wv' not in user_agent:
        return False
    active=await get_plugin(db,'sms_active')
    if not active['enabled'] or str(active['config'].get('provider') or '').lower()!='smsir':
        return False
    smsir=await get_plugin(db,'smsir')
    return bool(smsir['enabled'] and smsir['config'].get('sandbox_mode',True))

@router.get('/roles')
async def roles():
    return [{'role':k,'label':v,'description':('حساب خرید و استعلام قطعات' if k=='CUSTOMER' else 'مدیریت فروشگاه مستقل و عرضه مستقیم قطعات' if k=='SHOPKEEPER' else 'حساب حرفه‌ای تأمین و فروش قطعات' if k=='SUPPLIER' else 'حساب تعمیرگاه و خدمات تعمیر خودرو' if k=='WORKSHOP' else 'مدیریت شرکت و کارکنان تأمین‌کننده' if k=='SUPPLIER_ADMIN' else 'عملیات و پشتیبانی داخلی' if k=='STAFF' else 'مدیریت پلتفرم' if k=='ADMIN' else 'کنترل کامل سیستم')} for k,v in ROLES.items() if k in PUBLIC_ROLES]

@router.post('/send-otp')
async def send_login_otp(data:OtpSendPayload,request:Request,db:AsyncSession=Depends(get_db)):
    await check_limit(request,'otp-send',4,300)
    phone=normalize_phone(data.phone)
    if not re.fullmatch(r'09\d{9}',phone): raise HTTPException(422,'شماره موبایل معتبر نیست')
    sandbox_login=await is_native_smsir_sandbox(request,db)
    code='123456' if sandbox_login else f'{secrets.randbelow(1000000):06d}'
    try:
        await send_sms_event(db,phone,'otp',{'code':code},f'کد ورود استاتور: {code}\nاین کد تا ۵ دقیقه معتبر است. اگر شما درخواست نداده‌اید، این پیام را نادیده بگیرید.')
    except Exception as exc:
        raise HTTPException(502,str(exc) or 'ارسال پیامک انجام نشد')
    await db.execute(text("""
        INSERT INTO auth_otp_codes(phone,code_hash,expires_at,attempts,created_at)
        VALUES(:phone,:digest,:expires,0,NOW())
        ON CONFLICT(phone) DO UPDATE SET code_hash=EXCLUDED.code_hash,expires_at=EXCLUDED.expires_at,attempts=0,created_at=NOW()
    """),{'phone':phone,'digest':otp_digest(phone,code),'expires':datetime.now(timezone.utc)+timedelta(minutes=5)})
    await db.commit()
    return {'sent':True,'expires_in':300,'destination':phone[-4:]}

@router.post('/verify-otp')
async def verify_login_otp(data:OtpVerifyPayload,request:Request,db:AsyncSession=Depends(get_db)):
    await check_limit(request,'otp-verify',10,300)
    phone=normalize_phone(data.phone)
    row=(await db.execute(text('SELECT code_hash,expires_at,attempts FROM auth_otp_codes WHERE phone=:phone'),{'phone':phone})).mappings().first()
    if not row: raise HTTPException(400,'ابتدا کد پیامکی را درخواست کنید')
    if int(row['attempts'] or 0)>=5: raise HTTPException(429,'تعداد تلاش بیش از حد مجاز است؛ کد جدید درخواست کنید')
    if row['expires_at']<datetime.now(timezone.utc):
        await db.execute(text('DELETE FROM auth_otp_codes WHERE phone=:phone'),{'phone':phone});await db.commit()
        raise HTTPException(400,'کد پیامکی منقضی شده است')
    if not hmac.compare_digest(str(row['code_hash']),otp_digest(phone,data.code)):
        await db.execute(text('UPDATE auth_otp_codes SET attempts=attempts+1 WHERE phone=:phone'),{'phone':phone});await db.commit()
        raise HTTPException(400,'کد تأیید صحیح نیست')
    user=await db.scalar(select(User).where(User.phone==phone))
    is_new=user is None
    if not user:
        if not data.full_name:
            return {'verified':True,'needs_registration':True}
        if len(data.full_name.strip())<2: raise HTTPException(422,'برای تکمیل ثبت‌نام نام و نام خانوادگی را وارد کنید')
        role=data.role if data.role in PUBLIC_ROLES else 'CUSTOMER'
        user=User(phone=phone,full_name=data.full_name.strip(),password_hash=hash_password(secrets.token_urlsafe(32)),role=role)
        db.add(user);await db.flush()
        if role=='SUPPLIER':
            supplier=await db.scalar(select(Supplier).where(Supplier.phone==phone))
            if supplier and supplier.owner_user_id is None: supplier.owner_user_id=user.id
            else: db.add(Supplier(name=f'{user.full_name} - {phone}',city='',verified=False,rating=0,delivery_days=0,phone=phone,description='پروفایل اولیه تأمین‌کننده؛ تکمیل اطلاعات شرکت در مرحله بعد.',owner_user_id=user.id))
        db.add(AuditLog(user_id=user.id,action='REGISTER_OTP',resource='USER',ip=request.client.host if request.client else '',user_agent=request.headers.get('user-agent','')))
    elif not user.is_active or getattr(user,'account_status','ACTIVE')!='ACTIVE':
        raise HTTPException(403,'حساب کاربری شما غیرفعال یا تعلیق شده است؛ با پشتیبانی تماس بگیرید')
    await db.execute(text('DELETE FROM auth_otp_codes WHERE phone=:phone'),{'phone':phone})
    await db.commit()
    return {'access_token':make_access(str(user.id),user.role),'refresh_token':make_refresh(str(user.id)),'token_type':'bearer','is_new':is_new}

@router.post('/register')
async def register(data:RegisterPayload,request:Request,db:AsyncSession=Depends(get_db)):
    await check_limit(request,'register',10,60)
    phone=normalize_phone(data.phone)
    if await db.scalar(select(User).where(User.phone==phone)): raise HTTPException(409,'این شماره قبلاً ثبت شده است')
    role=data.role if data.role in PUBLIC_ROLES else 'CUSTOMER'
    email=(data.email or '').strip().lower() or None
    username=(data.username or '').strip().lower() or None
    if email and await db.scalar(select(User).where(User.email==email)): raise HTTPException(409,'این ایمیل قبلاً ثبت شده است')
    if username and await db.scalar(select(User).where(User.username==username)): raise HTTPException(409,'این نام کاربری قبلاً ثبت شده است')
    u=User(phone=phone,full_name=data.full_name.strip(),password_hash=hash_password(data.password),role=role,email=email,username=username);db.add(u);await db.flush()
    if role=='SUPPLIER':
        supplier=await db.scalar(select(Supplier).where(Supplier.phone==u.phone))
        if supplier and supplier.owner_user_id is None: supplier.owner_user_id=u.id
        else: db.add(Supplier(name=f'{u.full_name} - {u.phone}',city='',verified=False,rating=0,delivery_days=0,phone=u.phone,description='پروفایل اولیه تأمین‌کننده؛ تکمیل اطلاعات شرکت در مرحله بعد.',owner_user_id=u.id))
    db.add(AuditLog(user_id=u.id,action='REGISTER',resource='USER',ip=request.client.host if request.client else '',user_agent=request.headers.get('user-agent','')));await db.commit()
    return {'access_token':make_access(str(u.id),u.role),'refresh_token':make_refresh(str(u.id)),'token_type':'bearer'}

@router.post('/login')
async def login(data:LoginPayload,request:Request,db:AsyncSession=Depends(get_db)):
    await check_limit(request,'login',20,60)
    identifier=data.phone.strip()
    user=await db.scalar(select(User).where(or_(User.phone==normalize_phone(identifier),User.email==identifier.lower(),User.username==identifier.lower())))
    if not user or not verify_password(data.password,user.password_hash): raise HTTPException(401,'شماره موبایل، ایمیل، نام کاربری یا رمز عبور صحیح نیست')
    if not user.is_active or getattr(user,'account_status','ACTIVE')!='ACTIVE': raise HTTPException(403,'حساب کاربری شما غیرفعال یا تعلیق شده است؛ با پشتیبانی تماس بگیرید')
    return {'access_token':make_access(str(user.id),user.role),'refresh_token':make_refresh(str(user.id)),'token_type':'bearer'}

@router.post('/password-reset/request')
async def request_password_reset(data:PasswordResetRequestPayload,request:Request,db:AsyncSession=Depends(get_db)):
    await check_limit(request,'password-reset-request',4,300)
    phone=normalize_phone(data.phone)
    if not re.fullmatch(r'09\\d{9}',phone): raise HTTPException(422,'شماره موبایل معتبر نیست')
    user=await db.scalar(select(User).where(User.phone==phone,User.is_active.is_(True)))
    # Do not disclose whether a phone number belongs to an account.
    if user and getattr(user,'account_status','ACTIVE')=='ACTIVE':
        code=f'{secrets.randbelow(1000000):06d}'
        try:
            await send_sms_event(db,phone,'password_reset',{'code':code},
                f'کد بازیابی رمز عبور استاتور: {code}؛ این کد تا ۵ دقیقه معتبر است.')
        except Exception as exc:
            raise HTTPException(502,str(exc) or 'ارسال پیامک بازیابی انجام نشد')
        await db.execute(text("""
            INSERT INTO auth_otp_codes(phone,code_hash,expires_at,attempts,created_at)
            VALUES(:phone,:digest,:expires,0,NOW())
            ON CONFLICT(phone) DO UPDATE SET code_hash=EXCLUDED.code_hash,expires_at=EXCLUDED.expires_at,attempts=0,created_at=NOW()
        """),{'phone':phone,'digest':password_reset_digest(phone,code),'expires':datetime.now(timezone.utc)+timedelta(minutes=5)})
        await db.commit()
    return {'sent':True,'message':'اگر این شماره در استاتور ثبت شده باشد، کد بازیابی ارسال می‌شود.','expires_in':300}

@router.post('/password-reset/confirm')
async def confirm_password_reset(data:PasswordResetConfirmPayload,request:Request,db:AsyncSession=Depends(get_db)):
    await check_limit(request,'password-reset-confirm',8,300)
    phone=normalize_phone(data.phone)
    row=(await db.execute(text('SELECT code_hash,expires_at,attempts FROM auth_otp_codes WHERE phone=:phone'),{'phone':phone})).mappings().first()
    if not row: raise HTTPException(400,'ابتدا درخواست کد بازیابی کنید')
    if int(row['attempts'] or 0)>=5: raise HTTPException(429,'تعداد تلاش بیش از حد مجاز است؛ کد جدید درخواست کنید')
    if row['expires_at']<datetime.now(timezone.utc):
        await db.execute(text('DELETE FROM auth_otp_codes WHERE phone=:phone'),{'phone':phone});await db.commit()
        raise HTTPException(400,'کد بازیابی منقضی شده است')
    if not hmac.compare_digest(str(row['code_hash']),password_reset_digest(phone,data.code)):
        await db.execute(text('UPDATE auth_otp_codes SET attempts=attempts+1 WHERE phone=:phone'),{'phone':phone});await db.commit()
        raise HTTPException(400,'کد بازیابی صحیح نیست')
    user=await db.scalar(select(User).where(User.phone==phone,User.is_active.is_(True)))
    if not user or getattr(user,'account_status','ACTIVE')!='ACTIVE':
        raise HTTPException(400,'حساب کاربری فعال پیدا نشد')
    user.password_hash=hash_password(data.new_password)
    await db.execute(text('DELETE FROM auth_otp_codes WHERE phone=:phone'),{'phone':phone})
    await db.commit()
    return {'success':True,'message':'رمز عبور با موفقیت تغییر کرد.'}

@router.post('/refresh')
async def refresh(data:dict,db:AsyncSession=Depends(get_db)):
    try:p=decode_refresh(data['refresh_token'])
    except Exception:raise HTTPException(401,'Refresh token نامعتبر یا منقضی شده است')
    u=await db.scalar(select(User).where(User.id==int(p['sub']),User.is_active==True))
    if not u:raise HTTPException(401,'کاربر فعال نیست')
    return {'access_token':make_access(str(u.id),u.role),'refresh_token':make_refresh(str(u.id)),'token_type':'bearer'}

@router.get('/me',response_model=UserOut)
async def me(user=Depends(current_user)):return user

@router.put('/me',response_model=UserOut)
async def update_me(data:ProfileUpdateIn,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    changes=data.model_dump(exclude_unset=True)
    if not changes:return user
    for field,value in changes.items():
        if isinstance(value,str):value=value.strip()
        if field=='full_name' and (not value or len(value)<2):raise HTTPException(422,'نام و نام خانوادگی باید حداقل دو نویسه داشته باشد')
        if field=='email':
            value=value.lower() if value else None
            if value and ('@' not in value or value.startswith('@') or value.endswith('@')):raise HTTPException(422,'آدرس ایمیل معتبر نیست')
            if value:
                existing=await db.scalar(select(User).where(User.email==value,User.id!=user.id))
                if existing:raise HTTPException(409,'این ایمیل قبلاً برای حساب دیگری ثبت شده است')
        setattr(user,field,value)
    await db.commit();await db.refresh(user);return user

@router.post('/logout')
async def logout():return {'ok':True,'message':'خروج انجام شد'}
