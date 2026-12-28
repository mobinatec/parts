import hashlib, hmac, json, time
from datetime import datetime, timezone, timedelta
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, func, case
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import secrets
from .config import settings
from .db import SessionLocal
from .models import IntegrationEvent, JournalEntry, JournalLine, LedgerAccount, PartnerContract, Settlement, AccountType, EntryStatus, PayoutStatus, FinanceAdminUser, FinanceAdminSession
from .ledger import post_entry, LedgerError

if settings.environment.lower() == "production" and (len(settings.finance_admin_token) < 32 or settings.finance_admin_token.startswith("configure-") or len(settings.integration_secret) < 32 or settings.integration_secret.startswith("configure-")):
    raise RuntimeError("Finance production secrets are missing or too weak")

app=FastAPI(title=settings.service_name,version="1.1.0",docs_url=None if settings.environment.lower()=="production" else "/docs",redoc_url=None)
app.add_middleware(CORSMiddleware,allow_origins=[x.strip() for x in settings.allowed_origins.split(",") if x.strip()],allow_credentials=False,allow_methods=["GET","POST"],allow_headers=["Authorization","Content-Type","X-Statour-Timestamp","X-Statour-Signature","Idempotency-Key"])

security=HTTPBearer(auto_error=False)

def db_session():
    db=SessionLocal()
    try:
        yield db
    finally:
        db.close()

def _token_hash(value:str)->str:
    return hashlib.sha256(value.encode()).hexdigest()

def _password_hash(password:str)->str:
    salt=secrets.token_bytes(16)
    digest=hashlib.pbkdf2_hmac("sha256",password.encode(),salt,310000)
    return salt.hex()+":"+digest.hex()

def _password_matches(password:str,stored:str)->bool:
    try:
        salt_hex,digest_hex=stored.split(":",1)
        actual=hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt_hex),310000).hex()
        return hmac.compare_digest(actual,digest_hex)
    except Exception:
        return False

def require_admin(request:Request,credentials:HTTPAuthorizationCredentials|None=Depends(security),db:Session=Depends(db_session)):
    token=(credentials.credentials if credentials and credentials.scheme.lower()=="bearer" else request.cookies.get("finance_session",""))
    if not token:
        raise HTTPException(401,"ورود به سامانه الزامی است")
    if credentials and secrets.compare_digest(token,settings.finance_admin_token):
        if (db.scalar(select(func.count(FinanceAdminUser.id))) or 0)==0:
            return True
        raise HTTPException(401,"کلید راه‌اندازی پس از ساخت حساب مدیر دیگر قابل استفاده نیست")
    session=db.scalar(select(FinanceAdminSession).where(FinanceAdminSession.token_hash==_token_hash(token)))
    if not session or session.expires_at < datetime.now(timezone.utc):
        raise HTTPException(401,"نشست شما منقضی شده است؛ دوباره وارد شوید")
    user=db.get(FinanceAdminUser,session.user_id)
    if not user or not user.is_active:
        raise HTTPException(401,"حساب کاربری غیرفعال است")
    request.state.finance_user=user
    return True

def entry_json(x):
    return {"id":x.id,"reference":x.reference,"source":x.source,"source_id":x.source_id,"description":x.description,"currency":x.currency,"status":x.status.value,"reversal_of_id":x.reversal_of_id,"created_at":x.created_at.isoformat(),"lines":[{"account_id":l.account_id,"debit":l.debit,"credit":l.credit,"memo":l.memo} for l in x.lines]}

@app.get("/api/v1/auth/status")
def auth_status(db:Session=Depends(db_session)):
    return {"initialized":(db.scalar(select(func.count(FinanceAdminUser.id))) or 0)>0}

