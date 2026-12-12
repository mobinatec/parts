from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import get_db
from ..models import SupportTicket, SupportTicketMessage, User, Notification
from ..core.deps import current_user, require_roles, bearer
from ..core.security import decode_access

router=APIRouter(tags=['CRM & Support'])
MANAGERS=('ADMIN','SUPER_ADMIN','STAFF')
STATUSES={'NEW','OPEN','IN_PROGRESS','WAITING_CUSTOMER','RESOLVED','CLOSED'}
PRIORITIES={'LOW','NORMAL','HIGH','URGENT'}
CATEGORIES={'GENERAL','TECHNICAL','ACCOUNT','ORDER','SUPPLIER','BILLING','OTHER'}

def ticket_dict(t,last_message=''):
    return {'id':t.id,'ticket_number':t.ticket_number,'user_id':t.user_id,'assigned_to_id':t.assigned_to_id,
        'requester_name':t.requester_name,'requester_phone':t.requester_phone,'requester_email':t.requester_email,
        'subject':t.subject,'category':t.category,'status':t.status,'priority':t.priority,
        'first_response_due_at':t.first_response_due_at.isoformat() if t.first_response_due_at else None,
        'first_responded_at':t.first_responded_at.isoformat() if t.first_responded_at else None,
        'resolved_at':t.resolved_at.isoformat() if t.resolved_at else None,
        'last_activity_at':t.last_activity_at.isoformat() if t.last_activity_at else None,
        'created_at':t.created_at.isoformat() if t.created_at else None,'last_message':last_message}

async def ticket_messages(db,ticket_id,include_internal=False):
    q=select(SupportTicketMessage).where(SupportTicketMessage.ticket_id==ticket_id)
    if not include_internal:q=q.where(SupportTicketMessage.is_internal==False)
    rows=(await db.scalars(q.order_by(SupportTicketMessage.created_at,SupportTicketMessage.id))).all()
    return [{'id':m.id,'author_user_id':m.author_user_id,'author_name':m.author_name,'body':m.body,
        'is_internal':m.is_internal,'created_at':m.created_at.isoformat() if m.created_at else None} for m in rows]

async def latest_message(db,ticket_id):
    return await db.scalar(select(SupportTicketMessage.body).where(SupportTicketMessage.ticket_id==ticket_id,SupportTicketMessage.is_internal==False).order_by(SupportTicketMessage.id.desc()).limit(1)) or ''

@router.post('/support/tickets')
async def create_ticket(data:dict, creds:HTTPAuthorizationCredentials|None=Depends(bearer), db:AsyncSession=Depends(get_db)):
    name=str(data.get('name') or '').strip()[:120]
    phone=str(data.get('phone') or '').strip()[:24]
    subject=str(data.get('subject') or '').strip()[:180]
    body=str(data.get('message') or '').strip()
    email=str(data.get('email') or '').strip()[:254]
    category=str(data.get('category') or 'GENERAL').upper()
    if not name or not phone or len(phone)<8:raise HTTPException(422,'نام و شماره تماس معتبر الزامی است')
    if not subject or len(subject)<4:raise HTTPException(422,'موضوع باید حداقل ۴ نویسه باشد')
    if not body or len(body)<10:raise HTTPException(422,'شرح درخواست باید حداقل ۱۰ نویسه باشد')
    if category not in CATEGORIES:category='GENERAL'
    user=None
    if creds:
        try:
            token_data=decode_access(creds.credentials)
            user=await db.get(User,int(token_data['sub']))
            if user and not user.is_active:user=None
        except Exception:user=None
    if user:
        name=user.full_name or name
        phone=user.phone or phone
        email=user.email or email
    t=SupportTicket(user_id=user.id if user else None,requester_name=name,requester_phone=phone,
        requester_email=email,subject=subject,category=category,status='NEW',priority='NORMAL',
        first_response_due_at=datetime.utcnow()+timedelta(hours=24),last_activity_at=datetime.utcnow())
    db.add(t);await db.flush()
    t.ticket_number=f'ST-{t.id:07d}'
    db.add(SupportTicketMessage(ticket_id=t.id,author_user_id=user.id if user else None,author_name=name,body=body))
    await db.commit();await db.refresh(t)
    return {'ok':True,'ticket':ticket_dict(t,body),'message':'درخواست شما ثبت شد. شماره پیگیری را نگه دارید.'}

@router.get('/support/tickets/mine')
async def my_tickets(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(SupportTicket).where(SupportTicket.user_id==user.id).order_by(SupportTicket.last_activity_at.desc()))).all()
    return [ticket_dict(t,await latest_message(db,t.id)) for t in rows]

