import React,{useEffect,useState} from 'react';
import * as I from 'lucide-react';
import './marketing-preferences.css';
import {Capacitor} from '@capacitor/core';
const API=Capacitor.isNativePlatform()?'https://partstator.ir/api/v1':'/api/v1';
async function call(path,options={}){const token=localStorage.getItem('access_token');const r=await fetch(API+path,{...options,headers:{'Content-Type':'application/json',...(token?{Authorization:'Bearer '+token}:{}),...(options.headers||{})}});if(!r.ok){let msg='ذخیره تنظیمات انجام نشد';try{msg=(await r.json()).detail||msg}catch{}throw new Error(msg)}return r.json()}
export default function MarketingPreferences({go}){
 const [value,setValue]=useState({marketing_opt_in:false,push_opt_in:false,sms_opt_in:false,quiet_start:'21:00',quiet_end:'09:00'}),[busy,setBusy]=useState(false),[notice,setNotice]=useState(''),[error,setError]=useState('');
 useEffect(()=>{call('/marketing/preferences').then(setValue).catch(e=>setError(e.message))},[]);
 const change=(key,v)=>setValue(old=>({...old,[key]:v,...(key==='marketing_opt_in'&&!v?{push_opt_in:false,sms_opt_in:false}:{})}));
 const save=async()=>{setBusy(true);setError('');setNotice('');try{const result=await call('/marketing/preferences',{method:'PUT',body:JSON.stringify(value)});setValue(result);setNotice('تنظیمات رضایت و زمان سکوت ذخیره شد.')}catch(e){setError(e.message)}finally{setBusy(false)}};
 return <main className="container page marketing-preferences" dir="rtl"><div className="page-title"><div><span className="eyebrow">YOUR COMMUNICATION SETTINGS</span><h1>تنظیمات پیشنهادها و اطلاع‌رسانی</h1><p>انتخاب کنید چه پیشنهادها و جشنواره‌هایی از استاتور دریافت کنید.</p></div><button className="toolbar-btn" onClick={()=>go('notifications')}><I.ArrowRight/> بازگشت</button></div>
  <section className="table-card"><label className="marketing-pref-row"><span><b>دریافت پیشنهادها و کمپین‌های بازاریابی</b><small>تخفیف‌ها، جشنواره‌ها و پیشنهادهای ویژه</small></span><input type="checkbox" checked={!!value.marketing_opt_in} onChange={e=>change('marketing_opt_in',e.target.checked)}/></label>
   <label className="marketing-pref-row"><span><b>اعلان پوش موبایل</b><small>برای دریافت پوش، مجوز اعلان گوشی و اتصال سرویس Firebase اپ نیز باید فعال باشد.</small></span><input type="checkbox" checked={!!value.push_opt_in} disabled={!value.marketing_opt_in} onChange={e=>change('push_opt_in',e.target.checked)}/></label>
   <label className="marketing-pref-row"><span><b>پیامک پیشنهادهای ویژه</b><small>پیامک‌های تبلیغاتی فقط با رضایت جداگانه ارسال می‌شوند.</small></span><input type="checkbox" checked={!!value.sms_opt_in} disabled={!value.marketing_opt_in} onChange={e=>change('sms_opt_in',e.target.checked)}/></label>
   <div className="form-grid"><label>شروع زمان سکوت<input type="time" value={value.quiet_start||'21:00'} onChange={e=>change('quiet_start',e.target.value)}/></label><label>پایان زمان سکوت<input type="time" value={value.quiet_end||'09:00'} onChange={e=>change('quiet_end',e.target.value)}/></label></div>
   <p className="panel-note">می‌توانید هر زمان رضایت خود را لغو کنید. اعلان‌های ضروری مانند وضعیت سفارش از این تنظیم بازاریابی مستقل هستند.</p>
   {error&&<p className="form-error">{error}</p>}{notice&&<p className="form-success">{notice}</p>}
   <button className="primary" onClick={save} disabled={busy}><I.Save size={16}/> ذخیره تنظیمات</button>
  </section>
 </main>
}