@app.post("/api/v1/auth/bootstrap")
def bootstrap_admin(payload:dict,credentials:HTTPAuthorizationCredentials|None=Depends(security),db:Session=Depends(db_session)):
    if not credentials or credentials.scheme.lower()!="bearer" or not secrets.compare_digest(credentials.credentials,settings.finance_admin_token):
        raise HTTPException(401,"کلید راه‌اندازی معتبر نیست")
    if db.scalar(select(func.count(FinanceAdminUser.id))):
        raise HTTPException(409,"حساب مدیر قبلاً ساخته شده است")
    username=str(payload.get("username","")).strip().lower()
    password=str(payload.get("password",""))
    if len(username)<3 or len(password)<12:
        raise HTTPException(422,"نام کاربری حداقل ۳ و رمز عبور حداقل ۱۲ نویسه باشد")
    user=FinanceAdminUser(username=username,password_hash=_password_hash(password),role="ADMIN")
    db.add(user); db.commit()
    return {"created":True,"message":"حساب مدیر ساخته شد؛ اکنون با نام کاربری و رمز عبور وارد شوید"}

@app.post("/api/v1/auth/login")
def login(payload:dict,response:Response,db:Session=Depends(db_session)):
    username=str(payload.get("username","")).strip().lower()
    password=str(payload.get("password",""))
    user=db.scalar(select(FinanceAdminUser).where(FinanceAdminUser.username==username,FinanceAdminUser.is_active.is_(True)))
    if not user or not _password_matches(password,user.password_hash):
        raise HTTPException(401,"نام کاربری یا رمز عبور صحیح نیست")
    raw=secrets.token_urlsafe(48)
    db.add(FinanceAdminSession(user_id=user.id,token_hash=_token_hash(raw),expires_at=datetime.now(timezone.utc)+timedelta(days=14)))
    db.commit()
    response.set_cookie("finance_session",raw,httponly=True,secure=True,samesite="strict",max_age=14*24*3600,path="/")
    return {"authenticated":True,"username":user.username,"role":user.role}

@app.post("/api/v1/auth/logout")
def logout(request:Request,response:Response,db:Session=Depends(db_session)):
    raw=request.cookies.get("finance_session","")
    if raw:
        session=db.scalar(select(FinanceAdminSession).where(FinanceAdminSession.token_hash==_token_hash(raw)))
        if session:
            db.delete(session); db.commit()
    response.delete_cookie("finance_session",path="/")
    return {"logged_out":True}

@app.get("/health")
def health():
    return {"status":"ok","service":"finance"}

@app.get("/api/v1/finance/overview")
def overview(_:bool=Depends(require_admin),db:Session=Depends(db_session)):
    entries=db.scalar(select(func.count(JournalEntry.id))) or 0
    accounts=db.scalar(select(func.count(LedgerAccount.id)).where(LedgerAccount.is_active.is_(True))) or 0
    pending=db.scalar(select(func.count(Settlement.id)).where(Settlement.status==PayoutStatus.PENDING)) or 0
    contracts=db.scalar(select(func.count(PartnerContract.id)).where(PartnerContract.active.is_(True))) or 0
    debit=db.scalar(select(func.coalesce(func.sum(JournalLine.debit),0))) or 0
    credit=db.scalar(select(func.coalesce(func.sum(JournalLine.credit),0))) or 0
    return {"journal_entries":entries,"active_accounts":accounts,"pending_settlements":pending,"active_contracts":contracts,"total_debit_rial":int(debit),"total_credit_rial":int(credit),"ledger_balanced":debit==credit,"currency":"IRR","live_payouts_enabled":False}

@app.get("/api/v1/ledger/accounts")
def list_accounts(_:bool=Depends(require_admin),db:Session=Depends(db_session)):
    rows=db.execute(select(LedgerAccount.id,LedgerAccount.code,LedgerAccount.name,LedgerAccount.account_type,LedgerAccount.currency,LedgerAccount.is_active).order_by(LedgerAccount.code)).all()
    balances=db.execute(select(JournalLine.account_id,func.coalesce(func.sum(JournalLine.debit-JournalLine.credit),0)).join(JournalEntry).where(JournalEntry.status==EntryStatus.POSTED).group_by(JournalLine.account_id)).all()
    b={k:int(v) for k,v in balances}
    return [{"id":x.id,"code":x.code,"name":x.name,"type":x.account_type.value,"currency":x.currency,"active":x.is_active,"balance_rial":b.get(x.id,0)} for x in rows]

