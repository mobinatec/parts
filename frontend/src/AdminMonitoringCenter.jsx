import {Capacitor} from '@capacitor/core';
import React,{useEffect,useMemo,useState} from 'react';
import * as I from 'lucide-react';

const API=Capacitor.isNativePlatform()?'https://partstator.ir/api/v1':'/api/v1';
async function request(path){
 const token=localStorage.getItem('access_token');
 const response=await fetch(API+path,{headers:token?{Authorization:'Bearer '+token}:{}});
 if(!response.ok)throw new Error('دریافت گزارش‌ها انجام نشد');
 return response.json();
}
const dateLabel=value=>value?new Date(value).toLocaleString('fa-IR'):'—';
const roleLabel=value=>({SUPER_ADMIN:'مدیر ارشد',ADMIN:'مدیر',STAFF:'کارشناس',CUSTOMER:'مشتری',SHOPKEEPER:'مغازه‌دار',SUPPLIER:'تأمین‌کننده',SUPPLIER_ADMIN:'مدیر تأمین‌کننده',ANONYMOUS:'مهمان'}[value]||value||'—');
export default function AdminMonitoringCenter(){
 const [rows,setRows]=useState([]),[q,setQ]=useState(''),[severity,setSeverity]=useState(''),[method,setMethod]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[selected,setSelected]=useState(null);
 const load=async()=>{setBusy(true);setError('');try{const params=new URLSearchParams({limit:'500'});if(q.trim())params.set('q',q.trim());if(severity)params.set('severity',severity);if(method)params.set('method',method);setRows(await request('/admin/audit?'+params.toString()))}catch(e){setError(e.message)}finally{setBusy(false)}};
 useEffect(()=>{load()},[severity,method]);
 const stats=useMemo(()=>({total:rows.length,errors:rows.filter(x=>x.severity==='ERROR').length,warnings:rows.filter(x=>x.severity==='WARNING').length,users:new Set(rows.map(x=>x.user_id).filter(Boolean)).size}),[rows]);
 const severityText=x=>x==='ERROR'?'خطا':x==='WARNING'?'هشدار':'عملکرد';
 return <section className="monitoring-center" dir="rtl">
  <div className="table-card monitoring-intro"><div className="dash-card-head"><div><span className="eyebrow">SYSTEM OBSERVABILITY</span><h3>مرکز مانیتورینگ و گزارش رویدادها</h3></div><button type="button" className="table-action" onClick={load} disabled={busy}><I.RefreshCw size={15}/> بروزرسانی</button></div><p className="panel-note">ثبت عملیات تغییردهنده داده و تمام پاسخ‌های ناموفق API؛ شامل هویت درخواست‌کننده، مسیر، روش، کد پاسخ، زمان اجرا و مشخصات اتصال. اطلاعات محرمانه درخواست‌ها ذخیره نمی‌شود.</p></div>
  <div className="admin-kpis monitoring-kpis"><div className="kpi"><span><I.Activity/></span><div><small>رویدادهای این فهرست</small><b>{stats.total.toLocaleString('fa-IR')}</b></div></div><div className="kpi"><span><I.AlertOctagon/></span><div><small>خطاهای سرور</small><b>{stats.errors.toLocaleString('fa-IR')}</b></div></div><div className="kpi"><span><I.AlertTriangle/></span><div><small>هشدارها</small><b>{stats.warnings.toLocaleString('fa-IR')}</b></div></div><div className="kpi"><span><I.Users/></span><div><small>کاربران فعال در گزارش</small><b>{stats.users.toLocaleString('fa-IR')}</b></div></div></div>
  <div className="table-card"><div className="monitoring-filters"><label>جستجو<input value={q} onChange={e=>setQ(e.target.value)} onKeyDown={e=>e.key==='Enter'&&load()} placeholder="نام کاربر، مسیر API یا IP"/></label><label>سطح رویداد<select value={severity} onChange={e=>setSeverity(e.target.value)}><option value="">همه سطوح</option><option value="INFO">عملکرد</option><option value="WARNING">هشدار</option><option value="ERROR">خطا</option></select></label><label>روش درخواست<select value={method} onChange={e=>setMethod(e.target.value)}><option value="">همه روش‌ها</option>{['GET','POST','PUT','PATCH','DELETE'].map(x=><option key={x}>{x}</option>)}</select></label><button className="primary" type="button" onClick={load} disabled={busy}>{busy?'در حال دریافت...':'اعمال فیلتر'}</button></div>
  {error&&<div className="panel-warning">{error}</div>}
  <div className="data-table"><table><thead><tr><th>زمان</th><th>کاربر / نقش</th><th>عملیات</th><th>مسیر</th><th>نتیجه</th><th>مدت</th><th>IP</th><th>جزئیات</th></tr></thead><tbody>{rows.map(x=><tr key={x.id}><td>{dateLabel(x.created_at)}</td><td><b>{x.actor_name||'کاربر ناشناس'}</b><small>{roleLabel(x.actor_role)}{x.user_id?' · #'+x.user_id:''}</small></td><td><code>{x.method||'—'}</code></td><td dir="ltr"><small>{x.path||x.resource||'—'}</small></td><td><span className={'monitoring-level '+(x.severity||'INFO').toLowerCase()}>{severityText(x.severity)} · {x.status_code||'—'}</span></td><td>{Math.round(Number(x.duration_ms)||0).toLocaleString('fa-IR')} ms</td><td dir="ltr">{x.ip||'—'}</td><td><button className="table-action" onClick={()=>setSelected(x)}>مشاهده</button></td></tr>)}</tbody></table>{!rows.length&&!busy&&<div className="empty-mini">رویدادی برای این فیلتر وجود ندارد.</div>}</div></div>
  {selected&&<div className="monitoring-detail-backdrop" onClick={()=>setSelected(null)}><div className="table-card monitoring-detail" role="dialog" aria-modal="true" onClick={e=>e.stopPropagation()}><div className="dash-card-head"><h3>جزئیات رویداد #{selected.id}</h3><button className="table-action" onClick={()=>setSelected(null)}>بستن</button></div><dl>{[['تاریخ و زمان',dateLabel(selected.created_at)],['نام کاربر',selected.actor_name],['نقش',roleLabel(selected.actor_role)],['شناسه کاربر',selected.user_id||'مهمان'],['روش درخواست',selected.method],['مسیر',selected.path],['کد پاسخ',selected.status_code],['سطح',severityText(selected.severity)],['مدت اجرا',String(selected.duration_ms||0)+' ms'],['IP',selected.ip],['مرورگر / دستگاه',selected.user_agent]].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v||'—'}</dd></div>)}</dl></div></div>}
 </section>
}
