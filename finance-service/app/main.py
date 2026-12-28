import hashlib, hmac, json, time
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import secrets
from .config import settings
from .db import SessionLocal
from .models import IntegrationEvent, JournalEntry, LedgerAccount, PartnerContract, Settlement
from .ledger import post_entry, LedgerError

app=FastAPI(title=settings.service_name,version="1.0.0")
app.add_middleware(CORSMiddleware,allow_origins=[x.strip() for x in settings.allowed_origins.split(",") if x.strip()],allow_credentials=True,allow_methods=["GET","POST"],allow_headers=["Authorization","Content-Type","X-Statour-Timestamp","X-Statour-Signature","Idempotency-Key"])

security=HTTPBearer(auto_error=False)

def require_admin(credentials:HTTPAuthorizationCredentials|None=Depends(security)):
    if credentials is None or credentials.scheme.lower()!="bearer" or not secrets.compare_digest(credentials.credentials,settings.finance_admin_token):
        raise HTTPException(401,"Finance administrator authentication required")
    return True

def db_session():
    db=SessionLocal()
    try: yield db
    finally: db.close()

@app.get("/health")
def health(): return {"status":"ok","service":"finance"}

@app.get("/api/v1/finance/overview")
def overview(_:bool=Depends(require_admin),db:Session=Depends(db_session)):
    entries=db.scalar(select(func.count(JournalEntry.id))) or 0
    accounts=db.scalar(select(func.count(LedgerAccount.id)).where(LedgerAccount.is_active.is_(True))) or 0
    pending=db.scalar(select(func.count(Settlement.id)).where(Settlement.status=="PENDING")) or 0
    return {"journal_entries":entries,"active_accounts":accounts,"pending_settlements":pending,"currency":"IRR","ledger":"double-entry"}

@app.post("/api/v1/integrations/statour/events",status_code=202)
async def receive_event(request:Request,x_statour_timestamp:str=Header(...),x_statour_signature:str=Header(...),db:Session=Depends(db_session)):
    raw=await request.body()
    try: timestamp=int(x_statour_timestamp)
    except ValueError: raise HTTPException(401,"Invalid timestamp")
    if abs(int(time.time())-timestamp)>300: raise HTTPException(401,"Expired request")
    expected=hmac.new(settings.integration_secret.encode(),x_statour_timestamp.encode()+b"."+raw,hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected,x_statour_signature): raise HTTPException(401,"Invalid signature")
    try: payload=json.loads(raw)
    except Exception: raise HTTPException(400,"Invalid JSON")
    event_id=str(payload.get("event_id"," ")).strip(); event_type=str(payload.get("event_type"," ")).strip()
    if not event_id or not event_type: raise HTTPException(422,"event_id and event_type are required")
    existing=db.scalar(select(IntegrationEvent).where(IntegrationEvent.event_id==event_id))
    if existing: return {"accepted":True,"duplicate":True,"event_id":event_id}
    db.add(IntegrationEvent(event_id=event_id,event_type=event_type,payload=payload)); db.commit()
    return {"accepted":True,"duplicate":False,"event_id":event_id}

@app.post("/api/v1/ledger/journal-entries")
def create_journal(payload:dict,_:bool=Depends(require_admin),db:Session=Depends(db_session)):
    try:
        entry=post_entry(db,reference=payload["reference"],source=payload["source"],source_id=payload["source_id"],description=payload.get("description",""),lines=payload["lines"])
        db.commit(); return {"id":entry.id,"reference":entry.reference,"status":entry.status.value}
    except (KeyError,LedgerError) as exc:
        db.rollback(); raise HTTPException(422,str(exc))
    except Exception:
        db.rollback(); raise

@app.get("/api/v1/ledger/accounts")
def list_accounts(_:bool=Depends(require_admin),db:Session=Depends(db_session)):
    return [{"id":x.id,"code":x.code,"name":x.name,"type":x.account_type.value,"currency":x.currency} for x in db.scalars(select(LedgerAccount).order_by(LedgerAccount.code))]

@app.post("/api/v1/partners/contracts")
def create_contract(payload:dict,_:bool=Depends(require_admin),db:Session=Depends(db_session)):
    bps=int(payload.get("commission_bps",-1)); fixed=int(payload.get("fixed_fee_rial",0))
    if not payload.get("partner_id") or not payload.get("name") or not 0<=bps<=10000 or fixed<0: raise HTTPException(422,"Invalid contract")
    item=PartnerContract(partner_id=payload["partner_id"],name=payload["name"],commission_bps=bps,fixed_fee_rial=fixed)
    db.add(item); db.commit(); db.refresh(item)
    return {"id":item.id,"partner_id":item.partner_id,"commission_bps":item.commission_bps,"active":item.active}

@app.get("/api/v1/partners/contracts")
def list_contracts(_:bool=Depends(require_admin),db:Session=Depends(db_session)):
    return [{"id":x.id,"partner_id":x.partner_id,"name":x.name,"commission_bps":x.commission_bps,"fixed_fee_rial":x.fixed_fee_rial,"active":x.active} for x in db.scalars(select(PartnerContract).order_by(PartnerContract.id.desc()))]

@app.get("/api/v1/settlements")
def list_settlements(_:bool=Depends(require_admin),db:Session=Depends(db_session)):
    return [{"id":x.id,"partner_id":x.partner_id,"amount_rial":x.amount_rial,"status":x.status.value,"destination_ref":x.destination_ref} for x in db.scalars(select(Settlement).order_by(Settlement.id.desc()))]

app.mount("/", StaticFiles(directory="/app/portal", html=True), name="finance-portal")
