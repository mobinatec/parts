import base64, hashlib, json
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from .config import settings
from .models import PluginConfiguration

def _cipher():
    key=base64.urlsafe_b64encode(hashlib.sha256(settings.jwt_secret.encode('utf-8')).digest())
    return Fernet(key)

def encrypt_config(value:dict)->str:
    return _cipher().encrypt(json.dumps(value,ensure_ascii=False).encode('utf-8')).decode('ascii')

def decrypt_config(value:str)->dict:
    try:
        return json.loads(_cipher().decrypt(value.encode('ascii')).decode('utf-8'))
    except (InvalidToken,ValueError,TypeError):
        return {}

async def get_plugin(db,name:str):
    row=await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name==name))
    if not row:return {'enabled':False,'config':{}}
    return {'enabled':bool(row.enabled),'config':decrypt_config(row.encrypted_config)}

async def zarinpal_merchant(db):
    plugin=await get_plugin(db,'zarinpal')
    from sqlalchemy import select
    from .models import PluginConfiguration
    row=await db.scalar(select(PluginConfiguration).where(PluginConfiguration.name=='zarinpal'))
    if row:
        return str(plugin['config'].get('merchant_id') or '').strip() if plugin['enabled'] else ''
    import os
    return os.getenv('ZARINPAL_MERCHANT_ID','').strip()

async def send_sms_event(db,to:str,event:str,values:dict|None=None,fallback_message:str=''):
    """Send a configured transactional pattern when available; otherwise preserve legacy text delivery."""
    active=await get_plugin(db,'sms_active')
    national=await get_plugin(db,'melipayamak')
    provider=(str(active['config'].get('provider') or '').lower() if active['enabled'] else ('melipayamak' if national['enabled'] else 'melipayamak'))
    plugin=await get_plugin(db,provider)
    config=plugin['config']
    template=(config.get('templates') or {}).get(event) or {}
    template_id=str(template.get('template_id') or '').strip()
    if provider=='smsir' and config.get('sandbox_mode',True):
        if not plugin['enabled']: raise RuntimeError('درگاه SMS.ir فعال نیست')
        sandbox_key=str(config.get('sandbox_api_key') or '').strip()
        if not sandbox_key: raise RuntimeError('کلید API مخصوص Sandbox در SMS.ir ثبت نشده است')
        code=str((values or {}).get('code') or '123456').strip()[:25] or '123456'
        import httpx
        async with httpx.AsyncClient(timeout=20) as client:
            response=await client.post('https://api.sms.ir/v1/send/verify',headers={'X-API-KEY':sandbox_key},json={'mobile':to,'templateId':123456,'parameters':[{'name':'CODE','value':code}]})
            response.raise_for_status()
            result=response.json()
        if int(result.get('status') or 0)!=1: raise RuntimeError('ارسال آزمایشی Sandbox در SMS.ir ناموفق بود: '+str(result.get('message') or result.get('status')))
        return result
    if provider=='smsir' and template_id:
        if not plugin['enabled']: raise RuntimeError('درگاه SMS.ir فعال نیست')
        try: template_id_int=int(template_id)
        except (TypeError,ValueError): raise RuntimeError(f'شناسه الگوی {event} باید عددی باشد')
        token_names=[x.strip() for x in str(template.get('tokens') or '').replace('،',',').split(',') if x.strip()]
        values=values or {}
        if not token_names: raise RuntimeError(f'توکن‌های الگوی {event} تنظیم نشده‌اند')
        missing=[name for name in token_names if values.get(name) is None]
        if missing: raise RuntimeError('مقادیر توکن الگو موجود نیست: '+', '.join(missing))
        import httpx
        params=[{'name':name,'value':str(values[name]).strip()} for name in token_names]
        async with httpx.AsyncClient(timeout=20) as client:
            response=await client.post('https://api.sms.ir/v1/send/verify',headers={'X-API-KEY':str(config.get('api_key') or '').strip()},json={'mobile':to,'templateId':template_id_int,'parameters':params})
            response.raise_for_status()
            result=response.json()
        if int(result.get('status') or 0)!=1: raise RuntimeError('ارسال الگوی SMS.ir ناموفق بود: '+str(result.get('message') or result.get('status')))
        return result
    if provider=='melipayamak' and template_id:
        if not plugin['enabled']:
            raise RuntimeError('درگاه ملی‌پیامک فعال نیست')
        try:
            body_id=int(template_id)
        except (TypeError,ValueError):
            raise RuntimeError(f'شناسه الگوی {event} باید عددی باشد')
        token_names=[x.strip() for x in str(template.get('tokens') or '').replace('،',',').split(',') if x.strip()]
        values=values or {}
        if not token_names:
            raise RuntimeError(f'توکن‌های الگوی {event} تنظیم نشده‌اند')
        missing=[name for name in token_names if values.get(name) is None]
        if missing:
            raise RuntimeError('مقادیر توکن الگو موجود نیست: '+', '.join(missing))
        text=','.join(str(values[name]).replace(',', ' ').replace('،',' ').strip() for name in token_names)
        import httpx
        async with httpx.AsyncClient(timeout=20) as client:
            response=await client.post('https://rest.payamak-panel.com/api/SendSMS/BaseServiceNumber',
                json={'username':config.get('username',''),'password':config.get('password',''),'to':to,'text':text,'bodyId':body_id})
            response.raise_for_status()
            result=response.json()
        if int(result.get('RetStatus') or 0)!=1:
            code=str(result.get('Value') or result.get('StrRetStatus') or result.get('RetStatus'))
            raise RuntimeError(f'ارسال الگوی ملی‌پیامک ناموفق بود (کد {code})')
        return result
    if not fallback_message:
        raise RuntimeError(f'برای رویداد پیامکی {event} الگوی تأییدشده تنظیم نشده است')
    return await send_sms(db,to,fallback_message)


