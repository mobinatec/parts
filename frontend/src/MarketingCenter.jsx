import React,{useEffect,useState} from 'react';
import * as I from 'lucide-react';
import './marketing-center.css';
import {Capacitor} from '@capacitor/core';
const API=Capacitor.isNativePlatform()?'https://partstator.ir/api/v1':'/api/v1';
async function request(path,options={}){const token=localStorage.getItem('access_token');const response=await fetch(API+path,{...options,headers:{'Content-Type':'application/json',...(token?{Authorization:'Bearer '+token}:{}),...(options.headers||{})}});if(!response.ok){let message='خطا در ارتباط با سرور';try{message=(await response.json()).detail||message}catch{}throw new Error(message)}return response.json()}
const faNumber=n=>Number(n||0).toLocaleString('fa-IR');
export default function MarketingCenter(){
 const [overview,setOverview]=useState(null),[campaigns,setCampaigns]=useState([]),[form,setForm]=useState({title:'',body:'',channel:'IN_APP',segment:'ALL',target_url:'',coupon_code:''}),[busy,setBusy]=useState(false),[notice,setNotice]=useState(''),[error,setError]=useState('');
 const load=async()=>{setBusy(true);setError('');try{const [stats,items]=await Promise.all([request('/admin/marketing/overview'),request('/admin/marketing/campaigns')]);setOverview(stats);setCampaigns(items)}catch(e){setError(e.message)}finally{setBusy(false)}};
 useEffect(()=>{load()},[]);
 const change=(key,value)=>setForm(old=>({...old,[key]:value}));
 const create=async e=>{e.preventDefault();setBusy(true);setError('');setNotice('');try{await request('/admin/marketing/campaigns',{method:'POST',body:JSON.stringify(form)});setForm({title:'',body:'',channel:'IN_APP',segment:'ALL',target_url:'',coupon_code:''});setNotice('کمپین به‌صورت پیش‌نویس ذخیره شد. برای ارسال، دکمه ارسال را بزنید.');await load()}catch(e){setError(e.message)}finally{setBusy(false)}};
 const send=async row=>{if(!window.confirm('کمپین برای مشتریان واجد شرایط ارسال شود؟ ارسال پیامک/پوش ممکن است هزینه داشته باشد.'))return;setBusy(true);setError('');setNotice('');try{const result=await request('/admin/marketing/campaigns/'+row.id+'/send',{method:'POST'});setNotice('فرایند ارسال پایان یافت؛ مخاطب: '+faNumber(result.audience)+'، ارسال موفق ثبت‌شده: '+faNumber(result.sent)+'. وضعیت پوش: '+(result.push?.configured?'پیکربندی‌شده':'نیازمند تنظیم Firebase'));await load()}catch(e){setError(e.message)}finally{setBusy(false)}};
 return <section className="marketing-center" dir="rtl">
  <div className="table-card"><div className="dash-card-head"><div><span className="eyebrow">CUSTOMER RETENTION</span><h3>مرکز کمپین و بازاریابی مشتریان</h3></div><button className="table-action" onClick={load} disabled={busy}><I.RefreshCw size={15}/> بروزرسانی</button></div><p className="panel-note">ارسال کنترل‌شده اعلان داخل اپ و کمپین پیامکی به مشتریانی که رضایت بازاریابی داده‌اند. ارسال پوش واقعی پس از اتصال Firebase و ثبت توکن دستگاه فعال می‌شود.</p></div>
  {overview&&<div className="admin-kpis"><div className="kpi"><span><I.Users/></span><div><small>مشتریان فعال</small><b>{faNumber(overview.customers)}</b></div></div><div className="kpi"><span><I.UserCheck/></span><div><small>دارای رضایت بازاریابی</small><b>{faNumber(overview.opted_in)}</b></div></div><div className="kpi"><span><I.Smartphone/></span><div><small>دستگاه‌های ثبت‌شده</small><b>{faNumber(overview.devices)}</b></div></div><div className="kpi"><span><I.Activity/></span><div><small>رویدادهای ۳۰ روز</small><b>{faNumber(overview.events)}</b></div></div></div>}
  {error&&<div className="form-error">{error}</div>}{notice&&<div className="form-success">{notice}</div>}
  <form className="table-card marketing-form" onSubmit={create}><div className="dash-card-head"><h3>ساخت کمپین جدید</h3><I.Megaphone/></div>
   <div className="form-grid"><label>عنوان کمپین<input required maxLength="160" value={form.title} onChange={e=>change('title',e.target.value)} placeholder="مثلاً جشنواره تخفیف زمستانی"/></label>
    <label>کانال ارسال<select value={form.channel} onChange={e=>change('channel',e.target.value)}><option value="IN_APP">اعلان داخل اپ</option><option value="SMS">پیامک</option><option value="PUSH">پوش موبایل</option><option value="ALL">همه کانال‌ها</option></select></label>
    <label>گروه مشتریان<select value={form.segment} onChange={e=>change('segment',e.target.value)}><option value="ALL">همه مشتریان دارای رضایت</option><option value="NEW">مشتریان جدید (۳۰ روز)</option><option value="INACTIVE">مشتریان غیرفعال (۳۰ روز)</option><option value="BUYERS">خریداران تأییدشده</option><option value="CART_ABANDONED">سبد خرید رهاشده</option><option value="INTERESTED">مشتریان علاقه‌مند به محصولات (۳۰ روز)</option></select></label>
    <label>لینک مقصد (اختیاری)<input value={form.target_url} onChange={e=>change('target_url',e.target.value)} placeholder="/campaign/winter-sale"/></label><label>کد تخفیف فعال (اختیاری)<input value={form.coupon_code} onChange={e=>change('coupon_code',e.target.value.toUpperCase())} placeholder="WINTER20"/></label>
   </div>
   <label className="marketing-body-label">متن پیام<textarea required maxLength="2000" rows="4" value={form.body} onChange={e=>change('body',e.target.value)} placeholder="متن پیشنهاد، تخفیف یا جشنواره را بنویسید."/></label>
   <div className="panel-note">کمپین ابتدا پیش‌نویس می‌شود. ارسال فقط با اقدام صریح مدیر انجام می‌شود و فقط مشتریان دارای رضایت بازاریابی وارد مخاطبان می‌شوند.</div>
   <button className="primary" type="submit" disabled={busy}><I.Save size={16}/> ذخیره پیش‌نویس</button>
  </form>
  <div className="table-card"><div className="dash-card-head"><h3>سوابق کمپین‌ها</h3><I.ListChecks/></div>
   {!campaigns.length?<p className="panel-note">هنوز کمپینی ثبت نشده است.</p>:<div className="table-wrap"><table><thead><tr><th>عنوان</th><th>کانال</th><th>گروه</th><th>وضعیت</th><th>مخاطب</th><th>ارسال</th><th>عملیات</th></tr></thead><tbody>{campaigns.map(row=><tr key={row.id}><td>{row.title}</td><td>{row.channel}</td><td>{row.segment}</td><td>{row.status==='SENT'?'ارسال‌شده':'پیش‌نویس'}</td><td>{faNumber(row.recipients)}</td><td>{faNumber(row.sent)}</td><td>{row.status!=='SENT'&&<button type="button" className="table-action" disabled={busy} onClick={()=>send(row)}><I.Send size={14}/> ارسال کمپین</button>}</td></tr>)}</tbody></table></div>}
  </div>
 </section>
}
