from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import get_db
from ..models import PluginConfiguration
from ..core.deps import require_roles
from ..integrations import encrypt_config, decrypt_config, send_sms

router=APIRouter(prefix='/admin/plugins',tags=['Plugin management'])
admin=Depends(require_roles('ADMIN','SUPER_ADMIN'))
ALLOWED={'zarinpal','melipayamak','kavenegar','smsir','sms_active'}
FIELDS={
 'zarinpal':{'merchant_id'},
 'melipayamak':{'username','password','sender','templates'},
 'kavenegar':{'api_key','sender','templates'},
 'smsir':{'api_key','sender','templates','sandbox_api_key','sandbox_mode'},
 'sms_active':{'provider'}
}
SMS_TEMPLATE_EVENTS={'otp','order_created','order_status','password_reset','payment_confirmed','missing_part','rfq_quote','order_ready','custom'}

@router.get('')
async def list_plugins(user=admin,db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(PluginConfiguration))).all()
    saved={x.name:x for x in rows}
    result=[]
    for name in sorted(ALLOWED):
        row=saved.get(name);config=decrypt_config(row.encrypted_config) if row else {}
        safe_config={}
        if name=='sms_active':
            safe_config={'provider':config.get('provider') or 'melipayamak'}
        elif name in {'melipayamak','kavenegar','smsir'}:
            safe_config={'templates':config.get('templates') or {},'sender':config.get('sender') or ''}
            if name=='smsir': safe_config['sandbox_mode']=bool(config.get('sandbox_mode',True))
        result.append({'name':name,'enabled':bool(row.enabled) if row else False,'configured':bool(config),'config':safe_config,'fields':{k:bool(v) for k,v in config.items() if k in FIELDS[name] and k!='templates' and v},'masked':{k:('••••••'+str(v)[-4:] if len(str(v))>4 else '••••') for k,v in config.items() if k in FIELDS[name] and k!='templates' and v}})
    return result

@router.put('/{name}')
async def save_plugin(name:str,payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    if name not in ALLOWED: raise HTTPException(404,'پلاگین شناخته‌شده نیست')
    enabled=bool(payload.get('enabled',False));incoming=payload.get('config') or {}
    if not isinstance(incoming,dict): raise HTTPException(422,'ساختار تنظیمات معتبر نیست')
    row=await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name==name))
    current=decrypt_config(row.encrypted_config) if row else {}
    if name=='smsir': current.setdefault('sandbox_mode',True)
    for key,value in incoming.items():
        if key not in FIELDS[name]: raise HTTPException(422,'فیلد تنظیمات معتبر نیست')
        if key=='templates':
            if name not in {'melipayamak','kavenegar','smsir'} or not isinstance(value,dict):
                raise HTTPException(422,'ساختار الگوهای پیامکی معتبر نیست')
            templates=current.get('templates') or {}
            for event,entry in value.items():
                if event not in SMS_TEMPLATE_EVENTS or not isinstance(entry,dict):
                    raise HTTPException(422,'رویداد یا ساختار الگوی پیامکی معتبر نیست')
                template_id=str(entry.get('template_id') or '').strip()
                tokens=str(entry.get('tokens') or '').strip()
                body=str(entry.get('body') or '').strip()
                if len(body)>2000: raise HTTPException(422,'متن الگوی پیامکی بیش از حد طولانی است')
                templates[event]={'template_id':template_id,'tokens':tokens,'body':body}
            current['templates']=templates
        elif key=='sender':
            # Keep the sender line as an explicit, persistent provider setting.
            current[key]=str(value or '').strip()
        elif key=='sandbox_mode' and name=='smsir':
            current[key]=bool(value)
        elif value is not None and str(value).strip():
            current[key]=str(value).strip()
    if name=='sms_active' and current.get('provider') not in {'melipayamak','kavenegar','smsir'}:
        raise HTTPException(422,'یک سامانه پیامکی معتبر انتخاب کنید')
    if enabled:
        required={'kavenegar':{'api_key'},'melipayamak':{'username','password','sender'},'smsir':({'sandbox_api_key'} if current.get('sandbox_mode') else {'api_key','sender'})}.get(name,FIELDS[name])
        missing=[x for x in required if not current.get(x)]
        if missing: raise HTTPException(422,'برای فعال‌سازی، همه اطلاعات ضروری را وارد کنید')
    if row:
        row.encrypted_config=encrypt_config(current);row.enabled=enabled;row.updated_by=user.id
    else:
        row=PluginConfiguration(name=name,encrypted_config=encrypt_config(current),enabled=enabled,updated_by=user.id);db.add(row)
    await db.commit()
    return {'name':name,'enabled':enabled,'configured':bool(current)}

