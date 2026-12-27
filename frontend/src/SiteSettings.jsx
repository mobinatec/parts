import {Capacitor} from '@capacitor/core';
import React,{useEffect,useState} from 'react';
import {createPortal} from 'react-dom';
import * as I from 'lucide-react';
import AdminMenuManager from './AdminMenuManager.jsx';

const API=Capacitor.isNativePlatform()?'https://partstator.ir/api/v1':'/api/v1';
const groups=[
 {title:'هویت و معرفی سایت',icon:I.Globe,fields:[
  ['site.identity.name','نام سایت','text','استاتور'],
  ['site.identity.tagline','شعار یا توضیح کوتاه','text','شبکه تأمین قطعات خودرو'],
  ['site.identity.about','معرفی کوتاه سایت','textarea',''],
  ['site.identity.website','آدرس وب‌سایت','url','https://partstator.ir'],
  ['site.identity.logo','لوگوی سایت','upload',''],
  ['site.identity.favicon','فاوآیکون سایت (آیکون تب مرورگر)','upload','']
 ]},
 {title:'اطلاعات تماس',icon:I.Phone,fields:[
  ['site.contact.phone','شماره تماس اصلی','tel',''],
  ['site.contact.support_phone','شماره پشتیبانی','tel',''],
  ['site.contact.email','ایمیل عمومی','email',''],
  ['site.contact.support_email','ایمیل پشتیبانی','email',''],
  ['site.contact.address','نشانی دفتر','textarea',''],
  ['site.contact.city','شهر','text',''],
  ['site.contact.postal_code','کد پستی','text',''],
  ['site.contact.working_hours','ساعات پاسخ‌گویی','text','']
 ]},
 {title:'شبکه‌های اجتماعی',icon:I.Share2,fields:[
  ['site.social.instagram','اینستاگرام','url','https://instagram.com/'],
  ['site.social.telegram','تلگرام','url','https://t.me/'],
  ['site.social.whatsapp','واتساپ','url','https://wa.me/'],
  ['site.social.linkedin','لینکدین','url','https://linkedin.com/'],
  ['site.social.youtube','یوتیوب','url','https://youtube.com/'],
  ['site.social.aparat','آپارات','url','https://aparat.com/'],
  ['site.social.x','ایکس (توییتر سابق)','url','https://x.com/']
 ]},
 {title:'عنوان تب‌ها و منوهای سایت',icon:I.PanelTop,fields:[
  ['site.tabs.nav.home','عنوان منوی خانه','text','خانه'],
  ['site.tabs.nav.catalog','عنوان منوی کاتالوگ','text','کاتالوگ'],
  ['site.tabs.nav.store','عنوان منوی فروشگاه','text','فروشگاه'],
  ['site.tabs.nav.marketplace','عنوان منوی فروشگاه‌های مغازه‌داران','text','فروشگاه‌های مغازه‌داران'],
  ['site.tabs.nav.suppliers','عنوان منوی تأمین‌کنندگان','text','تأمین‌کنندگان'],
  ['site.tabs.nav.hunter','عنوان منوی شکارچی بهترین پیشنهاد','text','شکارچی بهترین پیشنهاد'],
  ['site.tabs.nav.missing','عنوان منوی درخواست قطعات ناموجود','text','درخواست قطعات ناموجود'],
  ['site.tabs.nav.rfqs','عنوان منوی استعلام‌ها','text','استعلام‌ها'],
  ['site.tabs.nav.warranty','عنوان منوی اصالت و ضمانت','text','اصالت و ضمانت'],
  ['site.tabs.nav.contact','عنوان منوی تماس با ما','text','تماس با ما'],
  ['site.tabs.nav.messages','عنوان منوی پیام‌ها','text','پیام‌ها'],
  ['site.tabs.title.home','عنوان تب مرورگر صفحه اصلی','text','استاتور | مرجع جستجو و تأمین قطعات خودرو'],
  ['site.tabs.title.catalog','عنوان تب مرورگر کاتالوگ','text','کاتالوگ قطعات خودرو و جستجوی کد OEM | استاتور'],
  ['site.tabs.title.hunter','عنوان تب مرورگر شکار پیشنهاد','text','شکار بهترین پیشنهاد قطعات خودرو | استاتور'],
  ['site.tabs.title.suppliers','عنوان تب مرورگر تأمین‌کنندگان','text','شبکه تأمین‌کنندگان قطعات خودرو | استاتور'],
  ['site.tabs.title.contact','عنوان تب مرورگر تماس با ما','text','تماس با ما و پشتیبانی استاتور'],
  ['site.tabs.title.warranty','عنوان تب مرورگر اصالت و ضمانت','text','اصالت و ضمانت | استاتور']
 ]},
 {title:'قوانین و مقررات و حریم خصوصی',icon:I.Scale,fields:[
  ['legal.terms.body','متن کامل قوانین و مقررات','textarea','متن قوانین و مقررات را وارد کنید...'],
  ['legal.privacy.body','متن سیاست حریم خصوصی','textarea','متن سیاست حریم خصوصی را وارد کنید...']
 ]},
 {title:'اطلاعات حقوقی و تکمیلی',icon:I.FileText,fields:[
  ['site.legal.company_name','نام حقوقی شرکت','text',''],
  ['site.legal.registration_number','شماره ثبت','text',''],
  ['site.legal.national_id','شناسه ملی','text',''],
  ['site.legal.terms_url','پیوند شرایط استفاده','url',''],
  ['site.legal.privacy_url','پیوند حریم خصوصی','url',''],
  ['site.footer.copyright','متن کپی‌رایت پایین سایت','text','']
 ]}
];

