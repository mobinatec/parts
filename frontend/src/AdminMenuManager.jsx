import React,{useEffect,useState} from 'react';
import * as I from 'lucide-react';

export default function AdminMenuManager({api,defaults=[],onSaved=()=>{},endpoint='/admin/menu-config',title='مدیریت منوهای پنل ادمین',description='منوها را ویرایش، اضافه یا حذف کنید.',initialTarget='admin:overview'}){
 const [items,setItems]=useState([]);
 const [busy,setBusy]=useState(true);
 const [saving,setSaving]=useState(false);
 const [error,setError]=useState('');
 const [draft,setDraft]=useState(()=>({label:'',target:initialTarget,icon:'Circle'}));
 useEffect(()=>{let alive=true;(async()=>{try{const result=await api(endpoint);if(!alive)return;setItems(result.configured&&Array.isArray(result.items)?result.items:defaults.map(item=>Array.isArray(item)?{key:item[2],label:item[0],pageTitle:item[0],target:item[2],icon:item[1]?.displayName||item[1]?.name||'Circle'}:item))}catch(e){if(alive){setError(e.message||'دریافت منوها ناموفق بود');setItems(defaults.map(item=>Array.isArray(item)?{key:item[2],label:item[0],pageTitle:item[0],target:item[2],icon:item[1]?.displayName||item[1]?.name||'Circle'}:item))}}finally{if(alive)setBusy(false)}})();return()=>{alive=false}},[]);
 const update=(key,patch)=>setItems(current=>current.map(item=>item.key===key?{...item,...patch}:item));
 const add=()=>{const label=draft.label.trim(),target=draft.target.trim();if(!label||!target){setError('عنوان و مقصد منو را وارد کنید');return}const key='custom_'+Date.now().toString(36);setItems(current=>[...current,{key,label,pageTitle:label,target,icon:draft.icon||'Circle'}]);setDraft({label:'',target:initialTarget,icon:'Circle'});setError('')};
 const save=async()=>{setSaving(true);setError('');try{const result=await api(endpoint,{method:'PUT',body:JSON.stringify({items})});setItems(result.items||items);onSaved(result.items||items)}catch(e){setError(e.message||'ذخیره منوها ناموفق بود')}finally{setSaving(false)}};
 return <section className="admin-menu-manager" dir="rtl">
  <div className="page-hero"><h2>{title}</h2><p>{description} تغییرات پس از ذخیره اعمال می‌شود.</p></div>
  {error&&<div className="panel-warning">{error}</div>}
  {busy?<div className="panel-loading">در حال دریافت فهرست منوها...</div>:<>
   <div className="admin-menu-manager-list">{items.map(item=><div className="admin-menu-manager-row" key={item.key}>
    <label><span>نام منو</span><input value={item.label} onChange={e=>update(item.key,{label:e.target.value})}/></label><label><span>عنوان تب / عنوان صفحه</span><input value={item.pageTitle||item.label} onChange={e=>update(item.key,{pageTitle:e.target.value})}/></label>
    <label><span>مسیر یا نشانی مقصد</span><input value={item.target} onChange={e=>update(item.key,{target:e.target.value})} placeholder="admin:overview یا https://..."/></label>
    <button type="button" className="danger" disabled={String(item.target).replace(/^admin:/,'')==='site_settings'} title={String(item.target).replace(/^admin:/,'')==='site_settings'?'برای دسترسی همیشگی به تنظیمات، این منو قابل حذف نیست':''} onClick={()=>setItems(current=>current.filter(x=>x.key!==item.key))}><I.Trash2 size={16}/> حذف</button>
   </div>)}</div>
   <div className="admin-menu-manager-add"><h3>افزودن منوی جدید</h3><label><span>نام منو</span><input value={draft.label} onChange={e=>setDraft(x=>({...x,label:e.target.value}))} placeholder="مثلاً گزارش اختصاصی"/></label><label><span>مسیر پنل یا نشانی وب</span><input value={draft.target} onChange={e=>setDraft(x=>({...x,target:e.target.value}))} placeholder="admin:reports یا https://example.com"/></label><button type="button" onClick={add}><I.Plus size={16}/> افزودن به فهرست</button></div>
   <div className="admin-menu-manager-actions"><button type="button" className="primary" disabled={saving} onClick={save}>{saving?'در حال ذخیره...':'ذخیره همه تغییرات'}</button></div>
  </>}
 </section>
}
