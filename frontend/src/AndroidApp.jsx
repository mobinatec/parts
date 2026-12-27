import React,{useEffect,useRef,useState} from 'react';
import * as I from 'lucide-react';
import {VoicePartAssistant} from './VoiceAssistant.jsx';
const money=value=>new Intl.NumberFormat('fa-IR').format(Number(value)||0)+' تومان';
export function AndroidTopBar({user,cartCount,onAuth,onCart,onProfile,onNavigate}) {
 const [menuOpen,setMenuOpen]=useState(false);
 const menuRef=useRef(null);
 useEffect(()=>{if(!menuOpen)return;const outside=event=>{if(!menuRef.current?.contains(event.target))setMenuOpen(false)};const keyboard=event=>{if(event.key==='Escape')setMenuOpen(false)};document.addEventListener('pointerdown',outside,true);document.addEventListener('keydown',keyboard);return()=>{document.removeEventListener('pointerdown',outside,true);document.removeEventListener('keydown',keyboard)}},[menuOpen]);
 const menuItems=[['home','خانه',I.Home],['catalog','فروشگاه استاتور',I.Store],['marketplace','بازارگاه استاتور',I.Layers3],['suppliers','تأمین‌کنندگان',I.Package],['workshops','تعمیرگاه استاتور',I.Wrench],['cart','سبد خرید',I.ShoppingBag],...(user?[['personal-profile','حساب کاربری',I.UserRound],['dashboard','داشبورد',I.LayoutDashboard],['messages','پیام‌ها',I.MessageCircle],['notifications','اعلان‌ها',I.Bell]]:[])];
 return <header className="android-topbar" dir="rtl"><div className="android-brand"><span className="android-brand-mark"><img src="/images/statour-mark.svg" alt=""/></span><span><b>استاتور</b><small>شبکه تأمین قطعات خودرو</small></span></div><div className="android-top-actions"><button type="button" className="android-icon-button" onClick={onCart} aria-label="سبد خرید"><I.ShoppingBag/><i>{cartCount||0}</i></button><button type="button" className="android-avatar" onClick={user?onProfile:onAuth} aria-label="حساب کاربری">{user?.full_name?.trim()?.slice(0,1)||<I.UserRound/>}</button><div className="android-menu-wrap" ref={menuRef}><button type="button" className="android-icon-button android-menu-button" onClick={()=>setMenuOpen(v=>!v)} aria-label={menuOpen?'بستن منو':'باز کردن منو'} aria-expanded={menuOpen}>{menuOpen?<I.X/>:<I.Menu/>}</button>{menuOpen&&<nav className="android-menu-popover" aria-label="منوی اصلی">{menuItems.map(([target,label,Icon])=><button type="button" key={target} onClick={()=>{setMenuOpen(false);onNavigate?.(target)}}><Icon/><span>{label}</span></button>)}</nav>}</div></div></header>;
}
export function AndroidBottomNav({page,go,user,onAuth,accountTarget='dashboard'}) {
 const active=page==='catalog'?'catalog':page==='cart'?'cart':page==='dashboard'||page==='personal-profile'?'account':'home';
 const items=[['home','خانه',I.Home],['catalog','جستجو',I.Search],['cart','سبد',I.ShoppingBag],['account','حساب',I.UserRound]];
 return <nav className="android-bottom-nav" dir="rtl" aria-label="پیمایش اصلی">{items.map(([id,label,Icon])=><button type="button" key={id} className={active===id?'active':''} onClick={()=>id==='account'&&!user?onAuth():go(id==='account'?accountTarget:id)}><Icon/><span>{label}</span></button>)}</nav>;
}
export function AndroidHome({go,parts=[],cats=[],q,setQ,cat,setCat,open,user,openPhoto,openMissing}) {
 const [term,setTerm]=useState(q||'');
 const popular=parts.slice(0,6),categories=cats.filter(x=>x&&x!=='همه').slice(0,8);
 const submit=e=>{e.preventDefault();setQ(term);go('catalog')};
 return <main className="android-home" dir="rtl">
  <section className="android-welcome"><div className="android-welcome-copy"><span>بازار هوشمند قطعات خودرو</span><h1>قطعه‌ای که می‌خواستی<br/><em>اینجاست!</em></h1><p>جستجو، مقایسه و تأمین قطعات؛ ساده‌تر از همیشه.</p></div><div className="android-welcome-art"><div className="android-orbit"/><I.CarFront/></div></section>
  <div className="android-search-sticky"><form className="android-search-box" onSubmit={submit}><I.Search/><input value={term} onChange={e=>setTerm(e.target.value)} placeholder="نام قطعه، کد OEM یا برند..."/><button type="submit" aria-label="جستجو"><I.ArrowLeft/></button></form></div>
  <section className="android-home-content"><div className="android-voice-wrap"><VoicePartAssistant go={go}/></div>
   <div className="android-section-heading"><div><small>EXPLORE</small><h2>دسترسی سریع</h2></div></div>
   <div className="android-quick-actions">
    <button type="button" onClick={()=>go('catalog')}><span className="tone-blue"><I.Search/></span><b>جستجوی قطعات</b><small>نام یا کد فنی</small></button>
    <button type="button" onClick={openPhoto}><span className="tone-sand"><I.Camera/></span><b>جستجو با عکس</b><small>شناسایی تصویری</small></button>
    <button type="button" onClick={()=>go('symptoms')}><span className="tone-green"><I.Stethoscope/></span><b>شرح مشکل خودرو</b><small>راهنمای قطعه‌یابی</small></button>
    <button type="button" onClick={openMissing}><span className="tone-violet"><I.PackageSearch/></span><b>قطعه ناموجود</b><small>درخواست تأمین</small></button>
   </div>
   <div className="android-section-heading"><div><small>STATOUR SERVICES</small><h2>خدمات استاتور</h2></div></div>
   <div className="android-service-hub">
    <button type="button" onClick={()=>go('catalog')}><span className="tone-blue"><I.Store/></span><b>فروشگاه استاتور</b><small>جستجو و خرید قطعات</small><I.ChevronLeft/></button>
    <button type="button" onClick={()=>go('marketplace')}><span className="tone-violet"><I.Layers3/></span><b>بازارگاه استاتور</b><small>پیشنهادها و فروشندگان</small><I.ChevronLeft/></button>
    <button type="button" onClick={()=>go('suppliers')}><span className="tone-green"><I.Package/></span><b>تأمین‌کنندگان</b><small>ارتباط مستقیم و استعلام</small><I.ChevronLeft/></button>
    <button type="button" onClick={()=>go('workshops')}><span className="tone-sand"><I.Wrench/></span><b>تعمیرگاه استاتور</b><small>یافتن تعمیرگاه‌های تأییدشده</small><I.ChevronLeft/></button>
   </div>
   <div className="android-section-heading"><div><small>SHOP BY CATEGORY</small><h2>دسته‌بندی قطعات</h2></div><button type="button" onClick={()=>go('catalog')}>همه <I.ChevronLeft/></button></div>
   <div className="android-category-rail">{categories.map((name,index)=>{const icons=[I.Disc3,I.Filter,I.Zap,I.CarFront,I.Settings,I.BatteryCharging,I.Gauge,I.Wrench];const Icon=icons[index%icons.length];return <button type="button" key={name} onClick={()=>{setCat(name);go('catalog')}}><span><Icon/></span><b>{name}</b></button>})}</div>
   <div className="android-section-heading"><div><small>POPULAR PARTS</small><h2>قطعات پیشنهادی</h2></div><button type="button" onClick={()=>go('catalog')}>مشاهده همه <I.ChevronLeft/></button></div>
   {popular.length?<div className="android-product-rail">{popular.map(part=><article className="android-product-card" key={part.id}><button type="button" className="android-product-image" onClick={()=>open(part)}>{part.image_url?<img src={part.image_url} alt={part.name}/>:<I.Settings/>}</button><div className="android-product-info"><small>{part.brand||part.category||'قطعه خودرو'}</small><b>{part.name}</b><span>کد فنی: {part.oem||'ثبت نشده'}</span><div><strong>{Number(part.price)>0?money(part.price):'استعلام قیمت'}</strong><button type="button" onClick={()=>open(part)} aria-label="مشاهده قطعه"><I.ArrowLeft/></button></div></div></article>)}</div>:<div className="android-empty-products"><I.PackageOpen/><span>قطعات به‌زودی نمایش داده می‌شوند.</span></div>}
   <div className="android-trust-strip"><I.ShieldCheck/><span><b>تأمین مطمئن‌تر</b><small>اطلاعات و پیشنهادهای تأمین‌کنندگان را بررسی کنید.</small></span></div>
  </section></main>;
}