async function request(path,options={}){
 const token=localStorage.getItem('access_token');
 const response=await fetch(API+path,{...options,headers:{'Content-Type':'application/json',...(token?{Authorization:'Bearer '+token}:{}),...(options.headers||{})}});
 if(!response.ok){let message='خطا در ارتباط با سرور';try{message=(await response.json()).detail||message}catch{}throw new Error(message)}
 return response.status===204?null:response.json();
}

const siteMenuDefaults=[
 {key:'home',label:'خانه',pageTitle:'خانه',target:'home',icon:'House'},
 {key:'catalog',label:'فروشگاه',pageTitle:'فروشگاه',target:'catalog',icon:'Store'},
 {key:'marketplace',label:'بازارگاه استاتور',pageTitle:'بازارگاه استاتور',target:'marketplace',icon:'Store'},
 {key:'suppliers',label:'تأمین‌کنندگان',pageTitle:'تأمین‌کنندگان',target:'suppliers',icon:'Building2'},
 {key:'workshops',label:'تعمیرگاه استاتور',pageTitle:'تعمیرگاه استاتور',target:'workshops',icon:'Wrench'},
 {key:'hunter',label:'شکارچی بهترین پیشنهاد',pageTitle:'شکارچی بهترین پیشنهاد',target:'hunter',icon:'Search'},
 {key:'missing-part',label:'درخواست قطعات ناموجود',pageTitle:'درخواست قطعات ناموجود',target:'missing-part',icon:'PackageSearch'},
 {key:'rfqs',label:'استعلام‌ها',pageTitle:'استعلام‌ها',target:'rfqs',icon:'FileSearch'},
 {key:'warranty',label:'اصالت و ضمانت',pageTitle:'اصالت و ضمانت',target:'warranty',icon:'ShieldCheck'},
 {key:'contact',label:'تماس با ما',pageTitle:'تماس با ما',target:'contact',icon:'Phone'},
 {key:'messages',label:'پیام‌ها',pageTitle:'پیام‌ها',target:'messages',icon:'MessagesSquare',requiresAuth:true}
];
export default function SiteSettings({api:apiClient,menuDefaults=[],onMenusSaved=()=>{},onSiteMenusSaved=()=>{}}){
 const [values,setValues]=useState({});
 const [original,setOriginal]=useState({});
 const [busy,setBusy]=useState(false);
 const [loading,setLoading]=useState(true);
 const [notice,setNotice]=useState('');
 const [error,setError]=useState('');
 const [menuTab,setMenuTab]=useState('admin');
 const load=async()=>{
  setLoading(true);setError('');
  try{
   const rows=await request('/admin/content/texts');
   const next=Object.fromEntries((rows||[]).map(row=>[row.key,row.value??'']));
   setValues(next);setOriginal(next);
  }catch(e){setError(e.message||'بارگذاری تنظیمات انجام نشد')}
  finally{setLoading(false)}
 };
 useEffect(()=>{load()},[]);
 const change=(key,value)=>setValues(current=>({...current,[key]:value}));
 const uploadAsset=async(key,event)=>{const file=event.target.files?.[0];if(!file)return;if(file.size>8*1024*1024){setError('حجم تصویر باید کمتر از ۸ مگابایت باشد');return}const data=new FormData();data.append('file',file);try{setError('');setNotice('در حال بارگذاری تصویر...');const token=localStorage.getItem('access_token');const response=await fetch(API+'/admin/content/media',{method:'POST',headers:token?{Authorization:'Bearer '+token}:{},body:data});const result=await response.json();if(!response.ok)throw new Error(result.detail||'بارگذاری تصویر انجام نشد');change(key,result.url);setNotice('تصویر بارگذاری شد؛ برای ثبت نهایی، ذخیره تنظیمات را بزنید.')}catch(e){setError(e.message||'بارگذاری تصویر انجام نشد');setNotice('')}};
 const save=async()=>{
  setBusy(true);setNotice('');setError('');
  try{
   const changed=groups.flatMap(group=>group.fields).filter(([key])=>(values[key]??'')!==(original[key]??''));
   for(const [key] of changed) await request('/admin/content/texts',{method:'PUT',body:JSON.stringify({key,value:values[key]??''})});
   setOriginal({...values});setNotice(changed.length?'تنظیمات سایت با موفقیت ذخیره شد.':'تغییری برای ذخیره وجود ندارد.');
  }catch(e){setError(e.message||'ذخیره تنظیمات انجام نشد')}
  finally{setBusy(false)}
 };
 const changedCount=groups.flatMap(group=>group.fields).filter(([key])=>(values[key]??'')!==(original[key]??'')).length;
 return <div className="site-settings-page" dir="rtl">
  <div className="site-settings-intro"><div><span className="eyebrow">GLOBAL SITE CONFIGURATION</span><h2>تنظیمات مرکزی سایت</h2><p>اطلاعات تماس، هویت و شبکه‌های اجتماعی را یک‌بار در این بخش ثبت کنید تا قسمت‌های متصل سایت از همین مقادیر استفاده کنند.</p></div><div className="site-settings-status"><I.RefreshCw/><span>{changedCount?changedCount+' تغییر ذخیره‌نشده':'همه تغییرات ذخیره شده‌اند'}</span></div></div>
  <section className="table-card site-menu-management" dir="rtl">
   <div className="dash-card-head"><div><h3>مدیریت منوها</h3><small>از این بخش منوهای پنل ادمین و منوهای اصلی سایت را جداگانه مدیریت کنید.</small></div></div>
   <div className="site-menu-management-tabs" role="tablist" aria-label="نوع منو">
    <button type="button" role="tab" aria-selected={menuTab==='admin'} className={menuTab==='admin'?'active':''} onClick={()=>setMenuTab('admin')}>منوهای پنل ادمین</button>
    <button type="button" role="tab" aria-selected={menuTab==='site'} className={menuTab==='site'?'active':''} onClick={()=>setMenuTab('site')}>منوهای اصلی سایت</button>
   </div>
   {menuTab==='admin'
    ? <AdminMenuManager key="admin-menu-manager" api={apiClient||request} defaults={menuDefaults} endpoint="/admin/menu-config" title="مدیریت منوهای پنل ادمین" description="نام منو، عنوان تب و مقصد هر بخش پنل را تغییر دهید؛ منوی تازه اضافه یا موارد غیرضروری را حذف کنید." onSaved={onMenusSaved}/>
    : <AdminMenuManager key="site-menu-manager" api={apiClient||request} defaults={siteMenuDefaults} endpoint="/admin/site-menu-config" title="مدیریت منوهای اصلی سایت" description="منوهای سربرگ سایت را مدیریت کنید؛ نام، عنوان صفحه و مقصد را تغییر دهید، مورد تازه اضافه کنید یا موارد غیرضروری را حذف کنید." onSaved={onSiteMenusSaved} initialTarget="home"/>}
  </section>
  {loading?<div className="panel-loading"><I.LoaderCircle className="spin"/> در حال دریافت تنظیمات...</div>:<>
   {groups.map(group=>{const Icon=group.icon;return <section className="table-card site-settings-group" key={group.title}>
    <div className="dash-card-head"><div className="site-settings-group-title"><span><Icon/></span><div><h3>{group.title}</h3><small>اطلاعات این بخش در پایگاه داده مرکزی سایت ذخیره می‌شود.</small></div></div></div>
    <div className="site-settings-fields">{group.fields.map(([key,label,type,placeholder])=><label className={type==='textarea'?'site-settings-wide':''} key={key}><span>{label}</span>{type==='textarea'?<textarea rows={3} value={values[key]??''} onChange={e=>change(key,e.target.value)} placeholder={placeholder}/>:type==='upload'?<div className="site-settings-upload"><input type="file" accept="image/png,image/jpeg,image/webp,image/gif" onChange={e=>uploadAsset(key,e)}/><small>PNG، JPG، WEBP یا GIF · حداکثر ۸ مگابایت</small>{values[key]&&<div className="site-settings-preview"><img src={values[key]} alt={'پیش‌نمایش '+label}/><span>پیش‌نمایش {label}</span></div>}</div>:<input type={type} dir={['url','email','tel'].includes(type)?'ltr':'auto'} value={values[key]??''} onChange={e=>change(key,e.target.value)} placeholder={placeholder}/>}<small>{key}</small></label>)}</div>
   </section>})}
   {error&&<div className="error-box">{error}</div>}
   {notice&&<div className="panel-note site-settings-notice site-settings-toast" role="status" aria-live="polite"><I.CheckCircle2/>{notice}</div>}
   {createPortal(<div className="site-settings-actions site-settings-floating-save"><button type="button" className="primary" onClick={save} disabled={busy||!changedCount} aria-label="ذخیره همه تغییرات تنظیمات سایت">{busy?<><I.LoaderCircle className="spin"/> در حال ذخیره...</>:<><I.Save/> ذخیره همه تغییرات</>}</button></div>,document.body)}
  </>}
 </div>;
}
