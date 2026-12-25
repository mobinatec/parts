import {Capacitor} from '@capacitor/core';
import React,{useEffect,useState} from 'react';
import {Activity,Server,Database,RefreshCw,CheckCircle2,AlertTriangle,Code2,Clock3,ShieldCheck,TerminalSquare} from 'lucide-react';

const api=async path=>{const token=localStorage.getItem('access_token');const r=await fetch((Capacitor.isNativePlatform()?'https://partstator.ir/api/v1':'/api/v1')+path,{headers:token?{Authorization:'Bearer '+token}:{}});if(!r.ok)throw new Error(r.status===403?'دسترسی توسعه‌دهنده مجاز نیست.':'ارتباط با سرویس برقرار نشد.');return r.json()};
const date=x=>x?new Date(x).toLocaleString('fa-IR'):'—';
export function DeveloperDiagnostics(){
 const [data,setData]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const check=async()=>{setBusy(true);setError('');try{setData(await api('/developer/diagnostics'))}catch(e){setError(e.message)}finally{setBusy(false)}};
 useEffect(()=>{check()},[]);
 return <div className="developer-tools" dir="rtl"><div className="table-card developer-hero"><div><span className="eyebrow">DEVELOPER WORKSPACE</span><h3>وضعیت سرورها و سرویس‌ها</h3><p>بررسی امن دسترسی API و پایگاه داده؛ بدون نمایش رمزها یا اطلاعات محرمانه سرور.</p></div><button className="primary" onClick={check} disabled={busy}><RefreshCw size={16}/> {busy?'در حال بررسی':'بررسی اتصال سرور'}</button></div>
 {error&&<div className="panel-warning">{error}</div>}
 <div className="developer-checks">{(data?Object.entries(data.checks):[['api',{status:'unknown',message:'برای مشاهده وضعیت، بررسی اتصال را اجرا کنید.'}],['database',{status:'unknown',message:'برای مشاهده وضعیت، بررسی اتصال را اجرا کنید.'}]]).map(([key,v])=><div className="table-card developer-check" key={key}><div className="developer-check-icon">{key==='database'?<Database/>:<Server/>}</div><div><b>{key==='database'?'پایگاه داده':'سرویس API'}</b><p>{v.message}</p></div><span className={'monitoring-level '+(v.status==='ok'?'':'error')}>{v.status==='ok'?'متصل':v.status==='error'?'قطع':'بررسی نشده'}</span></div>)}</div>
 {data&&<div className="table-card developer-result"><CheckCircle2/><span>آخرین بررسی: {date(data.checked_at)}</span><b>وضعیت کلی: {data.overall==='ok'?'سالم':'نیازمند بررسی'}</b></div>}
 <div className="table-card developer-safety"><ShieldCheck/><div><b>اتصال امن و محدود</b><p>این دکمه فقط سلامت API و اتصال پایگاه داده را بررسی می‌کند. ترمینال عمومی یا SSH از داخل پنل ارائه نمی‌شود. دسترسی عملیاتی سرور باید از طریق حساب اختصاصی، کلید SSH محدود، ثبت رویداد و تأیید مدیر ارشد راه‌اندازی شود.</p></div></div></div>
}
export function DeveloperRuntime(){
 const [data,setData]=useState(null),[error,setError]=useState('');
 useEffect(()=>{api('/developer/runtime').then(setData).catch(e=>setError(e.message))},[]);
 return <div className="table-card developer-runtime" dir="rtl"><span className="eyebrow">RUNTIME INFORMATION</span><h3>اطلاعات محیط اجرا</h3>{error&&<div className="panel-warning">{error}</div>}{data?<dl>{[['سرویس',data.service],['محیط',data.environment],['نسخه Python',data.python],['سیستم‌عامل',data.platform],['زمان بررسی',date(data.checked_at)]].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>:<p>در حال دریافت اطلاعات...</p>}</div>
}