@router.get('/support/tickets/{ticket_id}')
async def get_my_ticket(ticket_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    t=await db.get(SupportTicket,ticket_id)
    if not t:raise HTTPException(404,'تیکت پیدا نشد')
    if t.user_id!=user.id and user.role not in MANAGERS:raise HTTPException(403,'دسترسی ندارید')
    return {'ticket':ticket_dict(t,await latest_message(db,t.id)),'messages':await ticket_messages(db,t.id,user.role in MANAGERS)}

@router.post('/support/tickets/{ticket_id}/reply')
async def customer_reply(ticket_id:int,data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    t=await db.get(SupportTicket,ticket_id)
    if not t:raise HTTPException(404,'تیکت پیدا نشد')
    manager=user.role in MANAGERS
    if t.user_id!=user.id and not manager:raise HTTPException(403,'دسترسی ندارید')
    if not manager and t.status in {'RESOLVED','CLOSED'}:raise HTTPException(409,'این تیکت بسته شده است؛ برای ادامه، درخواست جدید ثبت کنید')
    body=str(data.get('message') or '').strip()
    if len(body)<2:raise HTTPException(422,'متن پاسخ را وارد کنید')
    internal=bool(data.get('internal')) and manager
    db.add(SupportTicketMessage(ticket_id=t.id,author_user_id=user.id,author_name=user.full_name,body=body,is_internal=internal))
    t.last_activity_at=datetime.utcnow()
    if manager and not internal:
        if not t.first_responded_at:t.first_responded_at=datetime.utcnow()
        t.status='WAITING_CUSTOMER'
        if t.user_id:db.add(Notification(user_id=t.user_id,title='پاسخ جدید پشتیبانی',body=f'برای تیکت {t.ticket_number} پاسخ جدید ثبت شد.',kind='SUPPORT'))
    elif not manager and t.status=='WAITING_CUSTOMER':t.status='IN_PROGRESS'
    await db.commit()
    return {'ok':True}

@router.get('/admin/tickets')
async def admin_tickets(status:str|None=None,priority:str|None=None,user=Depends(require_roles(*MANAGERS)),db:AsyncSession=Depends(get_db)):
    q=select(SupportTicket).order_by(SupportTicket.last_activity_at.desc(),SupportTicket.id.desc())
    if status and status in STATUSES:q=q.where(SupportTicket.status==status)
    if priority and priority in PRIORITIES:q=q.where(SupportTicket.priority==priority)
    rows=(await db.scalars(q.limit(500))).all()
    return [ticket_dict(t,await latest_message(db,t.id)) for t in rows]

@router.get('/admin/tickets/{ticket_id}')
async def admin_ticket_detail(ticket_id:int,user=Depends(require_roles(*MANAGERS)),db:AsyncSession=Depends(get_db)):
    t=await db.get(SupportTicket,ticket_id)
    if not t:raise HTTPException(404,'تیکت پیدا نشد')
    return {'ticket':ticket_dict(t,await latest_message(db,t.id)),'messages':await ticket_messages(db,t.id,True)}

@router.patch('/admin/tickets/{ticket_id}')
async def update_ticket(ticket_id:int,data:dict,user=Depends(require_roles(*MANAGERS)),db:AsyncSession=Depends(get_db)):
    t=await db.get(SupportTicket,ticket_id)
    if not t:raise HTTPException(404,'تیکت پیدا نشد')
    if 'status' in data:
        status=str(data['status']).upper()
        if status not in STATUSES:raise HTTPException(422,'وضعیت تیکت معتبر نیست')
        t.status=status
        t.resolved_at=datetime.utcnow() if status in {'RESOLVED','CLOSED'} else None
    if 'priority' in data:
        priority=str(data['priority']).upper()
        if priority not in PRIORITIES:raise HTTPException(422,'اولویت معتبر نیست')
        t.priority=priority
    if 'category' in data:
        category=str(data['category']).upper()
        if category not in CATEGORIES:raise HTTPException(422,'دسته‌بندی معتبر نیست')
        t.category=category
    if 'assigned_to_id' in data:
        value=data['assigned_to_id']
        if value in ('',None):t.assigned_to_id=None
        else:
            assignee=await db.get(User,int(value))
            if not assignee or assignee.role not in MANAGERS:raise HTTPException(422,'کارشناس انتخاب‌شده معتبر نیست')
            t.assigned_to_id=assignee.id
    t.last_activity_at=datetime.utcnow()
    await db.commit();await db.refresh(t)
    return ticket_dict(t,await latest_message(db,t.id))

@router.get('/admin/ticket-agents')
async def ticket_agents(user=Depends(require_roles(*MANAGERS)),db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(User).where(User.role.in_(MANAGERS),User.is_active==True).order_by(User.full_name))).all()
    return [{'id':u.id,'full_name':u.full_name,'role':u.role} for u in rows]