@router.post('/test-sms')
async def test_sms(payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    phone=str(payload.get('phone') or '').strip()
    message=str(payload.get('message') or '')
    if not phone: raise HTTPException(422,'شماره موبایل مقصد را وارد کنید')
    if not message.strip(): raise HTTPException(422,'متن پیامک خالی است؛ قبل از ارسال متن آزمایشی وارد کنید')
    try:
        # In SMS.ir Sandbox, only the built-in Verify pattern is supported; this is a simulation, not a real SMS.
        active=await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name=='sms_active'))
        smsir=await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name=='smsir'))
        smsir_config=decrypt_config(smsir.encrypted_config) if smsir else {}
        active_config=decrypt_config(active.encrypted_config) if active else {}
        is_smsir_sandbox=bool(active and active.enabled and active_config.get('provider')=='smsir' and smsir_config.get('sandbox_mode'))
        result=await send_sms(db,phone,'123456' if is_smsir_sandbox else message)
    except Exception as exc:
        raise HTTPException(502,str(exc) or 'ارسال پیامک بررسی اتصال ناموفق بود')
    data=(result or {}).get('data') or {} if isinstance(result,dict) else {}
    return {'sent':True,'mode':'sandbox' if is_smsir_sandbox else 'production','message_id':data.get('messageId') or data.get('messageID')}


@router.post('/smsir/delivery')
async def smsir_delivery(payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    message_id=str(payload.get('message_id') or '').strip()
    if not message_id.isdigit() or len(message_id)>24:
        raise HTTPException(422,'شناسه پیامک SMS.ir باید فقط شامل رقم باشد')
    plugin=await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name=='smsir'))
    config=decrypt_config(plugin.encrypted_config) if plugin else {}
    if not plugin or not plugin.enabled or not config.get('api_key'):
        raise HTTPException(400,'تنظیمات فعال SMS.ir و کلید API ذخیره‌شده در دسترس نیست')
    if config.get('sandbox_mode',True):
        raise HTTPException(400,'در حالت Sandbox گزارش تحویل ثبت نمی‌شود؛ برای استعلام، حالت عملیاتی را فعال کنید.')
    import httpx
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response=await client.get('https://api.sms.ir/v1/send/'+message_id,headers={'X-API-KEY':str(config['api_key']).strip()})
            response.raise_for_status()
            body=response.json()
    except Exception as exc:
        raise HTTPException(502,'استعلام وضعیت از SMS.ir ناموفق بود: '+(str(exc) or 'خطای ارتباط')) from exc
    if int(body.get('status') or 0)!=1:
        raise HTTPException(502,'SMS.ir گزارش پیامک را برنگرداند: '+str(body.get('message') or body.get('status')))
    data=body.get('data') or {}
    state=data.get('deliveryState')
    return {'message_id':message_id,'status_code':state,'status_text':('وضعیت تحویل: '+str(state)) if state is not None else 'گزارش تحویل هنوز موجود نیست','delivered':None,'mobile':data.get('mobile'),'send_datetime':data.get('sendDateTime'),'delivery_datetime':data.get('deliveryDateTime')}


@router.post('/melipayamak/delivery')
async def melipayamak_delivery(payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    """Query a MeliPayamak delivery report without exposing stored credentials."""
    rec_id=str(payload.get('rec_id') or '').strip()
    if not rec_id.isdigit() or len(rec_id)>20:
        raise HTTPException(422,'شناسه رکورد پیامک (RecID) باید فقط شامل رقم باشد')
    plugin=await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name=='melipayamak'))
    config=decrypt_config(plugin.encrypted_config) if plugin else {}
    if not plugin or not plugin.enabled or not config.get('username') or not config.get('password'):
        raise HTTPException(400,'تنظیمات فعال ملی‌پیامک و اطلاعات API ذخیره‌شده در دسترس نیست')
    import httpx
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response=await client.post(
                'https://rest.payamak-panel.com/api/SendSMS/GetDeliveries2',
                data={'UserName':config['username'],'PassWord':config['password'],'recID':rec_id}
            )
            response.raise_for_status()
            body=response.json()
    except Exception as exc:
        raise HTTPException(502,'استعلام وضعیت از ملی‌پیامک ناموفق بود: '+(str(exc) or 'خطای ارتباط')) from exc
    value=str(body.get('Value') or '').strip()
    code=value if value.lstrip('-').isdigit() else ''
    statuses={
        '0':'به مخابرات ارسال شده؛ تحویل به گوشی هنوز تأیید نشده است',
        '1':'تحویل به گوشی تأیید شده است',
        '2':'به گوشی تحویل نشده است',
        '3':'خطای مخابرات در تحویل پیامک',
        '5':'وضعیت نامشخص است',
        '8':'به مخابرات ارسال شده؛ گزارش نهایی تحویل موجود نیست',
        '16':'به مخابرات ارسال نشده است',
        '35':'شماره گیرنده در لیست سیاه قرار دارد',
        '100':'وضعیت نامشخص است',
        '200':'ارسال‌شده (گزارش تحویل نهایی در دسترس نیست)',
        '300':'پیامک توسط فیلتر سامانه رد شده است',
        '400':'پیامک در صف ارسال است',
        '500':'پیامک رد شده است'
    }
    if code not in statuses:
        detail=str(body.get('StrRetStatus') or body.get('Value') or 'گزارش تحویل برای این شناسه در دسترس نیست')
        return {'rec_id':rec_id,'status_code':code or None,'status_text':detail,'delivered':None}
    return {'rec_id':rec_id,'status_code':code,'status_text':statuses[code],'delivered':code=='1'}