async def send_sms(db,to:str,message:str):
    if not isinstance(message,str) or not message.strip():
        raise RuntimeError('متن پیامک خالی است؛ ارسال انجام نشد')
    import httpx
    active=await get_plugin(db,'sms_active')
    national=await get_plugin(db,'melipayamak')
    # Honor the explicitly selected default provider; use MeliPayamak only as fallback.
    provider=(str(active['config'].get('provider') or '').lower() if active['enabled'] else ('melipayamak' if national['enabled'] else 'melipayamak'))
    plugin=await get_plugin(db,provider)
    if not plugin['enabled']: raise RuntimeError('تنظیمات سامانه پیامکی انتخاب‌شده فعال نیست')
    c=plugin['config']
    async with httpx.AsyncClient(timeout=20) as client:
        if provider=='kavenegar':
            key=str(c.get('api_key') or '').strip()
            if not key: raise RuntimeError('کلید API کاوه‌نگار ثبت نشده است')
            response=await client.post(f'https://api.kavenegar.com/v1/{key}/sms/send.json',data={'sender':c.get('sender',''),'receptor':to,'message':message})
            response.raise_for_status()
            body=response.json()
            if int((body.get('return') or {}).get('status') or 0)!=200: raise RuntimeError('کاوه‌نگار ارسال پیامک را تأیید نکرد')
            return body
        if provider=='smsir':
            if c.get('sandbox_mode',True):
                sandbox_key=str(c.get('sandbox_api_key') or '').strip()
                if not sandbox_key: raise RuntimeError('کلید API مخصوص Sandbox در SMS.ir ثبت نشده است')
                # SMS.ir Sandbox exposes only its built-in Verify template (123456 / CODE).
                response=await client.post('https://api.sms.ir/v1/send/verify',headers={'X-API-KEY':sandbox_key},json={'mobile':to,'templateId':123456,'parameters':[{'name':'CODE','value':str(message).strip()[:25] or '123456'}]})
            else:
                api_key=str(c.get('api_key') or '').strip()
                try: line_number=int(str(c.get('sender') or '').strip())
                except (TypeError,ValueError): raise RuntimeError('شماره خط SMS.ir باید عددی و از خطوط پنل باشد')
                if not api_key: raise RuntimeError('کلید API سرویس SMS.ir ثبت نشده است')
                response=await client.post('https://api.sms.ir/v1/send/bulk',headers={'X-API-KEY':api_key},json={'lineNumber':line_number,'messageText':message,'mobiles':[to],'sendDateTime':None})
            response.raise_for_status()
            body=response.json()
            if int(body.get('status') or 0)!=1: raise RuntimeError('SMS.ir ارسال پیامک را نپذیرفت: '+str(body.get('message') or body.get('status')))
            return body
        if provider=='melipayamak':
            response=await client.post('https://rest.payamak-panel.com/api/SendSMS/SendSMS',json={'username':c.get('username',''),'password':c.get('password',''),'to':to,'from':c.get('sender',''),'text':message,'isFlash':False})
            response.raise_for_status()
            body=response.json()
            ret_status=str(body.get('RetStatus','')).strip()
            if ret_status!='1':
                code=str(body.get('Value') or ret_status or 'نامشخص')
                detail=str(body.get('StrRetStatus') or '').strip()
                reasons={
                    '0':'نام کاربری یا رمز عبور وب‌سرویس صحیح نیست',
                    '2':'اعتبار پنل ملی‌پیامک کافی نیست',
                    '3':'محدودیت ارسال روزانه تکمیل شده است',
                    '5':'شماره فرستنده معتبر نیست',
                    '6':'ارسال از این خط مجاز نیست یا سامانه در حال به‌روزرسانی است',
                    '7':'متن پیامک شامل کلمه فیلترشده است',
                    '9':'ارسال از خطوط عمومی از طریق وب‌سرویس مجاز نیست',
                    '10':'حساب ملی‌پیامک فعال نیست',
                    '11':'ارسال پیامک انجام نشد',
                    '12':'مدارک حساب ملی‌پیامک کامل نیست',
                    '14':'ارسال متن دارای لینک مجاز نیست',
                    '16':'شماره گیرنده معتبر یا قابل شناسایی نیست',
                    '18':'شماره موبایل گیرنده نامعتبر است',
                    '19':'سقف ارسال روزانه API تکمیل شده است',
                    '-108':'دسترسی API به دلیل تلاش ناموفق مسدود شده است',
                    '-109':'IP سرور در پنل برای استفاده از API مجاز نشده است',
                    '-110':'استفاده از API Key به‌جای رمز عبور الزامی است',
                    '-111':'IP درخواست‌کننده مجاز نیست',
                    '-112':'دسترسی وب‌سرویس برای حساب غیرفعال است',
                }
                reason=reasons.get(code,detail or 'ملی‌پیامک درخواست ارسال را نپذیرفت')
                suffix=f'؛ توضیح سرویس: {detail}' if detail and detail!=reason else ''
                raise RuntimeError(f'ارسال پیامک ناموفق بود (کد {code}): {reason}{suffix}')
            return body
    raise RuntimeError('ارائه‌دهنده پیامک معتبر نیست')
