from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import get_db
from ..models import PluginConfiguration
from ..core.deps import require_roles
from ..integrations import encrypt_config, decrypt_config, send_sms

router=APIRouter(prefix='/admin/plugins',tags=['Plugin management'])
admin=Depends(require_roles('ADMIN','SUPER_ADMIN'))
ALLOWED={'zarinpal','melipayamak','kavenegar','sms_active'}
FIELDS={
 'zarinpal':{'merchant_id'},
 'melipayamak':{'username','password','sender','templates'},
 'kavenegar':{'api_key','sender','templates'},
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
        elif name in {'melipayamak','kavenegar'}:
            safe_config={'templates':config.get('templates') or {},'sender':config.get('sender') or ''}
        result.append({'name':name,'enabled':bool(row.enabled) if row else False,'configured':bool(config),'config':safe_config,'fields':{k:bool(v) for k,v in config.items() if k in FIELDS[name] and k!='templates' and v},'masked':{k:('••••••'+str(v)[-4:] if len(str(v))>4 else '••••') for k,v in config.items() if k in FIELDS[name] and k!='templates' and v}})
    return result

@router.put('/{name}')
async def save_plugin(name:str,payload:dict,user=admin,db:AsyncSession=Depends(get_db)):
    if name not in ALLOWED: raise HTTPException(404,'پلاگین شناخته‌شده نیست')
    enabled=bool(payload.get('enabled',False));incoming=payload.get('config') or {}
    if not isinstance(incoming,dict): raise HTTPException(422,'ساختار تنظیمات معتبر نیست')
    row=await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name==name))
    current=decrypt_config(row.encrypted_config) if row else {}
    for key,value in incoming.items():
        if key not in FIELDS[name]: raise HTTPException(422,'فیلد تنظیمات معتبر نیست')
        if key=='templates':
            if name not in {'melipayamak','kavenegar'} or not isinstance(value,dict):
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
        elif value is not None and str(value).strip():
            current[key]=str(value).strip()
    if name=='sms_active' and current.get('provider') not in {'melipayamak','kavenegar'}:
        raise HTTPException(422,'یک سامانه پیامکی معتبر انتخاب کنید')
    if enabled:
        required={'kavenegar':{'api_key'},'melipayamak':{'username','password','sender'}}.get(name,FIELDS[name])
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
    if not phone: raise HTTPException(422,'شماره موبایل مقصد را وارد کنید')
    try:
        await send_sms(db,phone,'پیام بررسی اتصال سامانه استاتور؛ اتصال سرویس پیامکی با موفقیت برقرار شد.')
    except Exception as exc:
        raise HTTPException(502,str(exc) or 'ارسال پیامک بررسی اتصال ناموفق بود')
    return {'sent':True}