@app.post("/api/v1/ledger/accounts")
def create_account(payload:dict,_:bool=Depends(require_admin),db:Session=Depends(db_session)):
    try:
        code=str(payload["code"]).strip(); name=str(payload["name"]).strip(); kind=AccountType(payload["account_type"])
        currency=str(payload.get("currency","IRR")).upper()
        if not code or not name or len(currency)!=3: raise ValueError()
        item=LedgerAccount(code=code,name=name,account_type=kind,currency=currency,is_active=True)
        db.add(item); db.commit(); db.refresh(item)
        return {"id":item.id,"code":item.code,"name":item.name,"type":item.account_type.value}
    except (KeyError,ValueError):
        db.rollback(); raise HTTPException(422,"Invalid account payload")
    except IntegrityError:
        db.rollback(); raise HTTPException(409,"Account code already exists")

@app.get("/api/v1/ledger/journal-entries")
def list_journals(limit:int=100,offset:int=0,_:bool=Depends(require_admin),db:Session=Depends(db_session)):
    limit=max(1,min(limit,250)); offset=max(0,offset)
    rows=db.scalars(select(JournalEntry).order_by(JournalEntry.id.desc()).offset(offset).limit(limit)).all()
    return [entry_json(x) for x in rows]

@app.post("/api/v1/ledger/journal-entries",status_code=201)
def create_journal(payload:dict,_:bool=Depends(require_admin),db:Session=Depends(db_session)):
    try:
        entry=post_entry(db,reference=str(payload["reference"]),source=str(payload["source"]),source_id=str(payload["source_id"]),description=str(payload.get("description","")),lines=payload["lines"],currency=str(payload.get("currency","IRR")).upper())
        db.commit()
        return {"id":entry.id,"reference":entry.reference,"status":entry.status.value}
    except (KeyError,LedgerError,ValueError,TypeError) as exc:
        db.rollback(); raise HTTPException(422,str(exc))
    except IntegrityError:
        db.rollback(); raise HTTPException(409,"Duplicate journal reference or source event")

@app.post("/api/v1/ledger/journal-entries/{entry_id}/reverse",status_code=201)
def reverse_journal(entry_id:int,payload:dict,_:bool=Depends(require_admin),db:Session=Depends(db_session)):
    original=db.scalar(select(JournalEntry).where(JournalEntry.id==entry_id).with_for_update())
    if not original: raise HTTPException(404,"Journal entry not found")
    if original.status!=EntryStatus.POSTED: raise HTTPException(409,"Only posted entries can be reversed")
    lines=[{"account_id":x.account_id,"debit":x.credit,"credit":x.debit,"memo":"Reversal: "+x.memo} for x in original.lines]
    try:
        reversed_entry=post_entry(db,reference=str(payload.get("reference","")),source="REVERSAL",source_id=str(entry_id),description=str(payload.get("description","Reversal of "+original.reference)),lines=lines,currency=original.currency,reversal_of_id=original.id)
        original.status=EntryStatus.REVERSED
        db.commit()
        return {"id":reversed_entry.id,"reference":reversed_entry.reference,"reversal_of_id":original.id}
    except (LedgerError,ValueError) as exc:
        db.rollback(); raise HTTPException(422,str(exc))
    except IntegrityError:
        db.rollback(); raise HTTPException(409,"Duplicate reversal")

@app.get("/api/v1/partners/contracts")
def list_contracts(_:bool=Depends(require_admin),db:Session=Depends(db_session)):
    return [{"id":x.id,"partner_id":x.partner_id,"name":x.name,"commission_bps":x.commission_bps,"fixed_fee_rial":x.fixed_fee_rial,"active":x.active,"valid_from":x.valid_from.isoformat(),"valid_until":x.valid_until.isoformat() if x.valid_until else None} for x in db.scalars(select(PartnerContract).order_by(PartnerContract.id.desc()))]

