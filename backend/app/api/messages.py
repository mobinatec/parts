from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, and_, cast, String
from sqlalchemy.orm import aliased
from ..db import get_db
from ..models import User, Conversation, ConversationMember, Message, Notification, ChatSettings, ChatPreference, AuditLog
from ..schemas import MessageCreate, MessageReply
from ..core.deps import current_user
from datetime import datetime
from pathlib import Path
import os, uuid
router=APIRouter(prefix='/messages',tags=['Messaging'])

@router.get('/users/search')
async def search_users(q:str='',user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    query=(q or '').strip()
    if not query:
        return []

    # Fold Arabic/Persian letter variants and numerals consistently.
    digit_map='۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩'
    latin_digits='01234567890123456789'
    folded=query.translate(str.maketrans({
        'ي':'ی','ى':'ی','ك':'ک','ؤ':'و','إ':'ا','أ':'ا','ٱ':'ا',
        **{ch:latin_digits[i] for i,ch in enumerate(digit_map)}
    }))
    folded=folded.replace('\u200c',' ').strip().lower()
    digit_query=''.join(ch for ch in folded if ch.isdigit())
    text_query=' '.join(folded.split())

    # Search name, username, phone, role and user ID using partial patterns.
    name_expr=func.replace(func.replace(func.lower(func.coalesce(User.full_name,'')),'ي','ی'),'ك','ک')
    username_expr=func.lower(func.coalesce(User.username,''))
    conditions=[
        name_expr.ilike(f'%{text_query}%'),
        username_expr.ilike(f'%{text_query.lstrip("@")}%'),
        func.lower(func.coalesce(User.email,'')).ilike(f'%{text_query}%'),
        func.lower(func.coalesce(User.company_name,'')).ilike(f'%{text_query}%'),
    ]

    # Token matching allows "نام خانوادگی" searches even if spacing differs.
    tokens=[token for token in text_query.split() if len(token)>1]
    if len(tokens)>1:
        conditions.append(and_(*[name_expr.ilike(f'%{token}%') for token in tokens]))

    if digit_query:
        # Strip punctuation first, then translate Persian and Arabic numerals.
        stored_phone=func.translate(
            func.regexp_replace(func.coalesce(User.phone,''), '[^0-9۰-۹٠-٩]', '', 'g'),
            digit_map,
            latin_digits
        )
        phone_patterns={digit_query}
        local=digit_query
        if local.startswith('0098') and len(local)>4:
            local=local[4:]
        elif local.startswith('98') and len(local)>=10:
            local=local[2:]
        if local.startswith('0') and len(local)>1:
            local=local[1:]
        if local:
            phone_patterns.update({local,'0'+local,'98'+local,'0098'+local})
        conditions.append(or_(*[stored_phone.contains(pattern) for pattern in phone_patterns if pattern]))
        # IDs are searchable by partial numeric pattern, not only exact equality.
        conditions.append(cast(User.id, String).ilike(f'%{digit_query}%'))

    # Role labels and enum values are both accepted as search terms.
    role_aliases={
        'مشتری':'CUSTOMER','مشتريان':'CUSTOMER','مشتریان':'CUSTOMER',
        'تعمیرکار':'WORKSHOP','تعمیرگاه':'WORKSHOP',
        'مغازه دار':'SHOPKEEPER','مغازه‌دار':'SHOPKEEPER','فروشگاه':'SHOPKEEPER',
        'تامین کننده':'SUPPLIER','تأمین کننده':'SUPPLIER','تامین‌کننده':'SUPPLIER','تأمین‌کننده':'SUPPLIER',
        'مدیر تامین کننده':'SUPPLIER_ADMIN','مدیر تأمین‌کننده':'SUPPLIER_ADMIN',
        'کارشناس':'STAFF','کارشناس عملیات':'STAFF',
        'مدیر':'ADMIN','مدیر سیستم':'ADMIN','مدیر ارشد':'SUPER_ADMIN',
        'توسعه دهنده':'DEVELOPER','توسعه‌دهنده':'DEVELOPER',
    }
    role_value=role_aliases.get(text_query)
    if role_value:
        conditions.append(User.role==role_value)
    else:
        conditions.append(func.lower(User.role).ilike(f'%{text_query.upper()}%'))

    rows=(await db.scalars(
        select(User)
        .where(
            User.is_active.is_(True),
            User.account_status=='ACTIVE',
            User.id!=user.id,
            or_(*conditions)
        )
        .order_by(User.full_name,User.id)
    )).all()

    return [{
        'id':row.id,
        'full_name':row.full_name,
        'username':row.username,
        'phone_masked':('••••'+''.join(ch for ch in (row.phone or '') if ch.isdigit())[-4:]) if row.phone else '',
        'role':row.role,
        'company_name':row.company_name,
        'city':row.city,
    } for row in rows]

@router.get('/inbox')
async def inbox(user=Depends(current_user), db:AsyncSession=Depends(get_db)):
    memberships=(await db.scalars(select(ConversationMember).where(ConversationMember.user_id==user.id))).all()
    out=[]
    for m in memberships:
        # A recipient polling their inbox confirms server delivery; opening the thread confirms reading.
        await db.execute(
            Message.__table__.update()
            .where(Message.conversation_id==m.conversation_id,Message.sender_id!=user.id,Message.delivered_at.is_(None))
            .values(delivered_at=datetime.utcnow())
        )
        c=await db.get(Conversation,m.conversation_id)
        if not c: continue
        other=await db.scalar(select(User).join(ConversationMember,ConversationMember.user_id==User.id).where(ConversationMember.conversation_id==c.id,User.id!=user.id))
        last=await db.scalar(select(Message).where(Message.conversation_id==c.id).order_by(Message.created_at.desc(),Message.id.desc()).limit(1))
        unread=await db.scalar(select(func.count(Message.id)).where(Message.conversation_id==c.id,Message.sender_id!=user.id,Message.is_read==False)) or 0
        out.append({'id':c.id,'subject':c.subject,'other_user_id':other.id if other else None,'other_user_name':other.full_name if other else 'کاربر','last_message':last.body if last else 'هنوز پیامی ارسال نشده','unread_count':unread,'updated_at':(c.updated_at or c.created_at).isoformat()})
    return sorted(out,key=lambda x:x['updated_at'],reverse=True)

@router.get('/conversations/{conversation_id}')
async def conversation(conversation_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    member=await db.scalar(select(ConversationMember).where(ConversationMember.conversation_id==conversation_id,ConversationMember.user_id==user.id))
    if not member: raise HTTPException(403,'به این گفتگو دسترسی ندارید')
    rows=(await db.scalars(select(Message).where(Message.conversation_id==conversation_id).order_by(Message.created_at,Message.id))).all()
    now=datetime.utcnow()
    for r in rows:
        if r.sender_id!=user.id:
            if not r.delivered_at:r.delivered_at=now
            r.is_read=True
            r.read_at=now
    member.last_read_at=now; await db.commit()
    return [{'id':r.id,'conversation_id':r.conversation_id,'sender_id':r.sender_id,'body':r.body,'message_type':r.message_type,'media_url':r.media_url,'edited_at':r.edited_at.isoformat() if r.edited_at else None,'deleted':bool(r.deleted_at),'is_read':r.is_read,'delivered_at':r.delivered_at.isoformat() if r.delivered_at else None,'read_at':r.read_at.isoformat() if r.read_at else None,'created_at':r.created_at.isoformat()} for r in rows]

@router.post('/send')
async def send(data:MessageCreate,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    recipient=await db.get(User,data.recipient_user_id)
    if not recipient or not recipient.is_active: raise HTTPException(404,'گیرنده پیدا نشد')
    if recipient.id==user.id: raise HTTPException(422,'ارسال پیام به حساب خودتان امکان‌پذیر نیست')
    sender_member=aliased(ConversationMember); recipient_member=aliased(ConversationMember)
    c=await db.scalar(select(Conversation).join(sender_member,sender_member.conversation_id==Conversation.id).join(recipient_member,recipient_member.conversation_id==Conversation.id).where(sender_member.user_id==user.id,recipient_member.user_id==recipient.id,Conversation.subject==data.subject).order_by(Conversation.id.desc()).limit(1))
    if not c:
        c=Conversation(subject=data.subject,created_by=user.id); db.add(c); await db.flush()
        db.add_all([ConversationMember(conversation_id=c.id,user_id=user.id),ConversationMember(conversation_id=c.id,user_id=recipient.id)])
    else:
        has_recipient=await db.scalar(select(ConversationMember).where(ConversationMember.conversation_id==c.id,ConversationMember.user_id==recipient.id))
        if not has_recipient: db.add(ConversationMember(conversation_id=c.id,user_id=recipient.id))
    msg=Message(conversation_id=c.id,sender_id=user.id,body=data.body); db.add(msg)
    db.add(Notification(user_id=recipient.id,title='پیام جدید',body=f'{user.full_name}: {data.body[:120]}',kind='MESSAGE'))
    await db.commit(); await db.refresh(msg)
    return {'ok':True,'message_id':msg.id,'conversation_id':c.id}

@router.post('/conversations/{conversation_id}/reply')
async def reply(conversation_id:int,data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    member=await db.scalar(select(ConversationMember).where(ConversationMember.conversation_id==conversation_id,ConversationMember.user_id==user.id))
    if not member: raise HTTPException(403,'دسترسی ندارید')
    recipient=await db.scalar(select(User).join(ConversationMember,ConversationMember.user_id==User.id).where(ConversationMember.conversation_id==conversation_id,User.id!=user.id))
    if not recipient: raise HTTPException(404,'گیرنده پیدا نشد')
    body=str(data.get('body') or '').strip()
    message_type=str(data.get('message_type') or 'text').lower()
    media_url=str(data.get('media_url') or '').strip()
    if message_type not in {'text','image','gif'}:
        raise HTTPException(422,'نوع پیام معتبر نیست')
    if message_type=='text' and (not body or len(body)>10000):
        raise HTTPException(422,'متن پیام معتبر نیست')
    if message_type in {'image','gif'} and (not media_url.startswith('/uploads/chat/') or len(media_url)>500):
        raise HTTPException(422,'نشانی فایل پیام معتبر نیست')
    msg=Message(conversation_id=conversation_id,sender_id=user.id,body=body,message_type=message_type,media_url=media_url);db.add(msg)
    preview=body[:120] if message_type=='text' else ('GIF متحرک' if message_type=='gif' else 'تصویر')
    db.add(Notification(user_id=recipient.id,title='پیام جدید',body=f'{user.full_name}: {preview}',kind='MESSAGE'))
    await db.commit(); await db.refresh(msg)
    return {'ok':True,'message_id':msg.id}

@router.get('/unread-count')
async def unread_count(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    n=await db.scalar(select(func.count(Message.id)).join(ConversationMember,ConversationMember.conversation_id==Message.conversation_id).where(ConversationMember.user_id==user.id,Message.sender_id!=user.id,Message.is_read==False)) or 0
    return {'count':n}


def _chat_admin(user):
    return user.role in {'ADMIN','SUPER_ADMIN'}

async def _chat_settings(db):
    settings=await db.get(ChatSettings,1)
    if settings:
        return settings
    settings=ChatSettings(id=1)
    db.add(settings)
    await db.flush()
    return settings

@router.get('/settings')
async def chat_settings(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    s=await _chat_settings(db)
    return {'max_image_bytes':s.max_image_bytes,'allow_edit':s.allow_edit,'allow_delete':s.allow_delete}

@router.put('/preferences')
async def save_chat_preferences(data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    allowed={'default','mint','blue','lavender','dark','rose'}
    background=str(data.get('background') or 'default')
    if background not in allowed:
        raise HTTPException(422,'پس‌زمینه انتخاب‌شده معتبر نیست')
    row=await db.scalar(select(ChatPreference).where(ChatPreference.user_id==user.id))
    if not row:
        row=ChatPreference(user_id=user.id,background=background);db.add(row)
    else:
        row.background=background
    await db.commit()
    return {'ok':True,'background':background}

@router.get('/preferences')
async def get_chat_preferences(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    row=await db.scalar(select(ChatPreference).where(ChatPreference.user_id==user.id))
    return {'background':row.background if row else 'default'}

@router.post('/upload')
async def upload_chat_image(file:UploadFile=File(...),user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    s=await _chat_settings(db)
    content_type=(file.content_type or '').lower()
    allowed={'image/jpeg':'.jpg','image/png':'.png','image/webp':'.webp','image/gif':'.gif'}
    if content_type not in allowed:
        raise HTTPException(415,'فقط تصویر JPG، PNG، WebP یا GIF مجاز است')
    limit=max(1024,min(int(s.max_image_bytes or 5242880),25*1024*1024))
    payload=await file.read(limit+1)
    if len(payload)>limit:
        raise HTTPException(413,f'حجم تصویر بیشتر از حد مجاز ({limit//1024} کیلوبایت) است')
    if not payload:
        raise HTTPException(422,'فایل خالی است')
    signatures={
        'image/jpeg':payload.startswith(bytes([255,216,255])),
        'image/png':payload.startswith(bytes([137,80,78,71,13,10,26,10])),
        'image/gif':payload[:6] in (b'GIF87a',b'GIF89a'),
        'image/webp':len(payload)>=12 and payload[:4]==b'RIFF' and payload[8:12]==b'WEBP'
    }
    if not signatures.get(content_type,False):
        raise HTTPException(415,'محتوای فایل با نوع تصویر اعلام‌شده مطابقت ندارد')
    root=Path(os.getenv('UPLOAD_DIR',str(Path(__file__).resolve().parents[2]/'uploads')))
    folder=root/'chat'
    folder.mkdir(parents=True,exist_ok=True)
    name=f'{uuid.uuid4().hex}{allowed[content_type]}'
    (folder/name).write_bytes(payload)
    return {'url':f'/uploads/chat/{name}','message_type':'gif' if content_type=='image/gif' else 'image','size':len(payload)}


@router.get('/admin/settings')
async def get_admin_chat_settings(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    if not _chat_admin(user):raise HTTPException(403,'دسترسی مدیر لازم است')
    s=await _chat_settings(db)
    return {'max_image_bytes':s.max_image_bytes,'allow_edit':s.allow_edit,'allow_delete':s.allow_delete,'admin_review_enabled':s.admin_review_enabled}

@router.put('/admin/settings')
async def update_chat_settings(data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    if not _chat_admin(user):
        raise HTTPException(403,'دسترسی مدیر لازم است')
    s=await _chat_settings(db)
    if 'max_image_bytes' in data:
        value=int(data['max_image_bytes'])
        if value<1024 or value>25*1024*1024:
            raise HTTPException(422,'حد حجم باید بین ۱ کیلوبایت و ۲۵ مگابایت باشد')
        s.max_image_bytes=value
    for key in ('allow_edit','allow_delete','admin_review_enabled'):
        if key in data:setattr(s,key,bool(data[key]))
    db.add(AuditLog(user_id=user.id,action='CHAT_SETTINGS_UPDATED',resource='CHAT_SETTINGS'))
    await db.commit()
    return {'max_image_bytes':s.max_image_bytes,'allow_edit':s.allow_edit,'allow_delete':s.allow_delete,'admin_review_enabled':s.admin_review_enabled}

@router.get('/admin/conversations')
async def admin_chat_list(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    if not _chat_admin(user):raise HTTPException(403,'دسترسی مدیر لازم است')
    s=await _chat_settings(db)
    if not s.admin_review_enabled:raise HTTPException(403,'مشاهده محتوای گفتگوها توسط مدیر در تنظیمات غیرفعال است')
    rows=(await db.scalars(select(Conversation).order_by(Conversation.updated_at.desc()).limit(200))).all()
    db.add(AuditLog(user_id=user.id,action='CHAT_ADMIN_LIST_VIEWED',resource='CHAT'))
    await db.commit()
    out=[]
    for c in rows:
        members=(await db.scalars(select(ConversationMember).where(ConversationMember.conversation_id==c.id))).all()
        names=[]
        for member in members:
            person=await db.get(User,member.user_id)
            if person:names.append({'id':person.id,'name':person.full_name})
        out.append({'id':c.id,'subject':c.subject,'members':names,'updated_at':c.updated_at.isoformat() if c.updated_at else None})
    return out

@router.get('/admin/conversations/{conversation_id}')
async def admin_chat_read(conversation_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    if not _chat_admin(user):raise HTTPException(403,'دسترسی مدیر لازم است')
    s=await _chat_settings(db)
    if not s.admin_review_enabled:raise HTTPException(403,'مشاهده محتوای گفتگوها توسط مدیر در تنظیمات غیرفعال است')
    if not await db.get(Conversation,conversation_id):raise HTTPException(404,'گفتگو پیدا نشد')
    rows=(await db.scalars(select(Message).where(Message.conversation_id==conversation_id).order_by(Message.created_at,Message.id))).all()
    db.add(AuditLog(user_id=user.id,action='CHAT_ADMIN_MESSAGES_VIEWED',resource=f'CONVERSATION:{conversation_id}'))
    await db.commit()
    return [{'id':r.id,'sender_id':r.sender_id,'body':r.body,'message_type':r.message_type,'media_url':r.media_url,'deleted':bool(r.deleted_at),'created_at':r.created_at.isoformat()} for r in rows]

@router.put('/conversations/{conversation_id}/messages/{message_id}')
async def edit_chat_message(conversation_id:int,message_id:int,data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    s=await _chat_settings(db)
    if not s.allow_edit:raise HTTPException(403,'ویرایش پیام توسط مدیر غیرفعال است')
    member=await db.scalar(select(ConversationMember).where(ConversationMember.conversation_id==conversation_id,ConversationMember.user_id==user.id))
    row=await db.get(Message,message_id)
    if not member or not row or row.conversation_id!=conversation_id or row.sender_id!=user.id:raise HTTPException(404,'پیام پیدا نشد')
    body=str(data.get('body') or '').strip()
    if not body or len(body)>10000:raise HTTPException(422,'متن پیام معتبر نیست')
    row.body=body;row.edited_at=datetime.utcnow()
    await db.commit()
    return {'ok':True,'id':row.id,'body':row.body,'edited_at':row.edited_at.isoformat()}

@router.delete('/conversations/{conversation_id}/messages/{message_id}')
async def delete_chat_message(conversation_id:int,message_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    s=await _chat_settings(db)
    if not s.allow_delete:raise HTTPException(403,'حذف پیام توسط مدیر غیرفعال است')
    member=await db.scalar(select(ConversationMember).where(ConversationMember.conversation_id==conversation_id,ConversationMember.user_id==user.id))
    row=await db.get(Message,message_id)
    if not member or not row or row.conversation_id!=conversation_id or row.sender_id!=user.id:raise HTTPException(404,'پیام پیدا نشد')
    row.deleted_at=datetime.utcnow();row.body='';row.media_url=''
    await db.commit()
    return {'ok':True,'id':row.id}
