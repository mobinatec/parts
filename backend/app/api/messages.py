from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, and_
from sqlalchemy.orm import aliased
from ..db import get_db
from ..models import User, Conversation, ConversationMember, Message, Notification
from ..schemas import MessageCreate, MessageReply
from ..core.deps import current_user
from datetime import datetime
router=APIRouter(prefix='/messages',tags=['Messaging'])

@router.get('/users/search')
async def search_users(q:str='',user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    query=(q or '').strip()
    if not query:
        return []

    # Normalize Arabic/Persian digits and common phone formats. Search both
    # the normalized digit sequence and its Iranian national/international
    # equivalents so 0912..., 912..., +98912... and 0098912... match.
    digit_map=str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789')
    normalized=query.translate(digit_map)
    phone_digits=''.join(ch for ch in normalized if ch.isdigit())

    conditions=[
        User.full_name.ilike(f'%{query}%'),
        User.username.ilike(f'%{query.lstrip("@")}%' ),
        User.email.ilike(f'%{query}%'),
    ]

    if phone_digits:
        core=phone_digits
        if core.startswith('0098'):
            core=core[4:]
        elif core.startswith('98') and len(core)>=11:
            core=core[2:]
        if core.startswith('0'):
            core=core[1:]

        # Match complete Iranian numbers with indexed equality first. For
        # shorter fragments, use a single bounded substring predicate rather
        # than applying regexp_replace to every row and OR-ing many patterns.
        phone_candidates={phone_digits}
        if core:
            phone_candidates.update({core,'0'+core,'98'+core,'0098'+core})
        conditions.append(User.phone.in_(phone_candidates))

        if phone_digits:
            conditions.append(User.phone.ilike(f'%{phone_digits}%'))
        if core and core != phone_digits:
            conditions.append(User.phone.ilike(f'%{core}%'))

        # Numeric IDs are exact matches, never fuzzy matches.
        if len(phone_digits)<=12:
            try:
                conditions.append(User.id==int(phone_digits))
            except ValueError:
                pass

    rows=(await db.scalars(
        select(User)
        .where(
            User.is_active==True,
            User.account_status=='ACTIVE',
            User.id!=user.id,
            or_(*conditions)
        )
        .order_by(User.full_name)
    )).all()

    return [{
        'id':row.id,
        'full_name':row.full_name,
        'username':row.username,
        'role':row.role,
        'company_name':row.company_name,
        'city':row.city,
    } for row in rows]

@router.get('/inbox')
async def inbox(user=Depends(current_user), db:AsyncSession=Depends(get_db)):
    memberships=(await db.scalars(select(ConversationMember).where(ConversationMember.user_id==user.id))).all()
    out=[]
    for m in memberships:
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
    for r in rows:
        if r.sender_id!=user.id:r.is_read=True
    member.last_read_at=datetime.utcnow(); await db.commit()
    return [{'id':r.id,'conversation_id':r.conversation_id,'sender_id':r.sender_id,'body':r.body,'is_read':r.is_read,'created_at':r.created_at.isoformat()} for r in rows]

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
async def reply(conversation_id:int,data:MessageReply,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    member=await db.scalar(select(ConversationMember).where(ConversationMember.conversation_id==conversation_id,ConversationMember.user_id==user.id))
    if not member: raise HTTPException(403,'دسترسی ندارید')
    recipient=await db.scalar(select(User).join(ConversationMember,ConversationMember.user_id==User.id).where(ConversationMember.conversation_id==conversation_id,User.id!=user.id))
    if not recipient: raise HTTPException(404,'گیرنده پیدا نشد')
    msg=Message(conversation_id=conversation_id,sender_id=user.id,body=data.body);db.add(msg)
    db.add(Notification(user_id=recipient.id,title='پیام جدید',body=f'{user.full_name}: {data.body[:120]}',kind='MESSAGE'))
    await db.commit(); await db.refresh(msg)
    return {'ok':True,'message_id':msg.id}

@router.get('/unread-count')
async def unread_count(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
    n=await db.scalar(select(func.count(Message.id)).join(ConversationMember,ConversationMember.conversation_id==Message.conversation_id).where(ConversationMember.user_id==user.id,Message.sender_id!=user.id,Message.is_read==False)) or 0
    return {'count':n}
