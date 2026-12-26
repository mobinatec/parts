import React,{useEffect,useState} from 'react';
import * as I from 'lucide-react';
import './marketing-preferences.css';
import {Capacitor} from '@capacitor/core';
import {PushNotifications} from '@capacitor/push-notifications';
const API=Capacitor.isNativePlatform()?'https://partstator.ir/api/v1':'/api/v1';
async function call(path,options={}){const token=localStorage.getItem('access_token');const r=await fetch(API+path,{...options,headers:{'Content-Type':'application/json',...(token?{Authorization:'Bearer '+token}:{}),...(options.headers||{})}});if(!r.ok){let msg='ذخیره تنظیمات انجام نشد';try{msg=(await r.json()).detail||msg}catch{}throw new Error(msg)}return r.json()}
export default function MarketingPreferences({go}){
 const [value,setValue]=useState({marketing_opt_in:false,push_opt_in:false,sms_opt_in:false,quiet_start:'21:00',quiet_end:'09:00'}),[busy,setBusy]=useState(false),[notice,setNotice]=useState(''),[error,setError]=useState(''),[pushBusy,setPushBusy]=useState(false);
 useEffect(()=>{call('/marketing/preferences').then(setValue).catch(e=>setError(e.message))},[]);
 const change=(key,v)=>setValue(old=>({...old,[key]:v,...(key==='marketing_opt_in'&&!v?{push_opt_in:false,sms_opt_in:false}:{})}));
 const togglePush=async enabled=>{
  setError('');setNotice('');
  if(!enabled){
   try{const next={...value,push_opt_in:false};await call('/marketing/preferences',{method:'PUT',body:JSON.stringify(next)});change('push_opt_in',false);setNotice('دریافت اعلان پوش در این حساب غیرفعال شد.')}catch(e){setError(e.message)}
   return;
  }
  if(!value.marketing_opt_in){setError('ابتدا رضایت دریافت پیشنهادهای بازاریابی را فعال کنید.');return}
  if(!Capacitor.isNativePlatform()){setError('ثبت اعلان پوش در نسخه وب هنوز فعال نشده است؛ از اعلان‌های داخل حساب استفاده کنید.');return}
  setPushBusy(true);
  try{
   await call('/marketing/preferences',{method:'PUT',body:JSON.stringify({...value,marketing_opt_in:true})});
   const permission=await PushNotifications.requestPermissions();
   if(permission.receive!=='granted')throw new Error('اجازه اعلان در تنظیمات گوشی داده نشد.');
   await PushNotifications.addListener('pushNotificationActionPerformed', action=>{
    const target=String(action.notification?.data?.url||'');
    if(target.startsWith('/'))window.location.hash='#'+target;
   });
   let registrationError=null,completed=false,registrationListener;
   registrationListener=await PushNotifications.addListener('registration',async token=>{
    completed=true;
    try{await call('/marketing/devices',{method:'POST',body:JSON.stringify({token:token.value,platform:Capacitor.getPlatform()==='ios'?'IOS':'ANDROID'})});change('push_opt_in',true);setNotice('اعلان پوش این دستگاه ثبت شد.')}
    catch(e){registrationError=e;setError(e.message)}
    finally{await registrationListener.remove();setPushBusy(false)}
   });
   await PushNotifications.register();
   window.setTimeout(()=>{if(!completed){registrationListener?.remove();setPushBusy(false);setError('ثبت شناسه اعلان دستگاه به نتیجه نرسید؛ پیکربندی Firebase را بررسی کنید.')}},12000);
  }catch(e){setPushBusy(false);setError(e.message||'راه‌اندازی اعلان پوش ناموفق بود.')}
 };
 const save=async()=>{setBusy(true);setError('');setNotice('');try{const result=await call('/marketing/preferences',{method:'PUT',body:JSON.stringify(value)});setValue(result);setNotice('تنظیمات رضایت و زمان سکوت ذخیره شد.')}catch(e){setError(e.message)}finally{setBusy(false)}};
 return <main className="container page marketing-preferences" dir="rtl"><div className="page-title"><div><span className="eyebrow">YOUR COMMUNICATION SETTINGS</span><h1>تنظیمات پیشنهادها و اطلاع‌رسانی</h1><p>انتخاب کنید چه پیشنهادها و جشنواره‌هایی از استاتور دریافت کنید.</p></div><button className="toolbar-btn" onClick={()=>go('notifications')}><I.ArrowRight/> بازگشت</button></div>
  <section className="table-card"><label className="marketing-pref-row"><span><b>دریافت پیشنهادها و کمپین‌های بازاریابی</b><small>تخفیف‌ها، جشنواره‌ها و پیشنهادهای ویژه</small></span><input type="checkbox" checked={!!value.marketing_opt_in} onChange={e=>change('marketing_opt_in',e.target.checked)}/></label>
   <label className="marketing-pref-row"><span><b>اعلان پوش موبایل</b><small>برای دریافت پوش، مجوز اعلان گوشی و اتصال سرویس Firebase اپ نیز باید فعال باشد.</small></span><input type="checkbox" checked={!!value.push_opt_in} disabled={!value.marketing_opt_in||pushBusy} onChange={e=>togglePush(e.target.checked)}/></label>
   <label className="marketing-pref-row"><span><b>پیامک پیشنهادهای ویژه</b><small>پیامک‌های تبلیغاتی فقط با رضایت جداگانه ارسال می‌شوند.</small></span><input type="checkbox" checked={!!value.sms_opt_in} disabled={!value.marketing_opt_in} onChange={e=>change('sms_opt_in',e.target.checked)}/></label>
   <div className="form-grid"><label>شروع زمان سکوت<input type="time" value={value.quiet_start||'21:00'} onChange={e=>change('quiet_start',e.target.value)}/></label><label>پایان زمان سکوت<input type="time" value={value.quiet_end||'09:00'} onChange={e=>change('quiet_end',e.target.value)}/></label></div>
   <p className="panel-note">می‌توانید هر زمان رضایت خود را لغو کنید. اعلان‌های ضروری مانند وضعیت سفارش از این تنظیم بازاریابی مستقل هستند.</p>
   {error&&<p className="form-error">{error}</p>}{notice&&<p className="form-success">{notice}</p>}
   <button className="primary" onClick={save} disabled={busy}><I.Save size={16}/> ذخیره تنظیمات</button>
  </section>
 </main>
}