@app.post("/api/v1/partners/contracts",status_code=201)
def create_contract(payload:dict,_:bool=Depends(require_admin),db:Session=Depends(db_session)):
    try:
        bps=int(payload.get("commission_bps",-1)); fixed=int(payload.get("fixed_fee_rial",0))
        partner=str(payload["partner_id"]).strip(); name=str(payload["name"]).strip()
        if not partner or not name or not 0<=bps<=10000 or fixed<0: raise ValueError()
        item=PartnerContract(partner_id=partner,name=name,commission_bps=bps,fixed_fee_rial=fixed)
        db.add(item); db.commit(); db.refresh(item)
        return {"id":item.id,"partner_id":item.partner_id,"commission_bps":item.commission_bps,"active":item.active}
    except (KeyError,ValueError,TypeError):
        db.rollback(); raise HTTPException(422,"Invalid contract")

@app.get("/api/v1/settlements")
def list_settlements(_:bool=Depends(require_admin),db:Session=Depends(db_session)):
    return [{"id":x.id,"partner_id":x.partner_id,"amount_rial":x.amount_rial,"status":x.status.value,"destination_ref":x.destination_ref,"created_at":x.created_at.isoformat()} for x in db.scalars(select(Settlement).order_by(Settlement.id.desc()))]

@app.post("/api/v1/settlements",status_code=201)
def request_settlement(payload:dict,idempotency_key:str|None=Header(default=None,alias="Idempotency-Key"),_:bool=Depends(require_admin),db:Session=Depends(db_session)):
    key=(idempotency_key or str(payload.get("idempotency_key",""))).strip()
    try:
        partner=str(payload["partner_id"]).strip(); amount=int(payload["amount_rial"]); destination=str(payload["destination_ref"]).strip()
        if not key or not partner or not destination or amount<=0: raise ValueError()
        existing=db.scalar(select(Settlement).where(Settlement.idempotency_key==key))
        if existing: return {"id":existing.id,"status":existing.status.value,"duplicate":True}
        item=Settlement(partner_id=partner,amount_rial=amount,destination_ref=destination,idempotency_key=key,status=PayoutStatus.PENDING)
        db.add(item); db.commit(); db.refresh(item)
        return {"id":item.id,"status":item.status.value,"live_payout":False}
    except (KeyError,ValueError,TypeError):
        db.rollback(); raise HTTPException(422,"Invalid settlement request")
    except IntegrityError:
        db.rollback(); existing=db.scalar(select(Settlement).where(Settlement.idempotency_key==key))
        if existing: return {"id":existing.id,"status":existing.status.value,"duplicate":True}
        raise HTTPException(409,"Duplicate idempotency key")

@app.post("/api/v1/integrations/statour/events",status_code=202)
async def receive_event(request:Request,x_statour_timestamp:str=Header(...),x_statour_signature:str=Header(...),db:Session=Depends(db_session)):
    raw=await request.body()
    if len(raw)>1_000_000: raise HTTPException(413,"Event payload too large")
    try: timestamp=int(x_statour_timestamp)
    except ValueError: raise HTTPException(401,"Invalid timestamp")
    if abs(int(time.time())-timestamp)>300: raise HTTPException(401,"Expired request")
    expected=hmac.new(settings.integration_secret.encode(),x_statour_timestamp.encode()+b"."+raw,hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected,x_statour_signature): raise HTTPException(401,"Invalid signature")
    try: payload=json.loads(raw)
    except Exception: raise HTTPException(400,"Invalid JSON")
    if not isinstance(payload,dict): raise HTTPException(422,"Event must be a JSON object")
    event_id=str(payload.get("event_id","")).strip(); event_type=str(payload.get("event_type","")).strip()
    if not event_id or not event_type: raise HTTPException(422,"event_id and event_type are required")
    if len(event_id)>120 or len(event_type)>100: raise HTTPException(422,"Event identifiers are too long")
    existing=db.scalar(select(IntegrationEvent).where(IntegrationEvent.event_id==event_id))
    if existing: return {"accepted":True,"duplicate":True,"event_id":event_id}
    db.add(IntegrationEvent(event_id=event_id,event_type=event_type,payload=payload))
    try: db.commit()
    except IntegrityError:
        db.rollback()
        return {"accepted":True,"duplicate":True,"event_id":event_id}
    return {"accepted":True,"duplicate":False,"event_id":event_id}

app.mount("/",StaticFiles(directory="/app/portal",html=True),name="finance-portal")
