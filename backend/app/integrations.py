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

async def send_sms(db,to:str,message:str):
    import httpx
    active=await get_plugin(db,'sms_active')
    national=await get_plugin(db,'melipayamak')
    # ملی‌پیامک اولویت اصلی است؛ در صورت فعال بودن، حتی تنظیم قدیمی درگاه دیگر جایگزین آن نمی‌شود.
    provider='melipayamak' if national['enabled'] else (str(active['config'].get('provider') or '').lower() if active['enabled'] else 'melipayamak')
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
        if provider=='melipayamak':
            response=await client.post('https://rest.payamak-panel.com/api/SendSMS/SendSMS',json={'username':c.get('username',''),'password':c.get('password',''),'to':to,'from':c.get('sender',''),'text':message,'isFlash':False})
            response.raise_for_status()
            body=response.json()
            if str(body.get('RetStatus','')) not in {'1','2'}: raise RuntimeError('ملی‌پیامک ارسال پیامک را تأیید نکرد')
            return body
    raise RuntimeError('ارائه‌دهنده پیامک معتبر نیست')
