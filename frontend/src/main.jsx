import React,{useEffect,useMemo,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {Capacitor,registerPlugin} from '@capacitor/core';
const SmsUserConsent=registerPlugin('SmsUserConsent');
import {App as CapacitorApp} from '@capacitor/app';
import {AndroidTopBar,AndroidBottomNav,AndroidHome} from './AndroidApp.jsx';
import AndroidReleaseManagement from './AndroidReleaseManagement.jsx';
import SiteSettings from './SiteSettings.jsx';
import AdminMonitoringCenter from './AdminMonitoringCenter.jsx';
import MarketingCenter from './MarketingCenter.jsx';
import MarketingPreferences from './MarketingPreferences.jsx';
import {DeveloperDiagnostics,DeveloperRuntime} from './DeveloperTools.jsx';
import AndroidInstallBanner from './AndroidInstallBanner.jsx';
import './android-app.css';
import './android-releases.css';
import * as I from 'lucide-react';
import './style.css';
import {VoicePartAssistant,VoiceSymptomAssistant,VoiceSearchResultPage,VoiceArchiveAdmin,VoiceExpertInbox} from './VoiceAssistant.jsx';
import {StoreAdminPanel,StoreCartPage,PaymentResultPage,PluginManager,CatalogCommerceAdmin,MarketplaceApplyPage,MarketplaceBrowsePage,MarketplaceAdmin,MarketplaceSellerPanel,MarketplaceShopPage,MarketplaceStoresDirectory} from './StoreManagement.jsx';
const API=Capacitor.isNativePlatform()?'https://partstator.ir/api/v1':'/api/v1';
const timeLabel=seconds=>`${String(Math.floor(seconds/60)).padStart(2,'0')}:${String(seconds%60).padStart(2,'0')}`;
const money=n=>new Intl.NumberFormat('fa-IR').format(Number(n)||0)+' تومان';
const cartIsDisabled=part=>part?.cart_enabled===false&&!!String(part.cart_disabled_reason||'').trim();
const cartCanUseWholesale=part=>Number(part?.wholesale_price)>0&&(part?.sales_mode==='WHOLESALE_ONLY'||part?.sales_mode==='BOTH');
const hasCartPrice=part=>Number(part?.price)>0||Number(part?.wholesale_price)>0;
const cartMinimumQuantity=part=>(cartCanUseWholesale(part)&&(part?.sales_mode==='WHOLESALE_ONLY'||Number(part?.price)<=0))?Math.max(1,Number(part?.wholesale_min_qty)||1):1;
const safeNotificationHtml=value=>{let html=String(value||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');html=html.replace(/!\[([^\]]*)\]\((\/uploads\/marketing\/[a-zA-Z0-9._-]+)\)/g,'<img class="notification-campaign-image" src="$2" alt="$1" loading="lazy"/>');html=html.replace(/^### (.+)$/gm,'<h3>$1</h3>').replace(/^## (.+)$/gm,'<h2>$1</h2>').replace(/^# (.+)$/gm,'<h1>$1</h1>').replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>').replace(/~~(.+?)~~/g,'<del>$1</del>').replace(/\*(.+?)\*/g,'<em>$1</em>').replace(/\x60([^\x60]+)\x60/g,'<code>$1</code>').replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+|\/[^\s)]*)\)/g,'<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>').replace(/^\s*> (.+)$/gm,'<blockquote>$1</blockquote>').replace(/^\s*[-*] (.+)$/gm,'• $1').replace(/\n/g,'<br/>');return html;};
const partsFallback=[];
const suppliersFallback=[];
async function api(path,opts={}){if(typeof navigator!=='undefined'&&navigator.onLine===false)throw new Error('اتصال اینترنت برقرار نیست. لطفاً اینترنت گوشی را بررسی کنید و دوباره تلاش کنید.');const token=localStorage.getItem('access_token');const isForm=typeof FormData!=='undefined'&&opts.body instanceof FormData;const headers={...(isForm?{}:{'Content-Type':'application/json'}),...(opts.headers||{})};if(token)headers.Authorization=`Bearer ${token}`;let r;try{r=await fetch(API+path,{...opts,headers})}catch(cause){const error=new Error(cause?.name==='AbortError'?'زمان ارتباط با سرور به پایان رسید. لطفاً دوباره تلاش کنید.':'ارتباط با سرور برقرار نشد. اتصال اینترنت گوشی را بررسی کنید و دوباره تلاش کنید.');error.cause=cause;error.isNetworkError=true;throw error}if(!r.ok){let e='خطای سرور';try{const j=await r.json();e=j.detail||e}catch{}const error=new Error(e);error.status=r.status;throw error}return r.status===204?null:r.json()}
const roleMeta={CUSTOMER:{label:'مشتری',icon:I.UserRound,color:'customer'},WORKSHOP:{label:'تعمیرکار',icon:I.Wrench,color:'supplier'},SHOPKEEPER:{label:'مغازه‌دار',icon:I.Store,color:'supplier'},SUPPLIER:{label:'تأمین‌کننده',icon:I.Store,color:'supplier'},SUPPLIER_ADMIN:{label:'مدیر تأمین‌کننده',icon:I.BriefcaseBusiness,color:'supplier'},STAFF:{label:'کارشناس عملیات',icon:I.Headset,color:'staff'},ADMIN:{label:'مدیر سیستم',icon:I.ShieldCheck,color:'admin'},SUPER_ADMIN:{label:'مدیر ارشد',icon:I.Crown,color:'admin'},DEVELOPER:{label:'توسعه‌دهنده',icon:I.Code2,color:'staff'}};
class RouteErrorBoundary extends React.Component {
 constructor(props){super(props);this.state={hasError:false}}
 static getDerivedStateFromError(){return {hasError:true}}
 componentDidUpdate(previous){if(previous.resetKey!==this.props.resetKey&&this.state.hasError)this.setState({hasError:false})}
 render(){if(this.state.hasError)return <main className="container page feature-page"><div className="page-hero"><h1>بارگذاری صفحه با مشکل روبه‌رو شد</h1><p>لطفاً دوباره تلاش کنید. اگر مشکل ادامه داشت، از صفحه اصلی وارد شوید.</p><button type="button" className="primary" onClick={()=>{this.setState({hasError:false});window.location.hash='#/home'}}>بازگشت به صفحه اصلی</button></div></main>;return this.props.children}
}
function NativePreloader(){
 return <div className="native-session-guard native-preloader tech3d-preloader" role="status" aria-live="polite" dir="rtl">
  <div className="tech3d-scene" aria-hidden="true">
   <div className="tech3d-orbit tech3d-orbit-one"><i/></div>
   <div className="tech3d-orbit tech3d-orbit-two"><i/></div>
   <div className="tech3d-orbit tech3d-orbit-three"><i/></div>
   <div className="tech3d-core"><span className="tech3d-core-face"/></div>
   <span className="tech3d-node tech3d-node-a"/><span className="tech3d-node tech3d-node-b"/><span className="tech3d-node tech3d-node-c"/>
  </div>
  <div className="tech3d-brand"><b>STATOUR<span>.</span></b><small>SMART AUTOMOTIVE PLATFORM</small></div>
  <div className="tech3d-loading"><div className="tech3d-loading-track"><i/></div><span>در حال آماده‌سازی سامانه</span></div>
 </div>;
}
function routeFromHash(){if(typeof window==='undefined')return 'home';let h=window.location.hash.slice(1);if(h.startsWith('/'))h=h.slice(1);h=h.split('?')[0];return h==='admin'?'admin:overview':(h||'home')}
function useGlobalSearchableSelects(){
 useEffect(()=>{
  const popup=document.createElement('div');
  popup.className='global-select-search';
  popup.hidden=true;
  popup.setAttribute('role','dialog');
  popup.setAttribute('aria-label','جستجو در گزینه‌ها');
  const search=document.createElement('input');
  search.type='search';
  search.className='global-select-search-input';
  search.placeholder='برای یافتن گزینه تایپ کنید...';
  search.setAttribute('aria-label','جستجو در گزینه‌ها');
  const list=document.createElement('div');
  list.className='global-select-search-list';
  list.id='global-select-search-options';
  list.setAttribute('role','listbox');
  popup.append(search,list);
  document.body.appendChild(popup);
  let activeSelect=null;
  let visibleOptions=[];
  const normalize=value=>String(value??'').normalize('NFD').replace(/[\u064B-\u065F\u0670]/g,'').replace(/ي/g,'ی').replace(/ك/g,'ک').toLocaleLowerCase('fa');
  const close=restoreFocus=>{
   const previous=activeSelect;
   activeSelect=null;
   popup.hidden=true;
   list.replaceChildren();
   search.value='';
   if(previous){previous.setAttribute('aria-expanded','false');if(restoreFocus&&previous.isConnected)previous.focus({preventScroll:true})}
  };
  const choose=option=>{
   if(!activeSelect||!option||option.disabled)return;
   const target=activeSelect;
   target.value=option.value;
   target.dispatchEvent(new Event('input',{bubbles:true}));
   target.dispatchEvent(new Event('change',{bubbles:true}));
   close(true);
  };
  const render=()=>{
   if(!activeSelect)return;
   const query=normalize(search.value);
   visibleOptions=Array.from(activeSelect.options).filter(option=>!option.hidden&&normalize(option.textContent).includes(query));
   list.replaceChildren();
   if(!visibleOptions.length){
    const empty=document.createElement('div');empty.className='global-select-search-empty';empty.textContent='موردی پیدا نشد';list.append(empty);return;
   }
   visibleOptions.forEach(option=>{
    const button=document.createElement('button');
    button.type='button';
    button.className='global-select-search-option'+(option.value===activeSelect.value?' selected':'');
    button.setAttribute('role','option');
    button.setAttribute('aria-selected',String(option.value===activeSelect.value));
    button.disabled=option.disabled;
    button.textContent=option.textContent.trim();
    button.addEventListener('click',()=>choose(option));
    list.append(button);
   });
  };
  const positionPopup=()=>{
   if(!activeSelect||!activeSelect.isConnected)return;
   const rect=activeSelect.getBoundingClientRect();
   const viewport=window.visualViewport;
   const viewTop=viewport?.offsetTop||0,viewLeft=viewport?.offsetLeft||0;
   const viewHeight=viewport?.height||window.innerHeight,viewWidth=viewport?.width||window.innerWidth;
   const width=Math.min(Math.max(rect.width,260),viewWidth-24);
   popup.style.width=width+'px';
   popup.style.left=(viewLeft+Math.max(12,Math.min(rect.left-viewLeft,viewWidth-width-12)))+'px';
   const below=viewTop+viewHeight-rect.bottom-12,above=rect.top-viewTop-12;
   const placeBelow=below>=Math.min(220,above)||below>=220;
   const available=Math.max(120,Math.min(360,placeBelow?below:above));
   popup.style.maxHeight=available+'px';
   popup.style.top=(placeBelow?rect.bottom+6:Math.max(viewTop+12,rect.top-Math.min(popup.offsetHeight,available)-6))+'px';
  };
  const open=select=>{
   if(!select||select.disabled||select.multiple||!select.isConnected)return;
   activeSelect=select;
   select.classList.add('global-searchable-native');
   select.setAttribute('aria-haspopup','listbox');
   select.setAttribute('aria-expanded','true');
   select.setAttribute('aria-controls',list.id);
   popup.hidden=false;
   search.value='';
   render();
   positionPopup();
   search.focus({preventScroll:true});
  };
  const onPointerDown=event=>{
   const target=event.target;
   if(popup.contains(target))return;
   const select=target instanceof Element?target.closest('select'):null;
   if(select&&!select.multiple){
    event.preventDefault();
    open(select);
   }else if(activeSelect)close(false);
  };
  const onKeyDown=event=>{
   if(event.key==='Escape'&&activeSelect){event.preventDefault();event.stopPropagation();close(true);return}
   if(activeSelect&&event.target===search){
    if(event.key==='Enter'){event.preventDefault();const first=list.querySelector('button:not(:disabled)');if(first)first.click()}
    return;
   }
   const select=event.target instanceof Element?event.target.closest('select'):null;
   if(select&&!select.multiple&&['Enter',' ','ArrowDown'].includes(event.key)){event.preventDefault();open(select)}
  };
  const onViewportChange=event=>{if(!activeSelect)return;if(event?.target&&popup.contains(event.target))return;if(!activeSelect.isConnected){close(false);return}positionPopup();};
  search.addEventListener('input',render);
  document.addEventListener('pointerdown',onPointerDown,true);
  document.addEventListener('keydown',onKeyDown,true);
  window.addEventListener('resize',onViewportChange);
  window.addEventListener('scroll',onViewportChange,true);
  window.visualViewport?.addEventListener('resize',onViewportChange);
  window.visualViewport?.addEventListener('scroll',onViewportChange);
  return()=>{
   document.removeEventListener('pointerdown',onPointerDown,true);
   document.removeEventListener('keydown',onKeyDown,true);
   window.removeEventListener('resize',onViewportChange);
   window.removeEventListener('scroll',onViewportChange,true);
   window.visualViewport?.removeEventListener('resize',onViewportChange);
   window.visualViewport?.removeEventListener('scroll',onViewportChange);
   popup.remove();
  };
 },[]);
}
function App(){
 const isNativeApp=Capacitor.isNativePlatform();
 useGlobalSearchableSelects();
 const lastBackPress=useRef(0);
 const [page,setPage]=useState(routeFromHash()),[cart,setCart]=useState([]),[cartOwner,setCartOwner]=useState(''),[parts,setParts]=useState(partsFallback),[vehicles,setVehicles]=useState([]),[suppliers,setSuppliers]=useState(suppliersFallback),[q,setQ]=useState(''),[cat,setCat]=useState('همه'),[brand,setBrand]=useState('همه'),[categories,setCategories]=useState([]),[brands,setBrands]=useState([]),[siteTexts,setSiteTexts]=useState({}),[siteMenus,setSiteMenus]=useState(null),[user,setUser]=useState(null),[modal,setModal]=useState(null),[active,setActive]=useState(null),[collection,setCollection]=useState(null),[toast,setToast]=useState(''),[compare,setCompare]=useState([]),[favorites,setFavorites]=useState(JSON.parse(localStorage.getItem('favorites')||'[]')),[messages,setMessages]=useState([]),[unread,setUnread]=useState(0),[notifications,setNotifications]=useState([]),[nUnread,setNUnread]=useState(0),[dashboard,setDashboard]=useState(null),[mobile,setMobile]=useState(false),[symptomDraft,setSymptomDraft]=useState(''),[authBooting,setAuthBooting]=useState(isNativeApp),[sessionCheckError,setSessionCheckError]=useState('');
const checkNativeSession=async()=>{if(!isNativeApp)return;const startedAt=Date.now();const finishBoot=async()=>{const remaining=Math.max(0,1150-(Date.now()-startedAt));if(remaining)await new Promise(resolve=>setTimeout(resolve,remaining));setAuthBooting(false)};const token=localStorage.getItem('access_token');if(!token){setUser(null);setModal('auth');setSessionCheckError('');await finishBoot();return}setAuthBooting(true);setSessionCheckError('');try{const currentUser=await api('/auth/me');setUser(currentUser);setModal(null)}catch(error){if(error.status===401||error.status===403){localStorage.removeItem('access_token');localStorage.removeItem('refresh_token');setUser(null);setModal('auth')}else{setSessionCheckError('ارتباط با سرور برقرار نشد. نشست شما پاک نشده است؛ اتصال اینترنت را بررسی و دوباره تلاش کنید.');setModal(null)}}finally{await finishBoot()}};
 useEffect(()=>{window.scrollTo(0,0)},[page]);
useEffect(()=>{if(!isNativeApp)return;let listener;let active=true;CapacitorApp.addListener('backButton',()=>{if(!active)return;const now=Date.now();if(routeFromHash()!=='home'){window.location.hash='#/home';setPage('home');lastBackPress.current=now;setToast('برای خروج، دوباره دکمه بازگشت را فشار دهید');return}if(now-lastBackPress.current<2000){CapacitorApp.exitApp();return}lastBackPress.current=now;setToast('برای خروج از اپ، یک بار دیگر دکمه بازگشت را بزنید');}).then(handle=>{listener=handle;if(!active)handle.remove()}).catch(()=>{});return()=>{active=false;listener?.remove()}},[isNativeApp]);
useEffect(()=>{try{let sessionId=sessionStorage.getItem('statour_analytics_session');if(!sessionId){sessionId=(window.crypto?.randomUUID?.()||('s-'+Date.now()+'-'+Math.random().toString(36).slice(2)));sessionStorage.setItem('statour_analytics_session',sessionId)}api('/admin/analytics/pageview',{method:'POST',body:JSON.stringify({path:window.location.pathname+'#/'+page,title:document.title,session_id:sessionId})}).catch(()=>{})}catch{}},[page]);
useEffect(()=>{if(!page.startsWith('product/'))return;let alive=true;const id=page.slice(8);api('/parts/'+id).then(part=>{if(alive)setActive(part)}).catch(()=>{if(alive)setActive(null)});return()=>{alive=false}},[page]);
useEffect(()=>{api('/parts').then(x=>{if(x?.length){setParts(x);setCart(rows=>rows.filter(item=>{if(item.offer_id)return true;const part=x.find(p=>String(p.id)===String(item.part_id||item.id));if(!part)return true;if(part.cart_enabled===false)return false;if(part.price_mode==='UNANNOUNCED'&&!cartCanUseWholesale(part))return false;if((part.price_mode==='CALL'||part.price_on_request)&&!cartCanUseWholesale(part))return false;return hasCartPrice(part)||cartCanUseWholesale(part)}))}}).catch(()=>{});api('/suppliers').then(x=>x?.length&&setSuppliers(x)).catch(()=>{});api('/vehicles').then(x=>Array.isArray(x)&&setVehicles(x)).catch(()=>{});api('/categories').then(x=>Array.isArray(x)&&setCategories(x)).catch(()=>{});api('/brands').then(x=>Array.isArray(x)&&setBrands(x)).catch(()=>{});api('/site-content').then(x=>x&&setSiteTexts(x)).catch(()=>{});api('/site-menu-config').then(x=>setSiteMenus(x?.configured&&Array.isArray(x.items)?x.items:null)).catch(()=>{});if(isNativeApp){checkNativeSession()}else{api('/auth/me').then(setUser).catch(()=>{})}const onHash=()=>setPage(routeFromHash());window.addEventListener('hashchange',onHash);return()=>window.removeEventListener('hashchange',onHash)},[]);
useEffect(()=>{const sidebar=document.querySelector('.role-panel-admin .role-layout>aside');const header=document.querySelector('.header');const footer=document.querySelector('footer');if(!sidebar||!header||!footer)return;const fitSidebarBetweenHeaderAndFooter=()=>{if(window.innerWidth<=760){sidebar.style.removeProperty('top');sidebar.style.removeProperty('height');sidebar.style.removeProperty('bottom');return}const headerBottom=Math.max(0,Math.min(window.innerHeight,header.getBoundingClientRect().bottom));const footerTop=footer.getBoundingClientRect().top;const availableBottom=Math.max(0,Math.min(window.innerHeight-headerBottom,window.innerHeight-footerTop));sidebar.style.setProperty('top',headerBottom+'px','important');sidebar.style.setProperty('height','auto','important');sidebar.style.setProperty('bottom',availableBottom+'px','important')};fitSidebarBetweenHeaderAndFooter();window.addEventListener('scroll',fitSidebarBetweenHeaderAndFooter,{passive:true});window.addEventListener('resize',fitSidebarBetweenHeaderAndFooter);const resizeObserver=typeof ResizeObserver!=='undefined'?new ResizeObserver(fitSidebarBetweenHeaderAndFooter):null;if(resizeObserver){resizeObserver.observe(header);resizeObserver.observe(footer)}return()=>{window.removeEventListener('scroll',fitSidebarBetweenHeaderAndFooter);window.removeEventListener('resize',fitSidebarBetweenHeaderAndFooter);if(resizeObserver)resizeObserver.disconnect();sidebar.style.removeProperty('top');sidebar.style.removeProperty('height');sidebar.style.removeProperty('bottom')}},[page,user]);
useEffect(()=>{localStorage.setItem('favorites',JSON.stringify(favorites))},[favorites]);
 useEffect(()=>{const href=siteTexts['site.identity.favicon']||'/favicon.svg';let link=document.querySelector('link[rel="icon"]');if(!link){link=document.createElement('link');link.rel='icon';document.head.appendChild(link)}link.href=href;link.type=/\\.svg(?:$|\\?)/i.test(href)?'image/svg+xml':'image/png'},[siteTexts]);
const cartOwnerKey=user?.id?('user:'+user.id):'guest';
useEffect(()=>{setCartOwner('');try{const saved=localStorage.getItem('store_cart:'+cartOwnerKey);const parsed=saved?JSON.parse(saved):[];setCart(Array.isArray(parsed)?parsed:[])}catch{setCart([])}setCartOwner(cartOwnerKey)},[user?.id]);
useEffect(()=>{if(cartOwner!==cartOwnerKey)return;localStorage.setItem('store_cart:'+cartOwnerKey,JSON.stringify(cart));localStorage.removeItem('store_cart')},[cart,cartOwner,cartOwnerKey]);
useEffect(()=>{const pages={
home:{title:'استاتور | مرجع جستجو و تأمین قطعات خودرو',description:'استاتور؛ مرجع جستجو و تأمین قطعات خودرو. جستجوی قطعات با نام، کد OEM و مدل خودرو، بررسی مشخصات و ارتباط با تأمین‌کنندگان.'},
catalog:{title:'کاتالوگ قطعات خودرو و جستجوی کد OEM | استاتور',description:'در کاتالوگ استاتور قطعات خودرو را بر اساس نام، کد OEM، برند و دسته‌بندی پیدا و مشخصات آن‌ها را بررسی کنید.'},
hunter:{title:'شکار بهترین پیشنهاد قطعات خودرو | استاتور',description:'برای قطعه موردنیاز استعلام ثبت کنید و پیشنهادهای تأمین‌کنندگان را از نظر قیمت و زمان تحویل مقایسه کنید.'},
'missing-part':{title:'درخواست تأمین قطعه ناموجود | استاتور',description:'مشخصات قطعه‌ای را که در کاتالوگ پیدا نکردید ثبت کنید تا تیم تأمین استاتور برای یافتن فروشنده و قیمت پیگیری کند.'},
'marketplace-stores':{title:'بازارگاه استاتور | مغازه‌داران',description:'فهرست فروشگاه‌های مغازه‌داران قطعات خودرو در بازارگاه استاتور؛ جستجو و مشاهده فروشگاه‌ها.'},
suppliers:{title:'شبکه تأمین‌کنندگان قطعات خودرو | استاتور',description:'با شبکه تأمین‌کنندگان قطعات خودرو در استاتور آشنا شوید و برای تأمین قطعه موردنیاز ارتباط بگیرید.'},
contact:{title:'تماس با ما و پشتیبانی استاتور',description:'با تیم استاتور تماس بگیرید یا درخواست پشتیبانی خود را از طریق فرم تماس و سامانه پیگیری تیکت ثبت کنید.'},
symptoms:{title:'قطعه‌یابی با شرح مشکل خودرو | راهنمای استاتور',description:'علائم و مشکل خودروی خود را توضیح دهید و مسیرهای احتمالی بررسی و قطعات مرتبط را بشناسید.'},
garage:{title:'خودروهای من | استاتور',description:'خودروهای خود را در حساب استاتور مدیریت کنید.'},
vin:{title:'استعلام شناسه خودرو | استاتور',description:'از ابزارهای استاتور برای بررسی و پیگیری اطلاعات خودرو استفاده کنید.'}
};
const productId=page.startsWith('product/')?page.slice(8):null;
const product=productId?(active&&String(active.id)===productId?active:parts.find(p=>String(p.id)===productId)):null;
const meta=productId?{title:(product?.name||'جزئیات قطعه')+' | استاتور',description:product?[product.description,product.brand&&('برند '+product.brand),product.oem&&('کد OEM '+product.oem),'مشاهده مشخصات فنی و پیشنهادهای تأمین در استاتور.'].filter(Boolean).join(' ').slice(0,300):'مشاهده مشخصات فنی، کد OEM و پیشنهادهای تأمین قطعات خودرو در استاتور.'}:(pages[page]||{title:'حساب کاربری و خدمات استاتور | تأمین هوشمند قطعات خودرو',description:'مدیریت درخواست‌ها، پیام‌ها، سفارش‌ها و خدمات حساب کاربری در پلتفرم استاتور.'});
document.title=siteMenus?.find(item=>item.target===page)?.pageTitle||siteTexts['site.tabs.title.'+page]||meta.title;
const setMeta=(key,value,attr='name')=>{let el=document.head.querySelector('meta['+attr+'="'+key+'"]');if(!el){el=document.createElement('meta');el.setAttribute(attr,key);document.head.appendChild(el)}el.setAttribute('content',value)};
setMeta('description',meta.description);
setMeta('robots',page.startsWith('admin:')||page.startsWith('supplier:')||page.startsWith('shopkeeper:')||page.startsWith('staff:')||['dashboard','messages','notifications','orders','rfqs','my-tickets','cart','payment-result'].includes(page)?'noindex,nofollow':'index,follow');
setMeta('og:type','website','property');setMeta('og:locale','fa_IR','property');setMeta('og:site_name','استاتور','property');setMeta('og:title',meta.title,'property');setMeta('og:description',meta.description,'property');setMeta('og:url',window.location.href.split('#')[0],'property');
setMeta('twitter:card','summary','name');setMeta('twitter:title',meta.title);setMeta('twitter:description',meta.description);
let ld=document.getElementById('statour-structured-data');if(!ld){ld=document.createElement('script');ld.id='statour-structured-data';ld.type='application/ld+json';document.head.appendChild(ld)}
const graph=[{'@type':'Organization','@id':window.location.origin+'/#organization','name':'استاتور','alternateName':'Statour','description':'پلتفرم جستجو، شناخت و تأمین هوشمند قطعات خودرو','logo':window.location.origin+'/favicon.svg'},{'@type':'WebSite','@id':window.location.origin+'/#website','url':window.location.origin+'/','name':'استاتور','inLanguage':'fa-IR','publisher':{'@id':window.location.origin+'/#organization'}}];
if(product){const item={'@type':'Product','@id':window.location.origin+'/#product-'+product.id,'name':product.name,'url':window.location.origin+'/#/product/'+product.id,'inLanguage':'fa-IR'};if(product.description)item.description=product.description;if(product.oem)item.sku=String(product.oem);if(product.brand)item.brand={'@type':'Brand','name':product.brand};graph.push(item)}
ld.textContent=JSON.stringify({'@context':'https://schema.org','@graph':graph});
const main=document.querySelector('#root main, #root .page, #root .hero');if(main){main.id='main-content';if(main.tagName.toLowerCase()!=='main')main.setAttribute('role','main')}
},[page,active?.id,parts]);
useEffect(()=>{if(!user)return;const tick=()=>{api('/messages/inbox').then(setMessages).catch(()=>{});api('/messages/unread-count').then(x=>setUnread(x.count)).catch(()=>{});api('/notifications').then(setNotifications).catch(()=>{});api('/notifications/unread-count').then(x=>setNUnread(x.count)).catch(()=>{})};tick();const id=setInterval(tick,5000);return()=>clearInterval(id)},[user]);
useEffect(()=>{if(toast){const t=setTimeout(()=>setToast(''),3500);return()=>clearTimeout(t)}},[toast]);
useEffect(()=>{if(!user?.id)return;api('/marketing/events',{method:'POST',body:JSON.stringify({event:'PAGE_VIEW',entity_id:page,metadata:{native:isNativeApp}})}).catch(()=>{})},[page,user?.id]);
useEffect(()=>{if(!user?.id||!page.startsWith('product/'))return;api('/marketing/events',{method:'POST',body:JSON.stringify({event:'PRODUCT_VIEW',entity_id:page.slice(8),metadata:{native:isNativeApp}})}).catch(()=>{})},[page,user?.id]);
const cats=['همه',...categories.map(x=>x.name)];const brandNames=['همه',...brands.map(x=>x.name)];const filtered=useMemo(()=>parts.filter(p=>(!q||`${p.name} ${p.oem} ${p.brand}`.toLowerCase().includes(q.toLowerCase()))&&(cat==='همه'||p.category===cat)&&(brand==='همه'||p.brand===brand)),[parts,q,cat,brand]);
const go=p=>{setPage(p);if(typeof window!=='undefined'){const hash='#/'+p;if(window.location.hash!==hash)window.location.hash=hash}setMobile(false);window.scrollTo({top:0,behavior:'smooth'});if(p==='dashboard'&&user)api('/users/dashboard').then(setDashboard).catch(()=>{})};
const logout=async()=>{try{await api('/auth/logout',{method:'POST'})}catch{}localStorage.removeItem('access_token');localStorage.removeItem('refresh_token');setCart([]);setUser(null);setDashboard(null);setSessionCheckError('');setAuthBooting(false);setPage('home');if(isNativeApp){window.location.hash='#/home';setModal('auth')}setToast('با موفقیت خارج شدید')};
const accountTarget=user=>user?.role==='CUSTOMER'?'dashboard':user?.role==='WORKSHOP'?'workshop':user?.role==='SHOPKEEPER'?'shopkeeper:overview':user?.role==='SUPPLIER'||user?.role==='SUPPLIER_ADMIN'?'supplier:overview':user?.role==='STAFF'?'staff:overview':user?.role==='DEVELOPER'?'developer:overview':'admin:overview';
 const authSuccess=u=>{setUser(u);setAuthBooting(false);setSessionCheckError('');setModal(null);setToast('ورود با موفقیت انجام شد');go(isNativeApp?'home':accountTarget(u))};
const addToCart=(part,requestedQuantity=1)=>{if(!part?.id)return;if(user?.id)api('/marketing/events',{method:'POST',body:JSON.stringify({event:'ADD_TO_CART',entity_id:part.id,metadata:{quantity:Math.max(1,Number(requestedQuantity)||1)}})}).catch(()=>{});if(cartIsDisabled(part)||part.cart_enabled===false){setToast(part.cart_disabled_reason||'خرید آنلاین این محصول فعلاً غیرفعال است');return;}if(part.price_mode==='UNANNOUNCED'&&!cartCanUseWholesale(part)){setToast('قیمت این کالا هنوز اعلام نشده است');return;}if((part.price_mode==='CALL'||part.price_on_request)&&!cartCanUseWholesale(part)&&!hasCartPrice(part)){setToast('برای دریافت قیمت این قطعه، درخواست استعلام ثبت کنید');return}if(!hasCartPrice(part)){setToast('قیمت این کالا هنوز اعلام نشده است');return}const stock=Math.max(0,Number(part.stock)||0);const minimumOrder=cartMinimumQuantity(part);const amount=Math.max(minimumOrder,Math.floor(Number(requestedQuantity)||1));const current=cart.find(x=>x.id===part.id)?.quantity||0;const next=current+amount;setCart(rows=>{const found=rows.find(x=>x.id===part.id);if(found)return rows.map(x=>x.id===part.id?{...x,quantity:next}:x);return [...rows,{id:part.id,name:part.name,oem:part.oem,price:Number(part.price)||0,wholesale_price:part.wholesale_price==null?null:Number(part.wholesale_price),wholesale_min_qty:Number(part.wholesale_min_qty)||1,sales_mode:part.sales_mode||'BOTH',stock,image_url:part.image_url||'',quantity:next}]});setToast(amount.toLocaleString('fa-IR')+' عدد به سبد خرید اضافه شد')};const addMarketplaceOffer=offer=>{const key='market-offer-'+offer.offer_id;setCart(rows=>rows.some(x=>x.id===key)?rows.map(x=>x.id===key?{...x,quantity:Math.min(Number(x.stock)||1,x.quantity+1)}:x):[...rows,{id:key,part_id:offer.part_id,offer_id:offer.offer_id,name:offer.name,oem:offer.oem,price:Number(offer.price),stock:Number(offer.stock),warranty:offer.warranty||'',image_url:offer.image_url||'',store_name:offer.store_name,quantity:1}]);setToast('پیشنهاد فروش به سبد خرید اضافه شد')};const toggleFav=id=>{if(user?.id)api('/marketing/events',{method:'POST',body:JSON.stringify({event:'FAVORITE',entity_id:id})}).catch(()=>{});setFavorites(x=>x.includes(id)?x.filter(v=>v!==id):[...x,id])};
const toggleCompare=id=>setCompare(x=>x.includes(id)?x.filter(v=>v!==id):x.length>=3?(setToast('حداکثر ۳ قطعه قابل مقایسه است'),x):[...x,id]);
const sendNewMessage=(recipient,subject='گفتگوی جدید')=>{if(!user){setToast('برای ارسال پیام وارد حساب شوید');setModal('auth');return}setActive({recipient_user_id:recipient,subject});setModal('message')};
return <div className={'app'+(isNativeApp?' native-app':'')+(page.startsWith('product/')?' product-detail-route':'')}><a className="skip-link" href="#main-content">پرش به محتوای اصلی</a>{isNativeApp?<AndroidTopBar user={user} cartCount={cart.reduce((n,x)=>n+x.quantity,0)} onAuth={()=>setModal('auth')} onCart={()=>go('cart')} onProfile={()=>go('personal-profile')} onNavigate={go}/>:<Header page={page} go={go} q={q} setQ={setQ} cartCount={cart.reduce((n,x)=>n+x.quantity,0)} user={user} logout={logout} onAuth={()=>setModal('auth')} unread={unread} nUnread={nUnread} mobile={mobile} setMobile={setMobile} texts={siteTexts} siteMenus={siteMenus}/ >}
{page==='contact'&&<ContactPage user={user} setToast={setToast} texts={siteTexts}/> }
{page==='my-tickets'&&<MySupportTickets user={user} onAuth={()=>setModal('auth')}/>}
{page.startsWith('voice-results/')&&<VoiceSearchResultPage trackingCode={page.slice('voice-results/'.length)}/>}
{page==='home'&&(isNativeApp?<AndroidHome go={go} parts={filtered} cats={cats} q={q} setQ={setQ} cat={cat} setCat={setCat} user={user} openPhoto={()=>setModal('photo')} openMissing={()=>setModal('missingPart')} open={p=>{setActive(p);go('product/'+p.id)}}/>:<Home go={go} parts={parts} suppliers={suppliers} categories={categories} vehicles={vehicles} user={user} onAuth={()=>setModal('auth')} openPhoto={()=>setModal('photo')} openFinder={()=>setModal('vehicleFinder')} openMissing={()=>setModal('missingPart')} openCollection={data=>{setCollection(data);setModal('collection')}} q={q} setQ={setQ} cats={cats} setCat={setCat} texts={siteTexts} open={p=>{setActive(p);go('product/'+p.id)}} onSymptomTranscript={text=>{setSymptomDraft(text);go('symptoms')}}/>) }
{page==='hunter'&&<BestOfferHunter parts={parts} user={user} onAuth={()=>setModal('auth')} go={go} setToast={setToast}/>}
{page==='missing-part'&&<RouteErrorBoundary resetKey={page}><MissingPartRequestPage/></RouteErrorBoundary>}{page==='missing-requests'&&<MyMissingPartRequests user={user} onAuth={()=>setModal('auth')}/ >}
{page==='symptoms'&&<SymptomPartFinder parts={parts} go={go} setQ={setQ} initialProblem={symptomDraft}/>}
{page==='cart'&&<StoreCartPage cart={cart} setCart={setCart} user={user} onAuth={()=>setModal('auth')} go={go}/>}
{page==='payment-result'&&<PaymentResultPage go={go}/>}{page==='marketplace-apply'&&<MarketplaceApplyPage user={user} onAuth={()=>setModal('auth')} onRegistered={setUser} go={go}/ >}
{page==='marketplace-stores'&&<RouteErrorBoundary resetKey={page}><MarketplaceStoresDirectory go={go}/></RouteErrorBoundary>}{page==='marketplace'&&<RouteErrorBoundary resetKey={page}><MarketplaceBrowsePage addToCart={addMarketplaceOffer} go={go}/></RouteErrorBoundary>}{page.startsWith('marketplace-shop/')&&<RouteErrorBoundary resetKey={page}><MarketplaceShopPage slug={page.slice('marketplace-shop/'.length)} go={go}/></RouteErrorBoundary>}{page==='catalog'&&<Catalog texts={siteTexts} addToCart={addToCart} vehicles={vehicles} parts={filtered} cats={cats} cat={cat} setCat={setCat} brands={brandNames} brand={brand} setBrand={setBrand} q={q} setQ={setQ} favorites={favorites} toggleFav={toggleFav} compare={compare} toggleCompare={toggleCompare} user={user} onAuth={()=>setModal('auth')} open={p=>{setActive(p);go('product/'+p.id)}}/>}
{page.startsWith('product/')&&<PartModal part={(active&&String(active.id)===page.slice(8)?active:null)||parts.find(p=>String(p.id)===page.slice(8))} texts={siteTexts} close={()=>go('catalog')} addToCart={addToCart} onRfq={()=>{if(!user){setModal('auth')}else setModal('rfq')}}/>}
{page==='suppliers'&&<Suppliers texts={siteTexts} suppliers={suppliers} send={sendNewMessage}/>}{page==='workshops'&&<WorkshopDirectoryPage/>}
{page==='personal-profile'&&<PersonalUserProfile user={user} go={go} onUserUpdate={setUser} logout={isNativeApp?logout:undefined}/ >}
{page==='dashboard'&&<Dashboard texts={siteTexts} user={user} data={dashboard} go={go} setModal={setModal} unread={unread} nUnread={nUnread} logout={isNativeApp?logout:undefined}/>}
{page==='messages'&&<Messages messages={messages} setMessages={setMessages} user={user} setToast={setToast} go={go}/>}
{page==='notifications'&&<Notifications data={notifications} setNotifications={setNotifications} setUnread={setNUnread} go={go}/ >}
{page==='marketing-preferences'&&<RoleGuard user={user} roles={['CUSTOMER','WORKSHOP','SHOPKEEPER','SUPPLIER','SUPPLIER_ADMIN']}><MarketingPreferences go={go}/></RoleGuard>}
{page==='orders'&&<OrdersPage user={user} onAuth={()=>setModal('auth')} go={go}/ >}
{page==='workshop'&&<WorkshopPage user={user} vehicles={vehicles} onAuth={()=>setModal('auth')}/ >}
{page==='rfqs'&&<MyRFQs user={user} onAuth={()=>setModal('auth')}/ >}
{page==='garage'&&<GaragePage vehicles={vehicles} user={user} onAuth={()=>setModal('auth')}/>}
{page==='vin'&&<VinLookupPage user={user} onAuth={()=>setModal('auth')}/>}
{page==='returns'&&<ReturnsPage user={user} onAuth={()=>setModal('auth')}/>}
{page==='warranty'&&<WarrantyVerifyPage/>}
{page.startsWith('developer:')&&<RoleGuard user={user} roles={['DEVELOPER','ADMIN','SUPER_ADMIN']}><RolePanel role={user?.role} go={go} page={page} logout={isNativeApp?logout:undefined} setToast={setToast}/></RoleGuard>}{page.startsWith('admin:shopkeepers:')&&<RoleGuard user={user} roles={['ADMIN','SUPER_ADMIN']}><ShopkeeperManagementWorkspace go={go} page={page} logout={isNativeApp?logout:undefined}/></RoleGuard>}{page.startsWith('admin:store:')&&<RoleGuard user={user} roles={['ADMIN','SUPER_ADMIN']}><StoreManagementWorkspace go={go} page={page} logout={isNativeApp?logout:undefined}/></RoleGuard>}
{page.startsWith('admin:')&&!page.startsWith('admin:shopkeepers:')&&<RoleGuard user={user} roles={['ADMIN','SUPER_ADMIN']}><RolePanel role={user?.role} go={go} page={page} logout={isNativeApp?logout:undefined} siteMenus={siteMenus} setSiteMenus={setSiteMenus}/></RoleGuard>}
{page.startsWith('supplier:')&&<RoleGuard user={user} roles={['SUPPLIER','SUPPLIER_ADMIN']}><RolePanel role={user?.role} go={go} page={page} logout={isNativeApp?logout:undefined}/></RoleGuard>}{page.startsWith('shopkeeper:')&&<RoleGuard user={user} roles={['SHOPKEEPER']}><RolePanel role='SHOPKEEPER' go={go} page={page} logout={isNativeApp?logout:undefined} setToast={setToast}/></RoleGuard>}
{page.startsWith('staff:')&&<RoleGuard user={user} roles={['STAFF']}><RolePanel role='STAFF' go={go} page={page} logout={isNativeApp?logout:undefined} setToast={setToast}/></RoleGuard>}
{!isNativeApp&&<Footer go={go} texts={siteTexts}/ >}{isNativeApp&&<AndroidBottomNav page={page} go={go} user={user} accountTarget={user?'personal-profile':accountTarget(user)} onAuth={()=>setModal('auth')}/ >}{!isNativeApp&&page!=='symptoms'&&page!=='home'&&<button type="button" className="symptom-float" onClick={()=>go('symptoms')}><I.Stethoscope/><span><b>قطعه‌یابی با شرح مشکل</b><small>راهنمای انتخاب قطعه</small></span><I.ArrowLeft/></button>}{compare.length>0&&<CompareBar count={compare.length} clear={()=>setCompare([])} onOpen={()=>setModal('compare')}/>}
{isNativeApp&&authBooting&&<NativePreloader/>}{isNativeApp&&sessionCheckError&&!authBooting&&<div className="native-session-guard" role="alert"><div className="native-session-card"><I.WifiOff size={30}/><b>اتصال به سرور برقرار نشد</b><span>{sessionCheckError}</span><button type="button" className="primary" onClick={checkNativeSession}>تلاش دوباره</button></div></div>}{modal==='missingPart'&&<MissingPartRequestModal user={user} close={()=>setModal(null)}/>} {modal==='auth'&&<AuthModal native={isNativeApp} close={isNativeApp?()=>{}:()=>setModal(null)} success={authSuccess}/>} {modal==='photo'&&<Modal close={()=>setModal(null)}><div className="ux-modal-shell"><div className="ux-modal-head"><div><span className="eyebrow">PHOTO IDENTIFICATION</span><h2>شناسایی قطعه با تصویر</h2><p>عکس قطعه را بفرست تا درخواست بررسی کارشناسی ثبت شود.</p></div><button type="button" className="ux-modal-close" onClick={()=>setModal(null)} aria-label="بستن"><I.X/></button></div><ImagePartFinder user={user} onAuth={()=>setModal('auth')} openPart={p=>{setActive(p);go('product/'+p.id)}}/></div></Modal>} {modal==='vehicleFinder'&&<Modal close={()=>setModal(null)}><div className="ux-modal-shell"><div className="ux-modal-head"><div><span className="eyebrow">SMART VEHICLE MATCH</span><h2>جستجو و تطبیق قطعه با خودرو</h2><p>نام قطعه، کد OEM یا مدل خودرو را انتخاب کن.</p></div><button type="button" className="ux-modal-close" onClick={()=>setModal(null)} aria-label="بستن"><I.X/></button></div><VehiclePartsFinder vehicles={vehicles} texts={siteTexts} user={user} onAuth={()=>setModal('auth')} openPart={p=>{setActive(p);go('product/'+p.id)}}/></div></Modal>} {modal==='collection'&&<CollectionModal data={collection} close={()=>setModal(null)} openPart={p=>{setActive(p);go('product/'+p.id)}}/>} {modal==='part'&&<PartModal part={active} texts={siteTexts} close={()=>setModal(null)} addToCart={addToCart} onRfq={()=>{if(!user){setModal('auth')}else setModal('rfq')}}/>} {modal==='rfq'&&<RFQModal part={active} close={()=>setModal(null)} setToast={setToast}/>} {modal==='compare'&&<CompareModal parts={parts} ids={compare} close={()=>setModal(null)}/>} {modal==='message'&&<MessageModal data={active} close={()=>setModal(null)} setToast={setToast}/>} {toast&&<div className="toast"><I.CheckCircle2/> {toast}</div>}
</div>}


function SymptomPartFinder({parts=[],go,setQ,initialProblem=''}){
 const [problem,setProblem]=useState(initialProblem||'');
 const [noise,setNoise]=useState('نامشخص');
 const [when,setWhen]=useState('فقط با روشن شدن کولر');
 const [place,setPlace]=useState('نامشخص');
 const [result,setResult]=useState(false);
 const rules=[
  {keys:['کولر','تهویه','ac','air condition'],title:'صدای غیرعادی هنگام کار کولر',items:[
   {name:'موتور دمنده (بلوور) و پروانه',why:'اگر صدا از داخل کابین و متناسب با دور فن تغییر می‌کند، این بخش‌ها می‌توانند درگیر باشند.',search:'بلوور'},
   {name:'کمپرسور کولر و کلاچ آن',why:'اگر صدا دقیقاً با درگیر شدن کولر شروع می‌شود، کمپرسور، کلاچ یا یاتاقان آن از گزینه‌های بررسی هستند.',search:'کمپرسور کولر'},
   {name:'تسمه و هرزگرد/تسمه‌سفت‌کن',why:'سوت یا جیغ از محفظه موتور می‌تواند با تسمه یا پولی‌ها مرتبط باشد.',search:'تسمه کولر'},
   {name:'فن کندانسور و اتصالات لوله‌ها',why:'لرزش، برخورد پره یا شل بودن پایه‌ها و لوله‌ها هم ممکن است صدا ایجاد کند.',search:'فن کندانسور'}
  ],checks:['کولر را خاموش و روشن کنید و فقط زمان شروع صدا را یادداشت کنید.','با تغییر سرعت فن کابین بررسی کنید آیا شدت صدا تغییر می‌کند.','بدون نزدیک شدن به قطعات متحرک، محل تقریبی صدا را از داخل کابین یا بیرون مشخص کنید.']},
  {keys:['ترمز','سوت چرخ','صدای چرخ'],title:'صدای غیرعادی در ناحیه ترمز یا چرخ',items:[
   {name:'لنت ترمز',why:'سوت هنگام ترمزگیری می‌تواند با لنت یا تماس سطحی مرتبط باشد.',search:'لنت ترمز'},
   {name:'دیسک ترمز',why:'لرزش یا صدای سایشی ممکن است نیازمند بررسی دیسک و سطح تماس باشد.',search:'دیسک ترمز'},
   {name:'بلبرینگ چرخ',why:'صدای زوزه که با سرعت خودرو تغییر می‌کند می‌تواند از مجموعه چرخ باشد.',search:'بلبرینگ چرخ'}
  ],checks:['مشخص کنید صدا فقط هنگام ترمزگیری است یا در حرکت عادی هم شنیده می‌شود.','به لرزش پدال، کشیدن خودرو یا کاهش عملکرد ترمز توجه کنید.']},
  {keys:['استارت','روشن نمی','باتری'],title:'مشکل روشن شدن خودرو',items:[
   {name:'باتری',why:'ضعف برق یا افت ولتاژ یکی از احتمال‌هاست.',search:'باتری خودرو'},
   {name:'استارت و اتصالات',why:'صدای تق‌تق یا چرخش کند ممکن است از استارت یا اتصالات برق باشد.',search:'استارت خودرو'},
   {name:'دینام',why:'اگر مشکل شارژ یا روشن شدن چراغ باتری وجود دارد، سیستم شارژ هم باید بررسی شود.',search:'دینام'}
  ],checks:['شدت نور چراغ‌ها هنگام استارت را مشاهده کنید.','توجه کنید صدای استارت وجود دارد یا موتور اصلاً نمی‌چرخد.']}
 ];
 const normalized=problem.toLowerCase();
 const matched=rules.find(r=>r.keys.some(k=>normalized.includes(k)))||null;
 const candidates=matched?matched.items:[{name:'سیستم مرتبط با شرح مشکل',why:'شرح مشکل برای محدود کردن قطعات کافی نیست؛ جزئیات بیشتری لازم است.',search:''}];
 const related=matched?parts.filter(p=>matched.items.some(i=>[i.search,p.name,p.category].filter(Boolean).some(v=>String(v).toLowerCase().includes(String(v).toLowerCase())&&String(p.name+' '+p.category+' '+p.oem).toLowerCase().includes(String(i.search).toLowerCase())))):[]; 
 const analyze=()=>{setResult(true)};
 const openCatalog=term=>{setQ(term);go('catalog')};
 return <main className="container page symptom-page">
  <header className="symptom-hero"><span className="eyebrow">STATOUR SYMPTOM GUIDE</span><h1>قطعه‌یابی با توضیح مشکل</h1><p>مشکل خودرو را مثل گفت‌وگو با تعمیرکار توصیف کن؛ استاتور چند مسیر احتمالی برای بررسی و پیدا کردن قطعه پیشنهاد می‌دهد.</p></header>
  <section className="symptom-input card"><label>چه مشکلی مشاهده می‌کنی؟<textarea rows="3" value={problem} onChange={e=>{setProblem(e.target.value);setResult(false)}} placeholder="مثلاً: وقتی کولر را روشن می‌کنم از داخل موتور صدای جیرجیر می‌آید..."/></label>
   <div className="symptom-fields"><label>نوع صدا<select value={noise} onChange={e=>setNoise(e.target.value)}><option>نامشخص</option><option>سوت یا جیغ</option><option>تق‌تق یا ضربه</option><option>غرغر یا زوزه</option><option>سایش یا خرخر</option><option>لرزش و جیرجیر</option></select></label>
   <label>چه زمانی رخ می‌دهد؟<select value={when} onChange={e=>setWhen(e.target.value)}><option>فقط با روشن شدن کولر</option><option>هنگام ترمزگیری</option><option>هنگام استارت</option><option>در حرکت و با افزایش سرعت</option><option>همیشه</option></select></label>
   <label>محل تقریبی صدا<select value={place} onChange={e=>setPlace(e.target.value)}><option>نامشخص</option><option>داخل کابین</option><option>محفظه موتور</option><option>نزدیک یکی از چرخ‌ها</option></select></label></div>
   <button className="primary" type="button" disabled={!problem.trim()} onClick={analyze}>بررسی احتمالات و قطعات مرتبط <I.Search/></button>
  </section>
  {result&&<section className="symptom-results">
   <div className="symptom-result-heading"><span className="eyebrow">POSSIBLE DIRECTIONS</span><h2>{matched?matched.title:'برای راهنمایی دقیق‌تر، جزئیات بیشتری لازم است'}</h2><p>برداشت اولیه از توضیح شما: «{problem}» · نوع صدا: {noise} · زمان: {when} · محل: {place}</p></div>
   {matched?<><div className="symptom-candidates">{candidates.map((item,i)=><article className="symptom-candidate" key={item.name}><span>{(i+1).toLocaleString('fa-IR')}</span><div><h3>{item.name}</h3><p>{item.why}</p><button type="button" onClick={()=>openCatalog(item.search)}>جست‌وجوی این قطعه در کاتالوگ <I.ArrowLeft/></button></div></article>)}</div>
   <div className="symptom-checks"><h3>چه چیزهایی را می‌توانی بدون باز کردن قطعات مشاهده کنی؟</h3><ul>{matched.checks.map(x=><li key={x}>{x}</li>)}</ul></div></>:<div className="symptom-checks"><p>برای نمونه، زمان وقوع، نوع صدا، محل تقریبی و اینکه مشکل با تغییر سرعت خودرو یا روشن/خاموش کردن یک سیستم تغییر می‌کند را توضیح بده. فعلاً از روی این شرح نمی‌توان قطعه مشخصی پیشنهاد کرد.</p></div>}
   <div className="symptom-safety"><I.AlertTriangle/><p><b>توجه:</b> این راهنما تشخیص قطعی یا جایگزین بازدید تعمیرکار نیست. اگر صدای فلزی شدید، دود یا بوی سوختگی، افت عملکرد ترمز/فرمان، داغ شدن یا هشدار جدی خودرو وجود دارد، رانندگی را متوقف و خودرو را ایمن بررسی کنید. قطعات متحرک و مدار کولر را خودتان باز نکنید.</p></div>
   <p className="symptom-footnote">پیشنهادها احتمالی‌اند؛ پیش از خرید، سازگاری قطعه با مدل و سال خودرو، کد OEM و نظر متخصص را بررسی کنید.</p>
  </section>}
 </main>
}

function BestOfferHunter({parts=[],user,onAuth,go,setToast}){
 const [partId,setPartId]=useState('');
 const [quantity,setQuantity]=useState(1);
 const [priority,setPriority]=useState('balanced');
 const [requestId,setRequestId]=useState(null);
 const [offers,setOffers]=useState([]);
 const [loading,setLoading]=useState(false);
 const [submitting,setSubmitting]=useState(false);
 const [note,setNote]=useState('');
 const selected=parts.find(p=>String(p.id)===String(partId));
 const loadOffers=async id=>{
  setLoading(true);
  try{
   const rows=await api('/rfqs/mine');
   const row=(Array.isArray(rows)?rows:[]).find(x=>Number(x.id)===Number(id));
   setOffers(row?.quotes||[]);
   if(!row?.quotes?.length)setNote('هنوز پیشنهادی ثبت نشده است. با ثبت پیشنهاد از سوی فروشنده‌ها، همین‌جا مقایسه در دسترس قرار می‌گیرد.');
   else setNote('');
  }catch(e){setNote(e.message||'دریافت پیشنهادها انجام نشد.')}
  finally{setLoading(false)}
 };
 const start=async e=>{
  e.preventDefault();
  if(!user){onAuth();return}
  if(!selected){setNote('ابتدا قطعه موردنظر را انتخاب کنید.');return}
  setSubmitting(true);setNote('');
  try{
   const row=await api('/rfqs',{method:'POST',body:JSON.stringify({part_id:Number(partId),quantity:Number(quantity),note:'درخواست از شکارچی بهترین پیشنهاد استاتور؛ اولویت مقایسه: '+({balanced:'متعادل',price:'کمترین قیمت',quality:'کیفیت و اعتبار',delivery:'ارسال سریع'}[priority])})});
   setRequestId(row.id);setOffers([]);setNote('درخواست شما برای تأمین‌کنندگان ثبت شد. پس از دریافت قیمت‌ها، دکمه «به‌روزرسانی پیشنهادها» را بزنید.');
  }catch(e){setNote(e.message||'ثبت درخواست ناموفق بود.')}
  finally{setSubmitting(false)}
 };
 const ranked=useMemo(()=>{
  if(!offers.length)return [];
  const prices=offers.map(x=>Number(x.unit_price)||0).filter(x=>x>0),days=offers.map(x=>Number(x.delivery_days)||0);
  const minP=Math.min(...prices),maxP=Math.max(...prices),minD=Math.min(...days),maxD=Math.max(...days);
  const weights=priority==='price'?{price:.65,quality:.2,delivery:.15}:priority==='quality'?{price:.2,quality:.65,delivery:.15}:priority==='delivery'?{price:.2,quality:.2,delivery:.6}:{price:.4,quality:.35,delivery:.25};
  return offers.map(o=>{
   const p=Number(o.unit_price)||0,d=Number(o.delivery_days)||0,r=Number(o.rating)||0;
   const priceScore=maxP===minP?100:100*(maxP-p)/(maxP-minP);
   const deliveryScore=maxD===minD?100:100*(maxD-d)/(maxD-minD);
   const qualityScore=Math.min(100,(r/5)*80+(o.verified?20:0));
   return {...o,score:Math.round(priceScore*weights.price+qualityScore*weights.quality+deliveryScore*weights.delivery)};
  }).sort((a,b)=>b.score-a.score);
 },[offers,priority]);
 return <main className="container page hunter-page">
  <div className="hunter-hero"><span className="eyebrow">STATOUR SMART SOURCING</span><h1>شکارچی بهترین پیشنهاد</h1><p>یک درخواست ثبت کن؛ استاتور پیشنهاد فروشنده‌ها را جمع می‌کند و بر اساس اولویت تو مقایسه می‌کند.</p><div className="hunter-points"><span><I.BadgeCheck/> قیمت شفاف</span><span><I.ShieldCheck/> اعتبار فروشنده</span><span><I.Truck/> زمان ارسال</span><span><I.Award/> برند و کیفیت</span></div></div>
  <div className="hunter-layout">
   <form className="hunter-form" onSubmit={start}><h2>درخواست مقایسه پیشنهادها</h2><p>قطعه و معیار انتخاب را مشخص کن تا استاتور استعلام را برای فروشندگان ارسال کند.</p>
    <label>قطعه موردنظر<select value={partId} onChange={e=>setPartId(e.target.value)} required><option value="">انتخاب از کاتالوگ قطعات</option>{parts.map(p=><option key={p.id} value={p.id}>{p.name} · {p.brand||'بدون برند'} · {p.oem}</option>)}</select></label>
    {selected&&<div className="hunter-part-summary"><b>{selected.name}</b><span>برند: {selected.brand||'ثبت نشده'} · OEM: {selected.oem||'ثبت نشده'}</span><small>قیمت مرجع کاتالوگ: {money(selected.price)}</small></div>}
    <label>تعداد<input type="number" min="1" max="1000" value={quantity} onChange={e=>setQuantity(Math.max(1,Math.min(1000,Number(e.target.value)||1)))}/></label>
    <label>اولویت انتخاب<select value={priority} onChange={e=>setPriority(e.target.value)}><option value="balanced">متعادل؛ قیمت، کیفیت و ارسال</option><option value="price">کمترین قیمت</option><option value="quality">کیفیت و اعتبار فروشنده</option><option value="delivery">سریع‌ترین ارسال</option></select></label>
    <button className="primary full" type="submit" disabled={submitting}>{submitting?'در حال ثبت درخواست...':'ارسال درخواست برای فروشندگان'} <I.ArrowLeft/></button>
    {requestId&&<button type="button" className="hunter-refresh" onClick={()=>loadOffers(requestId)} disabled={loading}>{loading?'در حال دریافت...':'به‌روزرسانی پیشنهادها'} <I.RefreshCw/></button>}
    {note&&<div className="hunter-note" role="status">{note}</div>}
   </form>
   <section className="hunter-results"><div className="hunter-results-head"><div><span className="eyebrow">OFFER COMPARISON</span><h2>مقایسه پیشنهادها</h2></div><span className="hunter-count">{offers.length.toLocaleString('fa-IR')} پیشنهاد</span></div>
    {!requestId&&!offers.length?<div className="hunter-empty"><I.ClipboardList/><b>هنوز درخواستی ثبت نشده</b><span>بعد از ثبت درخواست، پیشنهادهای فروشنده‌ها در این بخش رتبه‌بندی می‌شوند.</span></div>:!ranked.length?<div className="hunter-empty"><I.Hourglass/><b>منتظر پیشنهاد فروشنده‌ها</b><span>به محض ثبت قیمت و زمان تحویل، مقایسه در اینجا در دسترس قرار می‌گیرد.</span></div>:<div className="hunter-offers">{ranked.map((o,i)=><article className={'hunter-offer '+(i===0?'top-offer':'')} key={o.id}><div className="hunter-offer-rank">{i===0?<I.Trophy/>:'#'+(i+1).toLocaleString('fa-IR')}</div><div className="hunter-offer-main"><div className="hunter-offer-title"><b>{o.supplier_name}</b>{o.verified&&<span className="verified-tag"><I.BadgeCheck/> تأییدشده</span>}</div><div className="hunter-metrics"><span><small>قیمت واحد</small><b>{money(o.unit_price)}</b></span><span><small>ارسال</small><b>{Number(o.delivery_days).toLocaleString('fa-IR')} روز</b></span><span><small>امتیاز فروشنده</small><b>{Number(o.rating).toLocaleString('fa-IR')} از ۵</b></span><span><small>امتیاز تطبیق</small><b>{o.score.toLocaleString('fa-IR')} از ۱۰۰</b></span></div>{o.note&&<p>{o.note}</p>}</div></article>)}</div>}
    <div className="hunter-disclaimer">رتبه‌بندی بر اساس داده‌های ثبت‌شده فروشنده‌ها و اولویت انتخاب شماست. امتیاز کیفیت از امتیاز و تأیید فروشنده محاسبه می‌شود؛ اصالت برند و کیفیت فیزیکی قطعه باید با مدارک و شرایط ضمانت بررسی شود.</div>
   </section>
  </div>
 </main>
}

function MissingPartRequestPage(){
 const [form,setForm]=useState({part_name:'',oem:'',vehicle:'',contact:'',phone:'',note:'',website:''});
 const [busy,setBusy]=useState(false),[message,setMessage]=useState(''),[error,setError]=useState('');
 const change=(key,value)=>setForm(x=>({...x,[key]:value}));
  useEffect(()=>{if(method!=='phone'||!['code','profile'].includes(phase))return;const timer=window.setInterval(()=>{setOtpExpiresIn(v=>Math.max(0,v-1));setResendIn(v=>Math.max(0,v-1))},1000);return()=>window.clearInterval(timer)},[method,phase]);
  const timeLabel=seconds=>`${String(Math.floor(seconds/60)).padStart(2,'0')}:${String(seconds%60).padStart(2,'0')}`;
 const submit=async e=>{e.preventDefault();if(busy)return;setBusy(true);setError('');setMessage('');const controller=new AbortController();const timeout=setTimeout(()=>controller.abort(),20000);try{const result=await api('/market/missing',{method:'POST',signal:controller.signal,body:JSON.stringify(form)});if(!result?.ok||!result?.id)throw new Error(result?.message||'پاسخ معتبری از سرور دریافت نشد.');setMessage((result.message||'درخواست تأمین قطعه ثبت شد.')+' کد پیگیری: '+result.id);setForm({part_name:'',oem:'',vehicle:'',contact:'',phone:'',note:'',website:''})}catch(err){setError(err.name==='AbortError'?'پاسخ سرور بیش از ۲۰ ثانیه طول کشید. لطفاً اتصال اینترنت را بررسی کنید و دوباره تلاش کنید.':(err.message||'ثبت درخواست انجام نشد'))}finally{clearTimeout(timeout);setBusy(false)}};
 return <main className="container page feature-page missing-part-page" dir="rtl"><div className="page-hero"><span className="eyebrow">PART SOURCING REQUEST</span><h1>قطعه‌ای که پیدا نکردی، درخواست تأمین بده</h1><p>اگر قطعه در کاتالوگ موجود نیست، مشخصاتش را بفرست تا تیم تأمین استاتور برای پیدا کردن فروشنده و قیمت پیگیری کند.</p></div><form className="table-card feature-form missing-part-form" onSubmit={submit}><label>نام قطعه *<input required minLength="2" maxLength="180" value={form.part_name} onChange={e=>change('part_name',e.target.value)} placeholder="مثلاً چراغ جلو پژو ۲۰۷"/></label><label>کد فنی یا OEM<input maxLength="80" value={form.oem} onChange={e=>change('oem',e.target.value)} placeholder="در صورت اطلاع"/></label><label>خودرو، مدل و سال<input maxLength="160" value={form.vehicle} onChange={e=>change('vehicle',e.target.value)} placeholder="مثلاً دنا پلاس توربو ۱۴۰۲"/></label><label>نام و نام خانوادگی *<input required minLength="2" maxLength="120" value={form.contact} onChange={e=>change('contact',e.target.value)}/></label><label>شماره تماس *<input required minLength="8" maxLength="24" value={form.phone} onChange={e=>change('phone',e.target.value)} placeholder="شماره‌ای که پاسخ‌گو هستید"/></label><label className="missing-part-note">توضیحات تکمیلی<textarea rows="4" maxLength="2000" value={form.note} onChange={e=>change('note',e.target.value)} placeholder="سمت قطعه، برند مدنظر، تعداد یا هر جزئیات مفید..."/></label><label className="missing-part-honeypot" aria-hidden="true">وب‌سایت<input tabIndex="-1" autoComplete="off" value={form.website} onChange={e=>change('website',e.target.value)}/></label><button className="primary" disabled={busy}>{busy?'در حال ثبت درخواست...':'ثبت درخواست تأمین قطعه'} <I.ArrowLeft/></button>{error&&<p className="error-box" role="alert">{error}</p>}{message&&<p className="feature-result" role="status">{message}</p>}</form></main>
}

function CommerceModerationDesk({api}){
 const [items,setItems]=useState([]),[loading,setLoading]=useState(true),[busy,setBusy]=useState(''),[error,setError]=useState('');
 const load=async()=>{setLoading(true);setError('');try{const r=await api('/admin/moderation/queue');setItems(r.items||[])}catch(e){setError(e.message||'خطا در دریافت کارتابل')}finally{setLoading(false)}};
 useEffect(()=>{load()},[]);
 const review=async(row,status)=>{const note=status==='REJECTED'?window.prompt('دلیل رد یا موارد اصلاحی را وارد کنید:','')||'عدم انطباق با ضوابط انتشار':'';if(status==='REJECTED'&&!note.trim())return;setBusy(row.kind+':'+row.id);try{await api('/admin/moderation/'+row.kind+'/'+row.id,{method:'PUT',body:JSON.stringify({status,note})});await load()}catch(e){setError(e.message||'ثبت نتیجه بررسی ناموفق بود')}finally{setBusy('')}};
 const labels={CATALOG_PART:'کالای کاتالوگ',STORE_OFFER:'پیشنهاد فروش مغازه‌دار',STORE_PRODUCT:'محصول فروشگاه',AUCTION:'مزایده',TENDER:'مناقصه',CLEARANCE:'حراج'};
 return <section className="table-card" dir="rtl"><div className="dash-card-head"><div><h3>کارتابل تأیید و انتشار</h3><p className="panel-note">هیچ کالا، پیشنهاد فروش، حراج، مزایده یا مناقصه‌ای پیش از تأیید مدیر در بخش عمومی منتشر نمی‌شود.</p></div><I.ShieldCheck/><button className="secondary" onClick={load} disabled={loading}>به‌روزرسانی</button></div>
 {error&&<p className="store-admin-notice" role="alert">{error}</p>}
 <div className="pricing-kpis"><span><b>{items.length}</b> مورد در انتظار بررسی</span></div>
 {loading?<p>در حال دریافت موارد...</p>:!items.length?<p className="store-admin-empty">در حال حاضر موردی در انتظار تأیید نیست.</p>:<div className="store-admin-table-wrap"><table className="store-admin-table"><thead><tr><th>نوع</th><th>عنوان</th><th>ثبت‌کننده / فروشنده</th><th>جزئیات</th><th>عملیات</th></tr></thead><tbody>{items.map(row=><tr key={row.kind+':'+row.id}><td>{labels[row.kind]||row.kind}</td><td>{row.title}<small>{row.subtitle}</small></td><td>{row.seller||'—'}</td><td>{Object.entries(row.payload||{}).slice(0,5).map(([k,v])=><small key={k}>{k}: {String(v)}</small>)}</td><td><div className="table-actions"><button className="primary" disabled={!!busy} onClick={()=>review(row,'APPROVED')}>{busy===row.kind+':'+row.id?'...':'تأیید و انتشار'}</button><button className="table-action danger" disabled={!!busy} onClick={()=>review(row,'REJECTED')}>رد و اعلام اصلاح</button></div></td></tr>)}</tbody></table></div>}
 </section>;
}

function MarketIntelligenceAdmin({rows=[],onChanged=()=>{}}){
 const [parts,setParts]=useState([]),[missing,setMissing]=useState([]),[form,setForm]=useState({part_id:'',store_name:'',url:''}),[busy,setBusy]=useState(false),[notice,setNotice]=useState(''),[sort,setSort]=useState('difference'),[searchConfig,setSearchConfig]=useState({enabled:false,configured:false,api_key:'',interval_hours:12,last_search_at:null}),[searchBusy,setSearchBusy]=useState(false),[stores,setStores]=useState([]),[storeForm,setStoreForm]=useState({name:'',url:'',interval_minutes:360,max_pages:120,enabled:true}),[storeBusy,setStoreBusy]=useState(false);
 const load=async()=>{const [partsResult,missingResult,searchResult,storeResult]=await Promise.all([api('/admin/content/parts'),api('/market/admin/missing'),api('/market/admin/search/config'),api('/market/admin/stores')]);setParts(Array.isArray(partsResult)?partsResult:[]);setMissing(Array.isArray(missingResult)?missingResult:[]);setStores(Array.isArray(storeResult)?storeResult:[]);setSearchConfig(x=>({...x,...(searchResult&&typeof searchResult==='object'?searchResult:{}),api_key:''}))};
 useEffect(()=>{load().catch(e=>setNotice(e.message))},[]);
 const saveSearch=async e=>{e.preventDefault();setSearchBusy(true);setNotice('');try{const s=await api('/market/admin/search/config',{method:'PUT',body:JSON.stringify({enabled:searchConfig.enabled,interval_hours:Number(searchConfig.interval_hours),api_key:searchConfig.api_key})});setSearchConfig(x=>({...x,...s,api_key:''}));setNotice('تنظیمات جست‌وجوی خودکار ذخیره شد.')}catch(e){setNotice(e.message)}finally{setSearchBusy(false)}};
 const runSearch=async()=>{setSearchBusy(true);setNotice('جست‌وجوی خودکار در حال اجراست؛ ممکن است چند دقیقه طول بکشد.');try{const r=await api('/market/admin/search/run',{method:'POST'});await onChanged();await load();setNotice('جست‌وجو تمام شد؛ '+r.searched_parts+' قطعه بررسی و '+r.added_sources+' منبع جدید ثبت شد.')}catch(e){setNotice(e.message)}finally{setSearchBusy(false)}};
 const add=async e=>{e.preventDefault();setBusy(true);setNotice('');try{await api('/market/admin/sources',{method:'POST',body:JSON.stringify({...form,part_id:Number(form.part_id)})});setForm({part_id:'',store_name:'',url:''});await onChanged();setNotice('منبع ثبت و قیمت صفحه بررسی شد.')}catch(e){setNotice(e.message)}finally{setBusy(false)}};
 const refresh=async id=>{setBusy(true);setNotice('');try{await api('/market/admin/sources/'+id+'/refresh',{method:'POST'});await onChanged();setNotice('اطلاعات منبع به‌روزرسانی شد.')}catch(e){setNotice(e.message)}finally{setBusy(false)}};
 const remove=async id=>{if(!confirm('این منبع قیمت حذف شود؟'))return;try{await api('/market/admin/sources/'+id,{method:'DELETE'});await onChanged()}catch(e){setNotice(e.message)}};
 const updateMissing=async(row,status)=>{try{await api('/market/admin/missing/'+row.id,{method:'PATCH',body:JSON.stringify({status})});setMissing(x=>x.map(v=>v.id===row.id?{...v,status}:v))}catch(e){setNotice(e.message)}};
 const comparablePrice=x=>{const p=Number(x.competitor_price),cur=String(x.currency||'').toUpperCase();if(!Number.isFinite(p))return null;if(['IRT','TOMAN','TMN'].includes(cur))return p;if(cur==='IRR')return p/10;return null};
 const priceDiff=x=>{const p=comparablePrice(x);return p===null||x.our_price==null?null:p-Number(x.our_price)};
 const ordered=[...(Array.isArray(rows)?rows:[])].sort((a,b)=>{if(sort==='difference'){const da=priceDiff(a),db=priceDiff(b);return da===null?(db===null?0:1):db===null?-1:da-db}if(sort==='price'){const pa=comparablePrice(a),pb=comparablePrice(b);return pa===null?(pb===null?0:1):pb===null?-1:pa-pb}return String(a.store_name).localeCompare(String(b.store_name),'fa')});
 const statuses={NEW:'جدید',SEARCHING:'در حال جستجوی تأمین‌کننده',QUOTED:'قیمت دریافت شد',AVAILABLE:'قابل تأمین',FULFILLED:'تأمین شد',UNAVAILABLE:'فعلاً غیرقابل تأمین'};
 return <div className="market-admin" dir="rtl">
  <form className="table-card market-auto-search" onSubmit={saveSearch}>
   <div className="dash-card-head"><h3>جست‌وجوی خودکار در وب</h3><span className={searchConfig.enabled&&searchConfig.configured?'live-pill':'panel-note'}>{searchConfig.enabled&&searchConfig.configured?'فعال':'نیازمند تنظیم کلید API'}</span></div>
   <p className="panel-note">با سرویس جست‌وجوی Tavily، نام و کد OEM قطعات کاتالوگ در وب جست‌وجو می‌شود. نتایج مرتبط به‌صورت خودکار ثبت و قیمت صفحه محصول استخراج می‌شود. پایش دوره‌ای پس از فعال‌سازی، بدون نیاز به بازماندن این صفحه انجام می‌شود.</p>
   <label>کلید API سرویس جست‌وجو<input type="password" autoComplete="new-password" value={searchConfig.api_key} onChange={e=>setSearchConfig(x=>({...x,api_key:e.target.value}))} placeholder={searchConfig.configured?'کلید ذخیره شده؛ برای جایگزینی وارد کنید':'کلید Tavily را وارد کنید'}/></label>
   <label>فاصله اجرای خودکار<select value={searchConfig.interval_hours} onChange={e=>setSearchConfig(x=>({...x,interval_hours:Number(e.target.value)}))}><option value={6}>هر ۶ ساعت</option><option value={12}>هر ۱۲ ساعت</option><option value={24}>هر ۲۴ ساعت</option></select></label>
   <label className="market-search-enabled"><input type="checkbox" checked={searchConfig.enabled} onChange={e=>setSearchConfig(x=>({...x,enabled:e.target.checked}))}/> فعال‌سازی جست‌وجوی خودکار دوره‌ای</label>
   <div className="market-search-actions"><button className="primary" disabled={searchBusy}>{searchBusy?'در حال ذخیره...':'ذخیره تنظیمات'}</button><button type="button" className="table-action" disabled={searchBusy||!searchConfig.enabled||!searchConfig.configured} onClick={runSearch}>جست‌وجو و ثبت قیمت‌ها همین حالا</button></div>
   <small className="panel-note">{searchConfig.last_search_at?'آخرین اجرای جست‌وجو: '+new Date(searchConfig.last_search_at).toLocaleString('fa-IR'):'هنوز جست‌وجویی اجرا نشده است.'} · کلید API به‌صورت رمزنگاری‌شده ذخیره می‌شود.</small>
  </form>

  <section className="table-card market-store-scraper">
   <div className="dash-card-head"><h3>اسکرپر فروشگاه‌ها</h3><span className="panel-note">{stores.length} فروشگاه ثبت‌شده</span></div>
   <p className="panel-note">می‌توانید تعداد نامحدودی فروشگاه ثبت کنید. با واردکردن URL، خزنده بدون نیاز به Tavily صفحات داخلی همان دامنه را می‌خواند؛ برای ثبت فقط نام فروشگاه، کلید Tavily جهت یافتن دامنه لازم است. صفحات محصول مرتبط با کاتالوگ بررسی می‌شوند و قیمت، موجودی، عنوان، برند، شناسه و توضیحات استخراج و در هر نوبت به‌روزرسانی می‌شوند. خزش فقط در دامنه ثبت‌شده انجام می‌شود.</p>
   <form className="market-store-form" onSubmit={async e=>{e.preventDefault();setStoreBusy(true);setNotice("");try{const result=await api("/market/admin/stores",{method:"PUT",body:JSON.stringify({...storeForm,interval_minutes:Number(storeForm.interval_minutes),max_pages:Number(storeForm.max_pages)})});setStores(result);setStoreForm({name:"",url:"",interval_minutes:360,max_pages:120,enabled:true});setNotice("فروشگاه ثبت شد و در صف خزش دوره‌ای قرار گرفت.")}catch(err){setNotice(err.message)}finally{setStoreBusy(false)}}}>
    <label>نام فروشگاه<input maxLength="180" value={storeForm.name} onChange={e=>setStoreForm(x=>({...x,name:e.target.value}))} placeholder="نام فروشگاه شما"/></label>
    <label>URL سایت (برای خزش مستقیم)<input value={storeForm.url} onChange={e=>setStoreForm(x=>({...x,url:e.target.value}))} placeholder="https://example.com یا example.com"/></label>
    <label>فاصله خزش (دقیقه)<input type="number" min="1" max="43200" required value={storeForm.interval_minutes} onChange={e=>setStoreForm(x=>({...x,interval_minutes:e.target.value}))}/></label>
    <label>حداکثر صفحات در هر نوبت<input type="number" min="1" max="2000" required value={storeForm.max_pages} onChange={e=>setStoreForm(x=>({...x,max_pages:e.target.value}))}/></label>
    <label className="market-search-enabled"><input type="checkbox" checked={storeForm.enabled} onChange={e=>setStoreForm(x=>({...x,enabled:e.target.checked}))}/> خزش دوره‌ای فعال باشد</label>
    <button className="primary" disabled={storeBusy}>{storeBusy?"در حال ثبت...":"ثبت فروشگاه و برنامه خزش"}</button>
   </form>
   <div className="market-store-list">{stores.map(store=><article key={store.id}><div><b>{store.name}</b><small>{store.url||"یافتن دامنه از روی نام"} · هر {store.interval_minutes||360} دقیقه · حداکثر {store.max_pages||120} صفحه</small><small>{store.last_crawl_at?"آخرین خزش: "+new Date(store.last_crawl_at).toLocaleString("fa-IR"):"هنوز خزش نشده"} · {store.enabled===false?"غیرفعال":"خزش دوره‌ای فعال"}</small></div><div><button className="table-action" disabled={storeBusy||searchBusy} onClick={async()=>{setStoreBusy(true);setNotice("خزش فروشگاه در حال اجراست؛ ممکن است بسته به تعداد صفحات چند دقیقه طول بکشد.");try{const result=await api("/market/admin/stores/"+store.id+"/scrape",{method:"POST"});await onChanged();await load();setNotice("خزش تمام شد؛ "+result.crawled_pages+" صفحه بررسی، "+result.matched_products+" محصول تطبیق، "+result.added_sources+" منبع جدید و "+result.refreshed_sources+" منبع به‌روزرسانی شد.")}catch(err){setNotice(err.message)}finally{setStoreBusy(false)}}}>خزش همین حالا</button> <button className="table-action danger" onClick={async()=>{try{const result=await api("/market/admin/stores/"+store.id,{method:"DELETE"});setStores(result)}catch(err){setNotice(err.message)}}}>حذف</button></div></article>)}</div>
   {notice&&<p className="panel-note" role="status">{notice}</p>}
  </section>
  <div className="table-card market-intro"><div className="dash-card-head"><h3>پایش قیمت فروشگاه‌های دیگر</h3><span className="live-pill">{rows.length} منبع ثبت‌شده</span></div><p className="panel-note">نشانی صفحه محصول فروشگاه را اضافه کنید. سامانه اطلاعات ساختاریافته قیمت را استخراج می‌کند؛ قیمت فاقد داده معتبر با برچسب تأییدنشده در دسترس قرار می‌گیرد. جست‌وجوی خودکار وب نیز از بخش بالای همین صفحه قابل فعال‌سازی است؛ نتایج مرتبط به جدول قیمت‌ها اضافه و در نوبت‌های بعدی دوباره بررسی می‌شوند.</p></div>
  <form className="table-card market-source-form" onSubmit={add}><h3>افزودن منبع قیمت</h3><label>قطعه کاتالوگ<select required value={form.part_id} onChange={e=>setForm(x=>({...x,part_id:e.target.value}))}><option value="">انتخاب قطعه برای تطبیق</option>{parts.map(p=><option key={p.id} value={p.id}>{p.name} · {p.oem}</option>)}</select></label><label>نام فروشگاه<input required minLength="2" maxLength="180" value={form.store_name} onChange={e=>setForm(x=>({...x,store_name:e.target.value}))} placeholder="نام فروشگاه رقیب"/></label><label>نشانی HTTPS صفحه محصول<input required type="url" value={form.url} onChange={e=>setForm(x=>({...x,url:e.target.value}))} placeholder="https://example.com/product/..."/></label><button className="primary" disabled={busy||!form.part_id}>{busy?'در حال بررسی...':'ثبت منبع و دریافت قیمت'}</button>{notice&&<p className="panel-note" role="status">{notice}</p>}</form>
  <div className="table-card"><div className="dash-card-head"><h3>مقایسه قیمت‌های ثبت‌شده</h3><label>مرتب‌سازی<select value={sort} onChange={e=>setSort(e.target.value)}><option value="difference">اختلاف با قیمت استاتور</option><option value="price">کمترین قیمت رقبا</option><option value="store">نام فروشگاه</option></select></label></div><div className="data-table"><table><thead><tr>{['قطعه / OEM','قیمت استاتور','فروشگاه','قیمت فروشگاه','اختلاف','وضعیت','آخرین بررسی','عملیات'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{ordered.map(x=>{const diff=priceDiff(x);const currency=String(x.currency||'').toUpperCase();const unit=currency==='IRR'?'ریال':['IRT','TOMAN','TMN'].includes(currency)?'تومان':(x.currency||'واحد نامشخص');const competitor=x.competitor_price==null?'قیمت استخراج نشد':new Intl.NumberFormat('fa-IR').format(Number(x.competitor_price))+' '+unit;return <tr key={x.id}><td>{x.part_name}<small>{x.part_oem}</small>{x.title&&<small>{x.title}</small>}{x.brand&&<small>برند: {x.brand}</small>}{x.sku&&<small>شناسه: {x.sku}</small>}{x.description&&<small>{x.description}</small>}</td><td>{x.our_price==null?'—':money(x.our_price)}</td><td><a href={x.url} target="_blank" rel="noreferrer">{x.store_name}</a></td><td>{competitor}</td><td>{diff==null?'واحد پول قابل مقایسه نیست':(diff>0?'+':'')+money(diff)}</td><td>{x.verified?'قیمت ساختاریافته':'تأییدنشده'} · {x.status}</td><td>{x.checked_at?new Date(x.checked_at).toLocaleString('fa-IR'):'بررسی نشده'}</td><td><button className="table-action" disabled={busy} onClick={()=>refresh(x.id)}>بررسی مجدد</button> <button className="table-action danger" onClick={()=>remove(x.id)}>حذف</button></td></tr>})}</tbody></table>{!ordered.length&&<p className="empty-mini">هنوز منبع قیمتی ثبت نشده است.</p>}</div></div>
  <div className="table-card market-missing-list"><div className="dash-card-head"><h3>درخواست‌های تأمین قطعه ناموجود</h3><span className="live-pill">{missing.length} درخواست</span></div>{missing.map(x=><article className="market-missing-row" key={x.id}><div><b>#{x.id} · {x.part_name}</b><small>{x.oem||'بدون OEM'} · {x.vehicle||'خودرو مشخص نشده'}</small><small>{x.contact} · {x.phone}</small>{x.note&&<p>{x.note}</p>}</div><label>وضعیت<select value={x.status} onChange={e=>updateMissing(x,e.target.value)}>{Object.entries(statuses).map(([v,t])=><option key={v} value={v}>{t}</option>)}</select></label></article>)}{!missing.length&&<p className="empty-mini">درخواستی ثبت نشده است.</p>}</div>
 </div>
}

function RoleGuard({user,roles,children}){if(!user)return <main className="container page"><div className="empty-page"><span><I.LockKeyhole/></span><h1>ورود به پنل</h1><p>برای مشاهده این بخش ابتدا وارد حساب کاربری شوید.</p></div></main>;if(!roles.includes(user.role))return <main className="container page"><div className="empty-page"><span><I.ShieldX/></span><h1>دسترسی غیرمجاز</h1><p>این بخش برای نقش «{roleMeta[user.role]?.label||user.role}» در دسترس نیست.</p></div></main>;return children}
function Header({page,go,q,setQ,user,logout,onAuth,unread,nUnread,mobile,setMobile,cartCount=0,texts={},siteMenus=null}){
 const meta=user?roleMeta[user.role]:null;
 const Icon=meta?.icon||I.UserRound;
 const [accountOpen,setAccountOpen]=useState(false);
 const navigate=target=>{setAccountOpen(false);go(target)};
 useEffect(()=>{setAccountOpen(false)},[page]);
 useEffect(()=>{if(!accountOpen)return;const outside=e=>{if(!e.target.closest('.user-menu'))setAccountOpen(false)};const keyboard=e=>{if(e.key==='Escape')setAccountOpen(false)};document.addEventListener('pointerdown',outside);document.addEventListener('keydown',keyboard);return()=>{document.removeEventListener('pointerdown',outside);document.removeEventListener('keydown',keyboard)}},[accountOpen]);
 const accountHome='personal-profile';
 return <header className="header"><div className="container nav"><a className="brand" href="#/home" onClick={()=>setMobile(false)}><span className="brand-symbol"><img src="/images/statour-mark.svg" alt="" /></span><span className="brand-wording"><strong>استاتور</strong><small>شبکه تأمین قطعات خودرو</small></span></a><nav className={mobile?'open':''}>{siteMenus?siteMenus.filter(item=>!item.requiresAuth||user).map(item=><a key={item.key} className={page===item.target||page.startsWith(item.target+'/')?'active':''} href={'#/'+item.target} onClick={()=>setMobile(false)}>{item.label}{item.target==='messages'&&unread>0&&<b className="nav-badge">{unread}</b>}</a>):<><a className={page==='home'?'active':''} href="#/home" onClick={()=>setMobile(false)}>{texts['site.tabs.nav.home']||'خانه'}</a><a className={page==='catalog'?'active':''} href="#/catalog" onClick={()=>setMobile(false)}>{texts['site.tabs.nav.store']||'فروشگاه'}</a><a className={page==='marketplace'?'active':''} href="#/marketplace" onClick={()=>setMobile(false)}>{texts['site.tabs.nav.marketplace']||'بازارگاه استاتور'}</a><a href="#/suppliers" onClick={()=>setMobile(false)}>{texts['site.tabs.nav.suppliers']||'تأمین‌کنندگان'}</a><a className={page==='workshops'?'active':''} href="#/workshops" onClick={()=>setMobile(false)}>تعمیرگاه استاتور</a><a className={page==='hunter'?'active':''} href="#/hunter" onClick={()=>setMobile(false)}>{texts['site.tabs.nav.hunter']||'شکارچی بهترین پیشنهاد'}</a><a className={page==='missing-part'?'active':''} href="#/missing-part" onClick={()=>setMobile(false)}>{texts['site.tabs.nav.missing']||'درخواست قطعات ناموجود'}</a><a href="#/rfqs" onClick={()=>setMobile(false)}>{texts['site.tabs.nav.rfqs']||'استعلام‌ها'}</a><a href="#/warranty" onClick={()=>setMobile(false)}>{texts['site.tabs.nav.warranty']||'اصالت و ضمانت'}</a><a className={page==='contact'?'active':''} href="#/contact" onClick={()=>setMobile(false)}>{texts['site.tabs.nav.contact']||'تماس با ما'}</a>{user&&<a href="#/messages" onClick={()=>setMobile(false)}>{texts['site.tabs.nav.messages']||'پیام‌ها'} {unread>0&&<b className="nav-badge">{unread}</b>}</a>}</>}</nav><div className="nav-actions">{user?.role!=='SHOPKEEPER'&&<a className="icon-btn store-cart-trigger" href="#/cart" aria-label="سبد خرید"><I.ShoppingCart/>{cartCount>0&&<b className="dot">{cartCount}</b>}</a>}{user?<><a className="icon-btn" href="#/notifications"><I.Bell/>{nUnread>0&&<b className="dot">{nUnread}</b>}</a><div className={'user-menu'+(accountOpen?' open':'')}><button type="button" className="user-btn" aria-label="باز کردن منوی حساب کاربری" aria-expanded={accountOpen} onClick={()=>setAccountOpen(v=>!v)}><span className={'avatar '+(meta?.color||'customer')}><Icon size={18}/></span><span className="user-name">{user.full_name}</span><small>{meta?.label}</small><I.ChevronDown className="user-menu-chevron" size={14}/></button><div className="user-pop"><div className="user-pop-heading"><b>{user.full_name}</b><small>{meta?.label||'کاربر'}</small></div><a href={"#/"+accountHome} onClick={e=>{e.preventDefault();navigate(accountHome)}}><I.UserRound/>پروفایل</a><a href="#/catalog" onClick={()=>setAccountOpen(false)}><I.Store/>ورود به فروشگاه استاتور</a><a href="#/messages" onClick={()=>setAccountOpen(false)}><I.Mail/>صندوق پیام</a><a href="#/my-tickets" onClick={()=>setAccountOpen(false)}><I.Headset/>تیکت‌های پشتیبانی</a><a href="#/notifications" onClick={()=>setAccountOpen(false)}><I.Bell/>اعلان‌ها</a>{user.role==='SHOPKEEPER'&&<a href="#/shopkeeper:overview" onClick={()=>setAccountOpen(false)}><I.Store/>پنل مغازه‌دار</a>}{['SUPPLIER','SUPPLIER_ADMIN'].includes(user.role)&&<a href="#/supplier:overview" onClick={()=>setAccountOpen(false)}><I.Store/>پنل تأمین‌کننده</a>}{['ADMIN','SUPER_ADMIN'].includes(user.role)&&<a href="#/admin:overview" onClick={()=>setAccountOpen(false)}><I.ShieldCheck/>پنل مدیریتی</a>}<button onClick={()=>{setAccountOpen(false);logout()}} className="danger"><I.LogOut/>خروج از حساب</button></div></div></>:<button className="login" onClick={onAuth}><I.UserRound/>ورود / ثبت‌نام</button>}<button className="hamb" onClick={()=>setMobile(!mobile)}>{mobile?<I.X/>:<I.Menu/>}</button></div></div></header>
}
function PhotoPartFinder({parts=[],categories=[],openPart=()=>{}}){
 const [photo,setPhoto]=useState('');
 const [fileName,setFileName]=useState('');
 const [query,setQuery]=useState('');
 const [category,setCategory]=useState('همه');
 const [searched,setSearched]=useState(false);
 const [error,setError]=useState('');
 const galleryRef=useRef(null);
 const cameraRef=useRef(null);
 const availableCategories=useMemo(()=>['همه',...new Set(categories.map(x=>x.name).filter(Boolean))],[categories]);
 const results=useMemo(()=>parts.filter(p=>(category==='همه'||p.category===category)&&(!query.trim()||[p.name,p.oem,p.brand,p.category,p.description].filter(Boolean).join(' ').toLowerCase().includes(query.trim().toLowerCase()))),[parts,category,query]);
 const choosePhoto=e=>{
  const file=e.target.files?.[0];if(!file)return;
  if(!file.type.startsWith('image/')){setError('لطفاً یک فایل تصویری انتخاب کنید.');e.target.value='';return}
  if(file.size>8*1024*1024){setError('حجم تصویر باید کمتر از ۸ مگابایت باشد.');e.target.value='';return}
  const reader=new FileReader();reader.onload=()=>{setPhoto(String(reader.result||''));setFileName(file.name);setError('');setSearched(false)};reader.onerror=()=>setError('خواندن تصویر انجام نشد.');reader.readAsDataURL(file);
 };
 const clearPhoto=()=>{setPhoto('');setFileName('');setSearched(false);if(galleryRef.current)galleryRef.current.value='';if(cameraRef.current)cameraRef.current.value=''};
 return <section className="section photo-part-finder"><div className="container">
  <div className="finder-heading"><span className="eyebrow">FIND PART BY PHOTO</span><h2>قطعه را با عکس پیدا کن</h2><p>با دوربین عکس بگیر یا از گالری و فایل‌های دستگاه تصویر انتخاب کن؛ سپس گزینه‌های کاتالوگ را مقایسه کن.</p></div>
  <div className="photo-finder-shell">
   <div className="photo-upload-area">
    <input ref={cameraRef} type="file" accept="image/*" capture="environment" onChange={choosePhoto} hidden/>
    <input ref={galleryRef} type="file" accept="image/*" onChange={choosePhoto} hidden/>
    {photo?<div className="photo-preview"><img src={photo} alt="تصویر کوچک تصویر قطعه"/><div className="photo-preview-actions"><button type="button" onClick={()=>galleryRef.current?.click()}><I.Images/> تغییر از گالری یا فایل‌ها</button><button type="button" onClick={()=>cameraRef.current?.click()}><I.Camera/> عکس جدید</button><button type="button" onClick={clearPhoto}>حذف تصویر <I.Trash2/></button></div></div>:<div className="photo-upload-choices"><p>روش انتخاب تصویر را مشخص کن</p><button type="button" className="photo-upload-button" onClick={()=>cameraRef.current?.click()}><I.Camera/><b>گرفتن عکس با دوربین</b><small>باز کردن دوربین دستگاه</small></button><button type="button" className="photo-upload-button gallery-choice" onClick={()=>galleryRef.current?.click()}><I.Images/><b>انتخاب از گالری یا فایل‌ها</b><small>انتخاب تصویر ذخیره‌شده در دستگاه</small><span><I.Upload/> انتخاب تصویر</span></button></div>}
    {fileName&&<small className="photo-file-name">{fileName}</small>}
   </div>
   <div className="photo-search-fields">
    <label>نام قطعه یا کد حک‌شده روی آن (اختیاری)<input value={query} onChange={e=>{setQuery(e.target.value);setSearched(false)}} placeholder="مثلاً پمپ آب، 04465-0D150..."/></label>
    <label>دسته‌بندی قطعه<select value={category} onChange={e=>{setCategory(e.target.value);setSearched(false)}}>{availableCategories.map(x=><option key={x}>{x}</option>)}</select></label>
    <button className="primary" type="button" disabled={!photo&&!query.trim()} onClick={()=>{setSearched(true);setError('')}}>مشاهده قطعات قابل مقایسه <I.Search/></button>
    <p className="photo-search-note">تصویر برای مقایسه دیداری در این مرحله استفاده می‌شود؛ تطبیق خودکار هوش مصنوعی فعال نیست. برای نتیجه دقیق‌تر، نام یا کد روی قطعه را هم وارد کن.</p>
   </div>
  </div>
  {error&&<p className="finder-message" role="alert">{error}</p>}
  {searched&&<div className="photo-match-results"><div className="finder-results-heading"><b>قطعات کاتالوگ برای مقایسه</b><span>{new Intl.NumberFormat('fa-IR').format(results.length)} مورد</span></div>
   {results.length?<div className="photo-match-grid">{results.slice(0,12).map(p=><button type="button" className="photo-match-card" key={p.id} onClick={()=>openPart(p)}><img src={p.image_url||partImage(p.category)} alt={p.name} loading="lazy"/><span><b>{p.name}</b><small>{p.category||'بدون دسته'} · {p.brand||'بدون برند'}</small><code>{p.oem||'کد فنی ثبت نشده'}</code></span><I.ArrowLeft/></button>)}</div>:<p className="photo-no-results">قطعه‌ای با این مشخصات پیدا نشد. عبارت یا دسته‌بندی را تغییر بده.</p>}
  </div>}
 </div></section>
}

function VehiclePartsFinder({vehicles=[],texts={},user,onAuth=()=>{},openPart=()=>{}}) {
 const [mode,setMode]=useState('name');
 const [brand,setBrand]=useState('');
 const [vehicleId,setVehicleId]=useState('');
 const [query,setQuery]=useState('');
 const [results,setResults]=useState([]);
 const [loading,setLoading]=useState(false);
 const [message,setMessage]=useState('');
 const [requesting,setRequesting]=useState(null);
 const vehicleBrands=useMemo(()=>[...new Set(vehicles.map(v=>v.brand).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'fa')),[vehicles]);
 const brandVehicles=useMemo(()=>vehicles.filter(v=>!brand||v.brand===brand),[vehicles,brand]);
 const search=async()=>{
  if(mode==='vehicle'&&!vehicleId){setMessage('ابتدا برند و مدل خودرو را انتخاب کنید.');return}
  if(mode!=='vehicle'&&!query.trim()){setMessage(mode==='oem'?'کد OEM را وارد کنید.':'نام قطعه را وارد کنید.');return}
  setLoading(true);setMessage('');setResults([]);
  try{
   let rows=[];
   if(mode==='vehicle'){
    const params=new URLSearchParams({vehicle_id:vehicleId,q:query.trim()});
    rows=await api('/fitments?'+params.toString());
    rows=(Array.isArray(rows)?rows:[]).map(part=>({...part,id:part.part_id}));
   }else{
    const params=new URLSearchParams({q:query.trim()});
    rows=await api('/parts?'+params.toString());
    rows=(Array.isArray(rows)?rows:[]).map(part=>({...part,part_id:part.id,vehicle:''}));
   }
   setResults(Array.isArray(rows)?rows:[]);
   if(!rows?.length)setMessage(mode==='vehicle'?'برای این خودرو هنوز قطعه سازگارِ تأییدشده‌ای در کاتالوگ ثبت نشده است.':'قطعه‌ای با این عبارت پیدا نشد؛ نام یا کد را بررسی کنید.');
  }catch(e){setMessage(e.message||'جستجو انجام نشد.')}finally{setLoading(false)}
 };
 const requestQuote=async part=>{
  if(!user){onAuth();return}
  setRequesting(part.part_id);setMessage('');
  try{
   const payload={part_id:part.part_id,quantity:1,note:mode==='vehicle'?'درخواست استعلام قیمت برای '+(part.vehicle||'خودروی انتخاب‌شده'):'درخواست استعلام قیمت از جستجوی قطعه'};
   if(mode==='vehicle')payload.vehicle_id=Number(vehicleId);
   await api('/rfqs',{method:'POST',body:JSON.stringify(payload)});
   setMessage('درخواست استعلام قیمت شما ثبت شد؛ از بخش درخواست‌های من می‌توانید وضعیت آن را پیگیری کنید.');
  }catch(e){setMessage(e.message||'ثبت درخواست انجام نشد.')}finally{setRequesting(null)}
 };
 const submit=e=>{e?.preventDefault?.();search()};
 return <section className="section vehicle-parts-finder primary-part-search"><div className="container">
  <div className="finder-heading"><span className="eyebrow">SMART PART SEARCH</span><h2>قطعه موردنظرت را سریع پیدا کن</h2><p>با نام قطعه، شماره فنی OEM یا انتخاب خودروی خود جستجو کن.</p></div>
  <div className="part-search-shell">
   <div className="part-search-tabs" role="tablist" aria-label="روش جستجوی قطعه">
    <button type="button" className={mode==='name'?'active':''} onClick={()=>{setMode('name');setResults([]);setMessage('')}}><I.Search/> جستجوی نام قطعه</button>
    <button type="button" className={mode==='oem'?'active':''} onClick={()=>{setMode('oem');setResults([]);setMessage('')}}><I.ScanLine/> جستجوی کد OEM</button>
    <button type="button" className={mode==='vehicle'?'active':''} onClick={()=>{setMode('vehicle');setResults([]);setMessage('')}}><I.CarFront/> انتخاب خودرو</button>
   </div>
   <form className="finder-controls primary-finder-controls" onSubmit={submit}>
    {mode==='vehicle'&&<>
     <label><span>برند خودرو</span><select value={brand} onChange={e=>{setBrand(e.target.value);setVehicleId('');setResults([]);setMessage('')}}><option value="">انتخاب سازنده</option>{vehicleBrands.map(x=><option key={x} value={x}>{x}</option>)}</select></label>
     <label><span>مدل خودرو</span><select value={vehicleId} onChange={e=>{setVehicleId(e.target.value);setResults([]);setMessage('')}} disabled={!brand}><option value="">انتخاب مدل</option>{brandVehicles.map(v=><option key={v.id} value={v.id}>{v.model}{v.trim?' - '+v.trim:''}{v.year_from_shamsi?' · '+v.year_from_shamsi:''}{v.year_to_shamsi?' تا '+v.year_to_shamsi:''}</option>)}</select></label>
     <label className="finder-query-field"><span>نام قطعه یا OEM (اختیاری)</span><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="مثلاً لنت ترمز یا 04465-0D150"/></label>
    </>}
    {mode!=='vehicle'&&<label className="finder-query-field"><span>{mode==='oem'?'شماره فنی / کد OEM':'نام قطعه'}</span><input value={query} onChange={e=>setQuery(e.target.value)} placeholder={mode==='oem'?'مثلاً 04465-0D150':'مثلاً لنت ترمز جلو، فیلتر روغن...'}/></label>}
    <button type="submit" disabled={loading||(mode==='vehicle'?!vehicleId:!query.trim())}>{loading?'در حال جستجو...':'جستجوی قطعات'} <I.Search/></button>
   </form>
  </div>
  {message&&<p className="finder-message" role="status">{message}</p>}
  {results.length>0&&<div className="finder-results"><div className="finder-results-heading"><b>نتایج جستجو</b><span>{new Intl.NumberFormat('fa-IR').format(results.length)} قطعه</span></div>{results.map(part=><article className="finder-result" key={part.part_id}><div><small>{part.category} · {part.brand||'بدون برند'}</small><b>{part.name}</b><span>کد OEM: {part.oem||'ثبت نشده'}</span>{part.vehicle&&<span>خودرو: {part.vehicle}</span>}{part.note&&<span>{part.note}</span>}</div><div className="finder-result-action"><strong>{part.price_mode==='UNANNOUNCED'&&!hasCartPrice(part)?(texts['pricing.unannounced_label']||'قیمت اعلام نشده'):(part.price_mode==='CALL'||part.price_on_request)&&!cartCanUseWholesale(part)?'تماس بگیرید':new Intl.NumberFormat('fa-IR').format(Number(part.price)>0?part.price:part.wholesale_price)+' تومان'}</strong><small>{part.stock>0?'موجود در انبار':'نیازمند استعلام موجودی'}</small><div className="finder-result-buttons"><button type="button" className="finder-detail-button" onClick={()=>openPart(part)}>جزئیات قطعه</button><button type="button" onClick={()=>requestQuote(part)} disabled={requesting===part.part_id}>{requesting===part.part_id?'در حال ثبت...':'استعلام قیمت'} <I.ArrowLeft/></button></div></div></article>)}</div>}
  <p className="finder-footnote">{mode==='vehicle'?'فقط سازگاری‌هایی در دسترس قرار می‌گیرند که در سامانه توسط مدیر تأیید شده باشند.':'نتایج بر اساس اطلاعات ثبت‌شده در کاتالوگ در دسترس قرار می‌گیرند؛ برای اطمینان از سازگاری، خودرو را نیز انتخاب کنید.'}</p>
 </div></section>
}

const academyArticles = [
 {id:'brakes',category:'سیستم ترمز',title:'لنت و دیسک ترمز چه کاری انجام می‌دهند؟',summary:'با نقش اصطکاک در توقف خودرو و نشانه‌های رایج فرسودگی آشنا شوید.',time:'۴ دقیقه',icon:I.Disc3,tone:'brake',function:'لنت ترمز با ایجاد اصطکاک روی سطح دیسک (یا کاسه در برخی خودروها) انرژی حرکت را به گرما تبدیل می‌کند. دیسک نیز سطح تماس و انتقال حرارت را فراهم می‌کند.',symptoms:['صدای سوت یا ساییدگی هنگام ترمزگیری','لرزش پدال یا فرمان هنگام کاهش سرعت','کاهش محسوس قدرت ترمز یا تغییر غیرعادی حس پدال'],checks:['ضخامت لنت و وضعیت سطح دیسک باید توسط فرد متخصص بررسی شود.','وجود روغن یا گریس روی سطح اصطکاک می‌تواند عملکرد ترمز را مختل کند.'],tips:['قطعه را بر اساس مدل، سال ساخت و تیپ دقیق خودرو انتخاب کنید.','در بسیاری از خودروها لنت‌های یک محور باید به‌صورت جفت تعویض شوند.','پس از نصب، دستورالعمل آب‌بندی سازنده و بررسی عملکرد ترمز رعایت شود.']},
 {id:'oil-filter',category:'روغن و روانکاری',title:'فیلتر روغن؛ نگهبان سلامت موتور',summary:'ببینید فیلتر روغن چگونه ذرات آلاینده را از روغن جدا می‌کند.',time:'۳ دقیقه',icon:I.Filter,tone:'filter',function:'فیلتر روغن ذرات و آلودگی‌های معلق در روغن موتور را جذب می‌کند تا گردش روغن تمیز در مدار روانکاری ادامه یابد.',symptoms:['روشن شدن چراغ هشدار فشار روغن؛ این هشدار را جدی بگیرید','نشتی روغن اطراف محل نصب فیلتر','استفاده طولانی‌تر از بازه سرویس توصیه‌شده'],checks:['سطح روغن و نشتی اطراف فیلتر را بررسی کنید.','چراغ فشار روغن می‌تواند دلایل مختلفی داشته باشد و فقط به فیلتر مربوط نیست؛ در صورت روشن ماندن، موتور را خاموش و بررسی تخصصی انجام دهید.'],tips:['فیلتر باید با موتور و مشخصات سازنده خودرو سازگار باشد.','تعویض فیلتر معمولاً هم‌زمان با سرویس روغن و طبق برنامه نگهداری انجام می‌شود.','به کیفیت آب‌بندی و نصب صحیح واشر توجه کنید.']},
 {id:'battery',category:'سیستم برق',title:'باتری خودرو و نشانه‌های ضعیف شدن آن',summary:'وظیفه باتری، تفاوت ظرفیت‌ها و علائم نیاز به بررسی را بشناسید.',time:'۴ دقیقه',icon:I.BatteryCharging,tone:'battery',function:'باتری انرژی الکتریکی لازم برای استارت و تأمین برق خودرو در زمان خاموش بودن موتور را فراهم می‌کند و در کنار سیستم شارژ کار می‌کند.',symptoms:['استارت کند یا دشوار، به‌ویژه پس از توقف طولانی','کم‌نور شدن چراغ‌ها یا افت عملکرد تجهیزات برقی','نیاز مکرر به باتری‌به‌باتری'],checks:['اتصالات و بست‌ها از نظر شل بودن یا خوردگی بررسی شوند.','ولتاژ باتری و عملکرد دینام باید با ابزار مناسب تست شود.','مصرف‌کننده برقی باقی‌مانده یا ایراد سیستم شارژ نیز می‌تواند باتری را تخلیه کند.'],tips:['ابعاد، قطب‌بندی، ظرفیت و جریان استارت باید با توصیه سازنده هماهنگ باشد.','تاریخ تولید و شرایط نگهداری باتری را بررسی کنید.','باتری فرسوده را مطابق ضوابط محیط‌زیستی تحویل مراکز بازیافت دهید.']},
 {id:'suspension',category:'سیستم تعلیق',title:'کمک‌فنر چه نقشی در کنترل خودرو دارد؟',summary:'تفاوت فنر و کمک‌فنر و علائم کاهش عملکرد سیستم تعلیق.',time:'۴ دقیقه',icon:I.Gauge,tone:'suspension',function:'فنر وزن خودرو و ضربه‌های مسیر را جذب می‌کند؛ کمک‌فنر نوسان فنر را کنترل می‌کند تا تماس چرخ با سطح جاده و پایداری خودرو بهتر حفظ شود.',symptoms:['ادامه نوسان بدنه پس از عبور از دست‌انداز','نشتی روغن روی بدنه کمک‌فنر','سایش نامنظم تایر یا کاهش پایداری در مسیر ناهموار'],checks:['کمک‌فنرها، بوش‌ها، اتصالات و لاستیک‌ها باید با هم بررسی شوند.','سایش تایر و تنظیم زوایای چرخ نیز می‌تواند بر رفتار خودرو اثر بگذارد.'],tips:['نوع و محل نصب قطعه (جلو یا عقب) و تیپ خودرو را دقیق تطبیق دهید.','در صورت توصیه سازنده یا متخصص، قطعات یک محور به‌صورت جفت تعویض شوند.','پس از تعمیر سیستم تعلیق، بررسی تنظیم زوایای چرخ را فراموش نکنید.']}
];
function AcademySection(){
 const [active,setActive]=useState(null);
 return <section className="section parts-academy">
  <div className="container">
   <div className="academy-heading"><div><span className="eyebrow">PARTS KNOWLEDGE HUB</span><h2>آکادمی استاتور</h2><p>قطعات خودرو را بهتر بشناسید؛ از وظیفه و علائم خرابی تا نکات انتخاب و نگهداری.</p></div><span className="academy-heading-mark"><I.BookOpenCheck/></span></div>
   <div className="academy-grid">
    {academyArticles.map(article=>{const Icon=article.icon;return <article className="academy-card" key={article.id}>
     <div className={'academy-art '+article.tone}><span className="academy-art-orbit"/><Icon/></div>
     <div className="academy-card-body"><div className="academy-meta"><span>{article.category}</span><small><I.Clock/>{article.time} مطالعه</small></div><h3>{article.title}</h3><p>{article.summary}</p><button type="button" onClick={()=>setActive(article)}>مطالعه راهنما <I.ArrowLeft/></button></div>
    </article>})}
   </div>
   <div className="academy-note"><I.Lightbulb/><span>این مطالب برای آشنایی عمومی هستند؛ تشخیص قطعی عیب و انتخاب قطعه باید با توجه به مشخصات خودرو و بررسی متخصص انجام شود.</span></div>
  </div>
  {active&&<div className="academy-overlay" role="presentation" onMouseDown={e=>{if(e.target===e.currentTarget)setActive(null)}}>
   <article className="academy-dialog" role="dialog" aria-modal="true" aria-labelledby="academy-dialog-title">
    <button className="academy-close" type="button" aria-label="بستن" onClick={()=>setActive(null)}><I.X/></button>
    <span className="eyebrow">{active.category} · راهنمای آموزشی</span><h2 id="academy-dialog-title">{active.title}</h2><p className="academy-lead">{active.summary}</p>
    <section><h3><I.Settings/> وظیفه این قطعه چیست؟</h3><p>{active.function}</p></section>
    <section><h3><I.AlertTriangle/> چه نشانه‌هایی را جدی بگیریم؟</h3><ul>{active.symptoms.map(item=><li key={item}>{item}</li>)}</ul></section>
    <section><h3><I.SearchCheck/> چه چیزهایی بررسی شود؟</h3><ul>{active.checks.map(item=><li key={item}>{item}</li>)}</ul></section>
    <section><h3><I.ShieldCheck/> نکات انتخاب و نگهداری</h3><ul>{active.tips.map(item=><li key={item}>{item}</li>)}</ul></section>
    <div className="academy-dialog-foot">برای انتخاب قطعه سازگار، نام خودرو، مدل، سال ساخت و در صورت امکان کد OEM را با اطلاعات قطعه تطبیق دهید.</div>
   </article>
  </div>}
 </section>;
}

function Home({go,parts=[],suppliers=[],categories=[],open,q,setQ,cats=[],setCat,texts={},user,onAuth=()=>{},openPhoto=()=>{},openFinder=()=>{},openMissing=()=>{},onSymptomTranscript=()=>{},homeAds=[]}) {
 const featured=parts.slice(0,12);
 const categoryIcons=[I.Disc3,I.Filter,I.Zap,I.CarFront,I.Settings,I.Lightbulb];
 const categoryNames=cats.filter(x=>x!=='همه').slice(0,6);
 const offers=parts.filter(p=>Number(p.stock)>0).slice(0,12);
 useEffect(()=>{
  const ids=['home-special-rail','home-featured-rail'];
  const timers=ids.map(id=>setInterval(()=>{
   const rail=document.getElementById(id);
   if(!rail||rail.matches(':hover')||rail.contains(document.activeElement)||rail.scrollWidth<=rail.clientWidth+4)return;
   const card=rail.firstElementChild;
   const gap=parseFloat(getComputedStyle(rail).columnGap||getComputedStyle(rail).gap)||0;
   const step=(card?.getBoundingClientRect().width||rail.clientWidth*.75)+gap;
   const isRtl=id==='home-special-rail';
   const atEnd=isRtl?rail.scrollLeft<=rail.clientWidth-rail.scrollWidth+8:rail.scrollLeft+rail.clientWidth>=rail.scrollWidth-8;
   const next=isRtl?rail.scrollLeft-step:rail.scrollLeft+step;
   const limit=isRtl?rail.clientWidth-rail.scrollWidth:rail.scrollWidth-rail.clientWidth;
   rail.scrollTo({left:atEnd?0:(isRtl?Math.max(next,limit):Math.min(next,limit)),behavior:'smooth'});
  },3600));
  return()=>timers.forEach(clearInterval);
 },[offers.length,featured.length]);
 return <>
  <section className="hero hero-new home-reference-hero">
   <div className="container home-reference-inner">
    <div className="home-reference-left">
     <button type="button" className="home-marketplace-cta" onClick={()=>go('marketplace-apply')}><I.Store/><span><b>مغازه‌ات را در بازار بزرگ استاتور افتتاح کن</b><small>همین الان مغازه‌ات را تأسیس کن و فروش محصولاتت را شروع کن</small></span><I.ArrowLeft/></button>
     <VoicePartAssistant go={go}/>
     <button type="button" className="home-photo-banner home-photo-banner-hero" onClick={openPhoto}>
      <span className="home-photo-banner-icon"><I.Camera/></span>
      <span className="home-photo-banner-copy"><b>قطعه را با عکس پیدا کن</b><strong>عکس قطعه را ارسال کن</strong><small>برای شناسایی و بررسی کارشناسی</small></span>
      <span className="home-photo-banner-cta">ارسال عکس <I.ArrowLeft/></span>
     </button>
     <button type="button" className="home-request-banner home-request-banner-hero" onClick={openMissing}>
      <span className="home-request-icon"><I.FilePlus2/></span>
      <span><b>درخواست قطعه نایاب</b><small>پیداش نکردی؟ مشخصاتش را بفرست تا تأمینش کنیم.</small></span>
      <I.ChevronLeft/>
     </button>
     <div className="home-symptom-tools">
      <button type="button" className="symptom-float home-symptom-link" onClick={()=>go('symptoms')}><I.Stethoscope/><span><b>قطعه‌یابی با شرح مشکل</b><small>راهنمای انتخاب قطعه</small></span><I.ArrowLeft/></button>
      <VoiceSymptomAssistant onTranscript={onSymptomTranscript}/>
     </div>
    </div>
    <div className="home-reference-copy">
     <h1>استاتور؛<br/>قطعه درست،<br/><em>برای خودروی شما</em></h1>
     <p>{texts['home.hero.subtitle']||'جستجوی دقیق، مقایسه هوشمند و تأمین مطمئن قطعات خودرو'}</p>
     <div className="home-car-visual-ctas">
      <img className="home-car-visual-art" src="/assets/stator-car-buttons.svg?v=20261220-hero9" alt="خودروی سمت چپ: ورود به بازارگاه مغازه‌داران استاتور؛ خودروی سمت راست: ورود به فروشگاه استاتور" />
      <span className="home-car-smoke smoke-a" aria-hidden="true"></span><span className="home-car-smoke smoke-b" aria-hidden="true"></span>
      <span className="home-car-lamp lamp-a" aria-hidden="true"></span><span className="home-car-lamp lamp-b" aria-hidden="true"></span>
      <button type="button" className="home-car-visual-hit home-car-visual-hit-left" onClick={()=>go('marketplace-stores')} aria-label="ورود به بازارگاه مغازه‌داران استاتور"></button>
      <button type="button" className="home-car-visual-hit home-car-visual-hit-right" onClick={()=>go('catalog')} aria-label="بررسی قطعه در استاتور"></button>
     </div>
     <div className="home-reference-shortcuts">
      <button type="button" onClick={()=>{setQ('');go('catalog')}}><I.ShieldCheck/> جستجو با کد OEM</button>
      <button type="button" onClick={openFinder}><I.CarFront/> تطبیق با خودرو</button>
      <button type="button" onClick={()=>go('suppliers')}><I.Handshake/> تأمین‌کنندگان معتبر</button><button type="button" onClick={()=>go('marketplace')}><I.Store/> پیشنهادهای مغازه‌ها</button>
     </div>
    </div>
   </div>
  </section>
  <div className="container" style={{marginTop:12}}><AndroidInstallBanner/></div>
  {homeAds.length>0&&<section className="container home-managed-ads">{homeAds.map(ad=><a key={ad.id} href={ad.target_url||'#/catalog'} className="home-managed-ad" style={ad.image_url?{backgroundImage:'linear-gradient(90deg,rgba(5,18,34,.86),rgba(5,18,34,.18)),url('+ad.image_url+')'}:{}}><span><b>{ad.title}</b>{ad.subtitle&&<small>{ad.subtitle}</small>}{ad.offer_code&&<em>کد آفر: {ad.offer_code}</em>}</span><I.ArrowLeft/></a>)}</section>}
  <section className="home-reference-actions container">
   <section className="home-special-offers" aria-labelledby="home-special-title">
    <div className="home-rail-heading"><div className="home-special-heading"><span></span><h2 id="home-special-title">پیشنهادهای ویژه</h2><I.Trophy/><span></span></div><div className="home-rail-controls" aria-label="کنترل اسلایدر پیشنهادهای ویژه"><button type="button" aria-label="قبلی" onClick={()=>scrollHomeRail('home-special-rail',-1)}><I.ChevronRight/></button><button type="button" aria-label="بعدی" onClick={()=>scrollHomeRail('home-special-rail',1)}><I.ChevronLeft/></button></div></div>
    {offers.length?<div id="home-special-rail" className="home-special-grid home-product-rail" role="region" aria-label="اسلایدر پیشنهادهای ویژه">{offers.map(p=><button type="button" className="home-special-card" key={p.id} onClick={()=>open(p)}>
      <span className="home-special-status">موجود</span><img src={p.image_url||partImage(p.category)} alt={p.name} loading="lazy"/><b className="home-special-name">{p.name}</b><strong className="home-special-price">{p.price_mode==='UNANNOUNCED'&&!hasCartPrice(p)?(texts['pricing.unannounced_label']||'قیمت اعلام نشده'):(p.price_mode==='CALL'||p.price_on_request)&&!cartCanUseWholesale(p)?'تماس بگیرید' :money(Number(p.price)>0?p.price:p.wholesale_price)}</strong>{p.price_mode==='FIXED'&&Number(p.compare_at_price)>Number(p.price)&&<del className="product-old-price">{money(p.compare_at_price)}</del>}<span className="home-special-meta"><span><I.Package/> موجودی {Number(p.stock).toLocaleString('fa-IR')}</span><span>{p.brand||'قطعه خودرو'}</span></span>
    </button>)}</div>:<Empty title="فعلاً پیشنهاد فعالی ثبت نشده است" text="با ثبت قطعات دارای موجودی، این بخش به‌روز می‌شود."/>}
    <button type="button" className="home-special-more" onClick={()=>go('hunter')}>مقایسه قیمت و زمان تحویل <I.ArrowLeft/></button>
   </section>
  </section>
  <section className="section home-category-strip">
   <div className="container">
    <div className="home-section-heading"><div><span className="eyebrow">EXPLORE PARTS</span><h2>دسته‌بندی قطعات</h2><p>مستقیم برو سراغ گروه قطعه موردنظرت.</p></div><button type="button" onClick={()=>go('catalog')}>همه دسته‌ها <I.ArrowLeft/></button></div>
    <div className="home-category-rail">
     {categoryNames.map((name,index)=>{const Icon=categoryIcons[index%categoryIcons.length];const category=categories.find(item=>item.name===name);return <button type="button" className="home-category-tile" key={name} onClick={()=>{setCat(name);go('catalog')}}><span>{category?.image_url?<img src={category.image_url} alt={name} loading="lazy"/>:<Icon/>}</span><b>{name}</b><small>مشاهده قطعات <I.ArrowLeft/></small></button>})}
    </div>
   </div>
  </section>
  <section className="section home-featured-section">
   <div className="container">
    <div className="home-section-heading"><div><span className="eyebrow">FEATURED PARTS</span><h2>قطعات پیشنهادی</h2><p>گزیده‌ای از قطعات ثبت‌شده در کاتالوگ استاتور.</p></div><div className="home-featured-actions"><div className="home-rail-controls" aria-label="کنترل اسلایدر قطعات پیشنهادی"><button type="button" aria-label="قبلی" onClick={()=>scrollHomeRail('home-featured-rail',-1)}><I.ChevronRight/></button><button type="button" aria-label="بعدی" onClick={()=>scrollHomeRail('home-featured-rail',1)}><I.ChevronLeft/></button></div><button type="button" onClick={()=>go('catalog')}>مشاهده کاتالوگ <I.ArrowLeft/></button></div></div>
    {featured.length?<div id="home-featured-rail" className="product-grid home-featured-grid home-product-rail" role="region" aria-label="اسلایدر قطعات پیشنهادی">{featured.map(p=><ProductCard key={p.id} p={p} open={open} texts={texts}/>)}</div>:<Empty title="هنوز قطعه‌ای ثبت نشده است" text="به‌زودی محصولات کاتالوگ اینجا در دسترس قرار می‌گیرند."/>}
   </div>
  </section>
  <section className="home-trust-band"><div className="container"><div><I.ShieldCheck/><span><b>جستجوی دقیق</b><small>نام، کد OEM و خودرو</small></span></div><div><I.GitCompare/><span><b>مقایسه هوشمند</b><small>قیمت و زمان تحویل</small></span></div><div><I.Handshake/><span><b>شبکه تأمین</b><small>ارتباط با فروشندگان</small></span></div></div></section>
 </>;
}
function Stat({n,t}){return <div className="stat"><b>{n}</b><span>{t}</span></div>};function SectionHead({eyebrow,title,action,onClick}){return <div className="section-head"><div><span className="eyebrow">{eyebrow}</span><h2>{title}</h2></div><button onClick={onClick}>{action}<I.ArrowLeft/></button></div>}

function scrollHomeRail(id,direction){const rail=document.getElementById(id);if(!rail)return;const card=rail.firstElementChild;const gap=parseFloat(getComputedStyle(rail).columnGap||getComputedStyle(rail).gap)||0;const step=(card?.getBoundingClientRect().width||rail.clientWidth*.78)+gap;const rtl=id==='home-special-rail';const max=rtl?rail.clientWidth-rail.scrollWidth:rail.scrollWidth-rail.clientWidth;const next=rail.scrollLeft+direction*step;rail.scrollTo({left:rtl?(next>0?max:next<max?0:next):(next<0?max:next>max?0:next),behavior:'smooth'});}

function partImage(category='') {
 return '/images/vehicles/part-placeholder.svg';
}

function ProductCard({p,open,fav,toggleFav,compare,toggleCompare,texts={}}){
  return <article className="product-card">
    <div className="product-image" style={{backgroundImage:`linear-gradient(0deg,rgba(8,20,36,.42),rgba(8,20,36,.02)),url(${p.image_url||partImage(p.category)})`}}>
      <span>{p.category}</span>
    </div>
    <div className="product-body">
      <div className="product-brand">{p.brand} <span>OEM</span></div>
      <h3>{p.name}</h3><code>{p.oem}</code><p>{p.description}</p>
      <div className="product-meta">
        <span><I.Package/> موجودی {p.stock}</span>
        <span><I.ShieldCheck/> {p.warranty}</span>
      </div>
      <div className="product-foot">
        <strong>{(p.price_mode==='CALL'||p.price_on_request)&&!cartCanUseWholesale(p)?'تماس بگیرید':(p.price_mode==='UNANNOUNCED'&&!hasCartPrice(p))||(!p.price_mode)?(texts['pricing.unannounced_label']||'قیمت اعلام نشده'):p.sales_mode==='WHOLESALE_ONLY'&&p.wholesale_price!=null?money(p.wholesale_price)+' (عمده)' :money(Number(p.price)>0?p.price:p.wholesale_price)}</strong>{p.price_mode==='FIXED'&&Number(p.compare_at_price)>Number(p.price)&&<del className="product-old-price">{money(p.compare_at_price)}</del>}{p.wholesale_price!=null&&p.sales_mode!=='RETAIL_ONLY'&&<small className="product-wholesale-hint">عمده: {money(p.wholesale_price)} · از {Number(p.wholesale_min_qty||1).toLocaleString('fa-IR')} عدد</small>}
        <a href={"#/product/"+p.id} onClick={e=>{e.preventDefault();open?.(p)}} className="primary small">جزئیات</a>
      </div>
    </div>
  </article>;
}
function ImagePartFinder({user,onAuth=()=>{},openPart=()=>{},collapsed=false}){
 const [expanded,setExpanded]=useState(false);
 const [file,setFile]=useState(null),[preview,setPreview]=useState(''),[description,setDescription]=useState(''),[shareWithSuppliers,setShareWithSuppliers]=useState(false),[busy,setBusy]=useState(false),[result,setResult]=useState(null),[error,setError]=useState('');
 const [supplierOffers,setSupplierOffers]=useState([]);
 const galleryInput=useRef(null),cameraInput=useRef(null);
 const refreshSupplierOffers=async()=>{if(!result?.request_id)return;try{setSupplierOffers(await api('/parts/image-identify/'+result.request_id+'/offers'))}catch(e){setError(e.message)}};
 const normalizeImage=async original=>{
  if(['image/jpeg','image/png','image/webp'].includes(original.type))return original;
  if(!original.type.startsWith('image/'))throw new Error('لطفاً یک فایل تصویری انتخاب کنید.');
  try{const bitmap=await createImageBitmap(original);const canvas=document.createElement('canvas');canvas.width=bitmap.width;canvas.height=bitmap.height;canvas.getContext('2d').drawImage(bitmap,0,0);bitmap.close?.();const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',.9));if(!blob)throw new Error();return new File([blob],original.name.replace(/\.[^.]+$/,'')+'.jpg',{type:'image/jpeg',lastModified:Date.now()})}catch{throw new Error('این فرمت تصویر در گوشی قابل تبدیل نیست. لطفاً عکس را با فرمت JPG یا PNG از گالری انتخاب کنید.')}
 };
 const chooseFile=async e=>{const original=e.target.files?.[0];if(!original)return;setError('');setResult(null);setSupplierOffers([]);if(original.size>20*1024*1024){setError('حجم عکس اولیه نباید بیشتر از ۲۰ مگابایت باشد.');e.target.value='';return}try{const normalized=await normalizeImage(original);if(normalized.size>8*1024*1024)throw new Error('حجم تصویر پس از آماده‌سازی باید کمتر از ۸ مگابایت باشد.');setFile(normalized)}catch(err){setFile(null);setPreview('');setError(err.message)}};
 useEffect(()=>{if(!file){setPreview('');return}const url=URL.createObjectURL(file);setPreview(url);return()=>URL.revokeObjectURL(url)},[file]);
 useEffect(()=>{if(!result?.request_id||!result.shared_with_suppliers){setSupplierOffers([]);return}let alive=true;api('/parts/image-identify/'+result.request_id+'/offers').then(x=>{if(alive)setSupplierOffers(x||[])}).catch(()=>{});return()=>{alive=false}},[result?.request_id,result?.shared_with_suppliers]);
 const submit=async e=>{e.preventDefault();if(!file){setError('ابتدا از دوربین عکس بگیرید یا یک تصویر از گالری انتخاب کنید.');return}if(!user){onAuth();return}setBusy(true);setError('');setResult(null);try{const fd=new FormData();fd.append('image',file,file.name);fd.append('description',description);fd.append('share_with_suppliers',String(shareWithSuppliers));const r=await api('/parts/image-identify',{method:'POST',body:fd});setResult(r)}catch(e){setError(e.message||'ارسال درخواست شناسایی انجام نشد.')}finally{setBusy(false)}};
  return <section id="home-photo-finder" className={collapsed ? `image-part-finder image-part-finder-collapsible${expanded ? ' is-expanded' : ''}` : 'image-part-finder'}>
   {collapsed&&<button type="button" className="image-finder-disclosure-trigger" aria-expanded={expanded} aria-controls="catalog-photo-finder-content" onClick={()=>setExpanded(value=>!value)}><span className="image-finder-disclosure-icon"><I.ImagePlus/></span><span className="image-finder-disclosure-copy"><b>قطعه را با عکس پیدا کن</b><small>برای انتخاب یا گرفتن عکس، این بخش را باز کن</small></span><I.ChevronDown className="image-finder-disclosure-chevron"/></button>}
  <div id={collapsed?'catalog-photo-finder-content':undefined} className={collapsed?'image-part-finder-content':''}><div className="image-finder-copy"><span className="eyebrow">PHOTO PART IDENTIFICATION</span><h2>قطعه را با عکس پیدا کن</h2><p>از دوربین عکس بگیر یا از گالری گوشی و فایل‌های دستگاه تصویر انتخاب کن. درخواست برای بررسی کارشناس ثبت می‌شود و در صورت نوشتن نام یا کد احتمالی، گزینه‌های مشابه کاتالوگ هم در دسترس قرار می‌گیرند.</p><ul><li><I.Camera/> عکس واضح از قطعه</li><li><I.ScanSearch/> بررسی و تطبیق توسط کارشناس</li><li><I.BadgeCheck/> تأیید نهایی پیش از خرید</li></ul></div><form className="image-finder-form" onSubmit={submit}>
  <input ref={galleryInput} className="visually-hidden-file" type="file" accept="image/*" onChange={chooseFile}/>
  <input ref={cameraInput} className="visually-hidden-file" type="file" accept="image/*" capture="environment" onChange={chooseFile}/>
  {preview?<div className="image-dropzone image-dropzone-preview"><img src={preview} alt="تصویر کوچک قطعه"/><span className="image-file-name">{file?.name}</span></div>:<div className="image-dropzone-empty"><I.ImagePlus size={34}/><b>تصویر قطعه را اضافه کنید</b><small>JPG، PNG، WEBP و تصاویر قابل تبدیل از گوشی · حداکثر ۸ مگابایت</small></div>}
  <div className="image-picker-actions"><button type="button" onClick={()=>galleryInput.current?.click()}><I.Images/> انتخاب از گالری / فایل‌ها</button><button type="button" onClick={()=>cameraInput.current?.click()}><I.Camera/> گرفتن عکس با دوربین</button>{file&&<button type="button" className="image-clear-button" onClick={()=>{setFile(null);setResult(null);setError('');if(galleryInput.current)galleryInput.current.value='';if(cameraInput.current)cameraInput.current.value=''}}><I.Trash2/> حذف عکس</button>}</div>
  <label className="image-description">نام، کد یا توضیح احتمالی قطعه (اختیاری)<input value={description} onChange={e=>setDescription(e.target.value)} placeholder="مثلاً سنسور اکسیژن پژو ۲۰۶ یا کد OEM"/></label>
  <label className="image-share-choice"><input type="checkbox" checked={shareWithSuppliers} onChange={e=>setShareWithSuppliers(e.target.checked)}/> ارسال تصویر برای تأمین‌کنندگان احراز‌شده جهت دریافت پیشنهاد</label>
  <button className="primary" type="submit" disabled={busy||!file}>{busy?<><I.LoaderCircle className="spin"/> در حال ارسال درخواست...</>:<><I.ScanSearch/> ثبت درخواست شناسایی قطعه</>}</button>
  <p className="image-identify-disclaimer">تحلیل خودکار تصویر در صورت پیکربندی مدل بینایی انجام می‌شود؛ خروجی صرفاً پیشنهاد اولیه است و پیش از خرید باید توسط کارشناس و با مشخصات خودرو تأیید شود.</p>
  {error&&<p className="image-finder-error" role="alert">{error}</p>}
 </form>{result&&<div className="image-finder-result"><div className="image-result-status"><I.CheckCircle2/><div><b>درخواست بررسی با موفقیت ثبت شد</b><span>شماره پیگیری: {result.request_id} · وضعیت: در انتظار بررسی کارشناس</span>{result.shared_with_suppliers>0&&<span>تصویر برای {result.shared_with_suppliers} تأمین‌کننده احراز‌شده ارسال شد.</span>}</div></div><p>{result.message}</p>{result.shared_with_suppliers>0&&<button type="button" className="table-action" onClick={refreshSupplierOffers}>به‌روزرسانی پیشنهادهای فروشندگان</button>}{supplierOffers.length>0&&<div className="image-supplier-offers"><b>پیشنهادهای تأمین‌کنندگان</b>{supplierOffers.map((x,i)=><div key={i}><span><strong>{x.supplier_name}</strong><small>{x.suggested_part_name||'نام قطعه اعلام نشده'} · {x.verified?'احراز‌شده':'تأییدنشده'}</small>{x.note&&<small>{x.note}</small>}</span><strong>{money(x.unit_price)}<small>تحویل {x.delivery_days} روز</small></strong></div>)}</div>}{result.matches?.length>0&&<><b>گزینه‌های مشابه بر اساس توضیحات شما (تأییدنشده)</b><div className="image-match-list">{result.matches.map(p=><button type="button" key={p.id} onClick={()=>openPart(p)}><span>{p.name}<small>{p.brand} · OEM: {p.oem}</small></span><I.ArrowLeft/></button>)}</div></>}</div>}</div></section>
}
function Catalog({texts={},parts,cats,cat,setCat,brands,brand,setBrand,q,setQ,favorites,toggleFav,compare,toggleCompare,user,onAuth,open,addToCart=()=>{},vehicles=[]}){
 const [sort,setSort]=useState('recommended');
 const [view,setView]=useState('grid');
 const [filtersOpen,setFiltersOpen]=useState(false);
 const [visibleCount,setVisibleCount]=useState(12);
 const [vehicleBrand,setVehicleBrand]=useState('همه');
 const [vehicleId,setVehicleId]=useState('');
 const [compatibleIds,setCompatibleIds]=useState(null);
 const [fitmentLoading,setFitmentLoading]=useState(false);
 const [fitmentError,setFitmentError]=useState('');
 const [stockOnly,setStockOnly]=useState(false);
 const [authenticity,setAuthenticity]=useState('همه');
 const [country,setCountry]=useState('همه');
 const [minPrice,setMinPrice]=useState('');
 const [maxPrice,setMaxPrice]=useState('');
 const [groups,setGroups]=useState([]),[groupId,setGroupId]=useState(''),[groupPartIds,setGroupPartIds]=useState(null),[catalogAds,setCatalogAds]=useState([]);
 useEffect(()=>{let alive=true;api('/catalog/groups').then(rows=>{if(alive)setGroups(rows||[])}).catch(()=>{if(alive)setGroups([])});api('/ads?placement=CATALOG').then(rows=>{if(alive)setCatalogAds(rows||[])}).catch(()=>{if(alive)setCatalogAds([])});return()=>{alive=false}},[]);
 useEffect(()=>{let alive=true;if(!groupId){setGroupPartIds(null);return()=>{alive=false}}setGroupPartIds(new Set());api('/catalog/groups/'+groupId+'/part-ids').then(x=>{if(alive)setGroupPartIds(new Set((x.part_ids||[]).map(Number)))}).catch(()=>{if(alive)setGroupPartIds(new Set())});return()=>{alive=false}},[groupId]);
 const vehicleBrands=useMemo(()=>['همه',...new Set(vehicles.map(v=>v.brand).filter(Boolean))],[vehicles]);
 const vehicleModels=useMemo(()=>vehicles.filter(v=>v.brand===vehicleBrand),[vehicles,vehicleBrand]);
 const countries=useMemo(()=>['همه',...new Set(parts.map(p=>String(p.manufacturer_country||'').trim()).filter(Boolean))],[parts]);
 const authenticityValues=useMemo(()=>[...new Set(parts.map(p=>String(p.authenticity_status||'UNKNOWN').trim()).filter(Boolean))],[parts]);
 useEffect(()=>{
  let alive=true;
  if(!vehicleId){setCompatibleIds(null);setFitmentError('');setFitmentLoading(false);return()=>{alive=false}}
  setFitmentLoading(true);setFitmentError('');setCompatibleIds([]);
  api('/fitments?vehicle_id='+encodeURIComponent(vehicleId)).then(rows=>{if(alive)setCompatibleIds(new Set((rows||[]).map(x=>Number(x.part_id))))}).catch(()=>{if(alive){setCompatibleIds(new Set());setFitmentError('دریافت سازگاری خودرو ممکن نشد؛ دوباره تلاش کنید.')}}).finally(()=>{if(alive)setFitmentLoading(false)});
  return()=>{alive=false};
 },[vehicleId]);
 const filteredProducts=useMemo(()=>parts.filter(p=>{
  if(groupId&&(!groupPartIds||!groupPartIds.has(Number(p.id))))return false;
  if(vehicleId&&(!compatibleIds||!compatibleIds.has(Number(p.id))))return false;
  if(stockOnly&&Number(p.stock||0)<=0)return false;
  if(authenticity!=='همه'&&String(p.authenticity_status||'UNKNOWN')!==authenticity)return false;
  if(country!=='همه'&&String(p.manufacturer_country||'').trim()!==country)return false;
  if(minPrice!==''&&Number(p.price||0)<Number(minPrice))return false;
  if(maxPrice!==''&&Number(p.price||0)>Number(maxPrice))return false;
  return true;
 }),[parts,groupId,groupPartIds,vehicleId,compatibleIds,stockOnly,authenticity,country,minPrice,maxPrice]);
 const sorted=useMemo(()=>[...filteredProducts].sort((a,b)=>sort==='price-low'?Number(a.price)-Number(b.price):sort==='price-high'?Number(b.price)-Number(a.price):sort==='name'?String(a.name).localeCompare(String(b.name),'fa'):Number(b.stock||0)-Number(a.stock||0)),[filteredProducts,sort]);
 const visibleProducts=sorted.slice(0,visibleCount);
 useEffect(()=>setVisibleCount(12),[parts,sort,cat,brand,q,groupId,vehicleId,stockOnly,authenticity,country,minPrice,maxPrice]);
 const resetFilters=()=>{setCat('همه');setBrand('همه');setQ('');setGroupId('');setVehicleBrand('همه');setVehicleId('');setStockOnly(false);setAuthenticity('همه');setCountry('همه');setMinPrice('');setMaxPrice('')};
 const counts=cats.map(c=>({name:c,count:c==='همه'?parts.length:parts.filter(p=>p.category===c).length}));
 const authLabel=value=>({'UNKNOWN':'نامشخص','ORIGINAL':'اصل','AUTHENTIC':'اصالت تأییدشده','VERIFIED':'تأییدشده','COUNTERFEIT':'غیراصل','FAKE':'غیراصل','UNVERIFIED':'تأییدنشده'}[value]||value);
 return <main className="container page premium-catalog">
  <div className="storefront-hero"><div className="storefront-copy"><span className="eyebrow">STATOUR PARTS MARKET</span><h1>بازار تخصصی قطعات خودرو</h1><p>قطعه مناسب را سریع‌تر پیدا کنید؛ مشخصات فنی، اصالت و پیشنهادهای تأمین را یک‌جا بررسی کنید.</p><div className="storefront-benefits"><span><I.ShieldCheck/> تأمین‌کنندگان احراز‌شده</span><span><I.Fingerprint/> شناسنامه قطعه</span><span><I.GitCompare/> مقایسه هوشمند</span></div></div><div className="storefront-search"><label htmlFor="store-search">جستجوی هوشمند در بازار قطعات</label><div><I.Search/><input id="store-search" value={q} onChange={e=>setQ(e.target.value)} onKeyDown={e=>e.key==='Enter'&&document.getElementById('store-products')?.scrollIntoView({behavior:'smooth'})} placeholder="نام قطعه، کد OEM یا برند را وارد کنید..."/><button type="button" onClick={()=>document.getElementById('store-products')?.scrollIntoView({behavior:'smooth'})}>جستجو</button></div><small>مثال: لنت ترمز · 04465-0D150 · Bosch</small></div></div>
  {catalogAds.length>0&&<section className="container home-managed-ads">{catalogAds.map(ad=><a key={ad.id} href={ad.target_url||'#/catalog'} className="home-managed-ad" style={ad.image_url?{backgroundImage:'linear-gradient(90deg,rgba(5,18,34,.86),rgba(5,18,34,.18)),url('+ad.image_url+')'}:{}}><span><b>{ad.title}</b>{ad.subtitle&&<small>{ad.subtitle}</small>}{ad.offer_code&&<em>کد آفر: {ad.offer_code}</em>}</span><I.ArrowLeft/></a>)}</section>}
  <div className="store-trust-strip"><span><I.Truck/> پیگیری وضعیت تأمین</span><span><I.BadgeCheck/> اطلاعات اصالت شفاف</span><span><I.Headset/> پشتیبانی تخصصی</span><span><I.RefreshCw/> امکان بررسی چند تأمین‌کننده</span></div>
  <div className="store-category-heading"><div><span className="eyebrow">SHOP BY CATEGORY</span><h2>خرید بر اساس دسته‌بندی</h2></div><label className="store-category-select-label"><span>انتخاب دسته‌بندی</span><select aria-label="انتخاب دسته‌بندی محصولات" value={cat} onChange={e=>{setCat(e.target.value);document.getElementById('store-products')?.scrollIntoView({behavior:'smooth'})}}>{cats.map(c=><option key={c} value={c}>{c==='همه'?'همه دسته‌بندی‌ها':c} · {new Intl.NumberFormat('fa-IR').format(c==='همه'?parts.length:parts.filter(p=>p.category===c).length)} کالا</option>)}</select></label></div>
  <ImagePartFinder user={user} onAuth={onAuth} openPart={open} collapsed/>
  <div className="store-layout" id="store-products">
   <aside className={'store-filters'+(filtersOpen?' open':'')}><div className="store-filter-title"><b>فیلتر محصولات</b><button type="button" onClick={resetFilters}>حذف فیلترها</button></div>
    <section><h3>خودرو سازگار</h3><select aria-label="برند خودرو" value={vehicleBrand} onChange={e=>{setVehicleBrand(e.target.value);setVehicleId('')}}><option value="همه">همه خودروسازها</option>{vehicleBrands.filter(x=>x!=='همه').map(x=><option key={x} value={x}>{x}</option>)}</select><select aria-label="مدل خودرو" value={vehicleId} onChange={e=>setVehicleId(e.target.value)} disabled={vehicleBrand==='همه'}><option value="">همه مدل‌ها</option>{vehicleModels.map(v=><option key={v.id} value={String(v.id)}>{v.model}{v.trim?' · '+v.trim:''}{v.engine?' · '+v.engine:''}</option>)}</select>{vehicleId&&<small className="store-filter-hint">فقط قطعات دارای سازگاری تأییدشده در دسترس قرار می‌گیرند.</small>}{fitmentLoading&&<small className="store-filter-hint">در حال بررسی سازگاری...</small>}{fitmentError&&<small className="store-filter-error">{fitmentError}</small>}</section>
    <section><h3>دسته‌بندی کالا</h3><select aria-label="فیلتر بر اساس دسته‌بندی" value={cat} onChange={e=>setCat(e.target.value)}>{counts.map(c=><option key={c.name} value={c.name}>{c.name==='همه'?'همه دسته‌بندی‌ها':c.name} · {new Intl.NumberFormat('fa-IR').format(c.count)} کالا</option>)}</select></section>
    <section><h3>گروه محصولات</h3><select aria-label="فیلتر بر اساس گروه محصولات" value={groupId} onChange={e=>setGroupId(e.target.value)}><option value="">همه گروه‌ها</option>{groups.map(g=><option key={g.id} value={String(g.id)}>{g.name}</option>)}</select>{groupId&&<small className="store-filter-hint">اعمال گروه بر اساس خودرو، دسته و ویژگی‌های تعریف‌شده</small>}</section>
    <section><h3>برند سازنده قطعه</h3><select value={brand} onChange={e=>setBrand(e.target.value)}>{brands.map(b=><option key={b} value={b}>{b==='همه'?'همه برندها':b}</option>)}</select></section>
    <section><h3>موجودی</h3><label className="store-filter-check"><input type="checkbox" checked={stockOnly} onChange={e=>setStockOnly(e.target.checked)}/> فقط کالاهای موجود</label></section>
    <section><h3>وضعیت اصالت</h3><select aria-label="وضعیت اصالت کالا" value={authenticity} onChange={e=>setAuthenticity(e.target.value)}><option value="همه">همه وضعیت‌ها</option>{authenticityValues.map(v=><option key={v} value={v}>{authLabel(v)}</option>)}</select></section>
    <section><h3>کشور سازنده</h3><select aria-label="کشور سازنده" value={country} onChange={e=>setCountry(e.target.value)}>{countries.map(v=><option key={v} value={v}>{v==='همه'?'همه کشورها':v}</option>)}</select></section>
    <section><h3>محدوده قیمت</h3><div className="store-price-range"><label>از<input type="number" min="0" inputMode="numeric" value={minPrice} onChange={e=>setMinPrice(e.target.value)} placeholder="حداقل"/></label><label>تا<input type="number" min="0" inputMode="numeric" value={maxPrice} onChange={e=>setMaxPrice(e.target.value)} placeholder="حداکثر"/></label></div></section>
    <div className="store-filter-note"><I.Info/><span>سازگاری خودرو فقط بر اساس ارتباط‌های ثبت‌شده و تأییدشده در دسترس قرار می‌گیرد؛ اگر برای خودرویی نتیجه‌ای نیست، به معنی ناسازگاری قطعی همه قطعات نیست.</span></div>
   </aside>
   <section className="store-results"><div className="store-results-head"><div><span className="eyebrow">PARTS COLLECTION</span><h2>{cat==='همه'?'همه قطعات خودرو':cat}</h2><p>{new Intl.NumberFormat('fa-IR').format(sorted.length)} کالا مطابق فیلترهای انتخابی</p></div><div className="store-result-actions"><button type="button" className="store-mobile-filter" onClick={()=>setFiltersOpen(v=>!v)}><I.SlidersHorizontal/> فیلترها</button><label>مرتب‌سازی<select value={sort} onChange={e=>setSort(e.target.value)}><option value="recommended">پیشنهادی</option><option value="price-low">ارزان‌ترین</option><option value="price-high">گران‌ترین</option><option value="name">نام کالا</option></select></label><div className="store-view-toggle"><button type="button" aria-label="چیدمان شبکه‌ای" className={view==='grid'?'active':''} onClick={()=>setView('grid')}><I.LayoutGrid/></button><button type="button" aria-label="چیدمان فهرستی" className={view==='list'?'active':''} onClick={()=>setView('list')}><I.List/></button></div></div></div>
    {visibleProducts.length?<div className={'product-grid store-product-grid '+(view==='list'?'list-view':'')}>{visibleProducts.map(p=><div key={p.id} className="product-wrap"><ProductCard p={p} open={open}/><div className="card-tools">{cartIsDisabled(p)?<span className="cart-disabled-tooltip" title={p.cart_disabled_reason||'خرید آنلاین این محصول فعلاً غیرفعال است'}><button type="button" className="cart-disabled-button" disabled aria-label="سبد خرید" title={p.cart_disabled_reason||'سبد خرید'}><I.ShoppingCart/></button></span>:<button type="button" disabled={!hasCartPrice(p)} onClick={()=>addToCart(p)} aria-label="سبد خرید" title="سبد خرید"><I.ShoppingCart/></button>}<button type="button" onClick={()=>toggleFav(p.id)} aria-label={favorites.includes(p.id)?'حذف از علاقه‌مندی‌ها':'ذخیره'} title={favorites.includes(p.id)?'حذف از علاقه‌مندی‌ها':'ذخیره'}><I.Heart fill={favorites.includes(p.id)?'currentColor':'none'}/></button><button type="button" onClick={()=>toggleCompare(p.id)}><I.GitCompare/> {compare.includes(p.id)?'در مقایسه':'مقایسه'}</button></div></div>)}</div>:!fitmentLoading&&<Empty title="محصولی پیدا نشد" text="فیلترها یا عبارت جستجو را تغییر دهید."/>}
    {visibleCount<sorted.length&&<div className="store-load-more-wrap"><p>مشاهده {visibleProducts.length.toLocaleString('fa-IR')} از {sorted.length.toLocaleString('fa-IR')} محصول</p><button type="button" className="store-load-more" onClick={()=>setVisibleCount(n=>Math.min(n+12,sorted.length))}>مشاهده بیشتر <I.ChevronDown/></button></div>}
   </section>
  </div>
 </main>
}
function WorkshopDirectoryPage(){const [rows,setRows]=useState([]),[loading,setLoading]=useState(true),[error,setError]=useState('');useEffect(()=>{let alive=true;api('/workshops').then(data=>{if(alive)setRows(Array.isArray(data)?data:[])}).catch(e=>{if(alive)setError(e.message)}).finally(()=>{if(alive)setLoading(false)});return()=>{alive=false}},[]);return <main className="container page feature-page"><div className="page-hero"><div><span className="eyebrow">STATOUR WORKSHOP NETWORK</span><h1>تعمیرگاه استاتور</h1><p>تعمیرگاه‌های ثبت‌شده و تأییدشده در شبکه استاتور را بر اساس نام و شهر پیدا کنید و برای هماهنگی خدمات با آن‌ها تماس بگیرید.</p></div><div className="network-card"><I.Wrench/><b>شبکه تعمیرگاه‌ها</b><span>نمایش پروفایل‌های تأییدشده</span></div></div>{loading?<div className="panel-loading"><I.LoaderCircle className="spin"/> در حال دریافت تعمیرگاه‌ها...</div>:error?<div className="error-box" role="alert">{error}</div>:rows.length?<div className="supplier-grid workshop-directory-grid">{rows.map(row=><article className="supplier-card workshop-directory-card" key={row.id}><div className="supplier-avatar"><I.Wrench/></div><div className="supplier-main"><div className="supplier-title"><h3>{row.name}</h3>{row.verified&&<span><I.BadgeCheck/> تأییدشده</span>}</div><div className="supplier-meta"><span><I.MapPin/> {row.city||'شهر ثبت نشده'}</span></div>{row.address&&<p>{row.address}</p>}<div className="supplier-actions">{row.phone?<a className="primary" href={'tel:'+String(row.phone).replace(/[^0-9+]/g,'')}><I.Phone/> تماس با تعمیرگاه</a>:<span className="panel-note">شماره تماس عمومی ثبت نشده است</span>}</div></div></article>)}</div>:<Empty title="هنوز تعمیرگاه تأییدشده‌ای در فهرست عمومی نیست" text="پس از ثبت و تأیید پروفایل تعمیرگاه‌ها، اطلاعات آن‌ها در این بخش نمایش داده می‌شود."/>}</main>}
function Suppliers({texts={},suppliers,send}){return <main className="container page"><div className="page-hero"><div><span className="eyebrow">{texts['suppliers.header.eyebrow']||'SUPPLIER NETWORK'}</span><h1>{texts['suppliers.header.title']||'تأمین‌کنندگان'}</h1><p>{texts['suppliers.header.description']||'تأمین‌کننده را بر اساس احراز هویت، شهر، امتیاز و زمان تحویل بررسی کنید.'}</p></div><div className="network-card"><I.ShieldCheck/><b>شبکه احراز‌شده</b><span>کنترل هویت و عملکرد</span></div></div><div className="supplier-grid">{suppliers.map(s=><SupplierCard key={s.id} s={s} send={()=>send(s.owner_user_id,'گفتگو درباره تامین قطعات')}/>)}</div></main>}
function SupplierCard({s,send}){
  const demo = !s.owner_user_id && String(s.description || '').includes('نمونه');
  const canMessage = !demo && !!s.owner_user_id && !!s.account_is_active;
  return <article className="supplier-card">
    <div className="supplier-avatar"><I.Store/></div>
    <div className="supplier-main">
      <div className="supplier-title"><h3>{s.name}</h3>
        {!demo&&s.verified&&<span><I.BadgeCheck/> احراز شده</span>}
        
      </div>
      <p>{s.description}</p>
      <div className="supplier-meta">
        <span><I.MapPin/> {s.city}</span>
        {!demo&&<><span><I.Star/> {s.rating}</span><span><I.Truck/> {s.delivery_days} روز</span></>}
      </div>
      <div className="supplier-actions">
        <button className="primary" onClick={send} disabled={!canMessage}>
          <I.MessageCircle/> {demo?'قابلیت پیام‌رسانی در دسترس نیست':!s.owner_user_id?'حساب متصل نیست':!s.account_is_active?'حساب غیرفعال است':'پیام مستقیم'}
        </button>
        <button disabled={demo}>{demo?'تماس در دسترس نیست':<><I.Phone/> تماس</>}</button>
      </div>
    </div>
  </article>;
}
function OrdersPage({user,onAuth=()=>{},go}){
 const [rows,setRows]=useState([]),[tracking,setTracking]=useState({}),[error,setError]=useState(''),[gatewayReady,setGatewayReady]=useState(false);
 useEffect(()=>{api('/orders/payment/config').then(x=>setGatewayReady(!!x.zarinpal_configured)).catch(()=>setGatewayReady(false))},[]);
 useEffect(()=>{if(!user)return;let alive=true;api('/orders/mine').then(async orders=>{if(!alive)return;setRows(orders);const entries=await Promise.all(orders.map(async o=>[o.id,await api('/orders/'+o.id+'/tracking').catch(()=>[])]));if(alive)setTracking(Object.fromEntries(entries))}).catch(e=>alive&&setError(e.message));return()=>{alive=false}},[user]);
 const retryPayment=async id=>{setError('');try{const result=await api('/orders/'+id+'/pay',{method:'POST'});if(result.payment_url)window.location.assign(result.payment_url)}catch(e){setError(e.message)}};
 if(!user)return <main className="container page"><Empty title="ورود لازم است" text="برای مشاهده سفارش‌ها وارد حساب شوید."/><button className="primary" onClick={onAuth}>ورود</button></main>;
 return <main className="container page feature-page"><div className="page-hero"><span className="eyebrow">ORDER TRACKING</span><h1>سفارش‌ها و رهگیری ارسال</h1><p>آخرین وضعیت سفارش و رویدادهای ثبت‌شده برای ارسال را مشاهده کنید.</p></div>{error&&<p className="error-box">{error}</p>}{rows.map(o=><article className="table-card order-track-card" key={o.id}><div className="dash-card-head"><h3>سفارش #{o.id}</h3><span className="live-pill">{o.status}</span></div><p>{money(o.total)} · پرداخت: {o.payment_status}</p><small>{o.created_at?new Date(o.created_at).toLocaleString('fa-IR'):''}</small>{o.items?.length>0&&<div className="customer-order-lines">{o.items.map((item,i)=><div key={i}><span>{item.name||('قطعه '+item.part_id)} <small>× {item.quantity} · {item.oem||''}</small></span><b>{money(Number(item.unit_price||0)*item.quantity)}</b></div>)}</div>}<p className="panel-note">گیرنده: {o.shipping_name||'—'} · {o.shipping_phone||''} · {o.shipping_city||''} · {o.shipping_address||''}</p><div className="order-timeline">{(tracking[o.id]||[]).map(ev=><div key={ev.id}><span className="timeline-dot"/><b>{ev.title}</b><small>{ev.created_at?new Date(ev.created_at).toLocaleString('fa-IR'):''}</small><p>{ev.description}</p>{ev.carrier&&<small>حامل: {ev.carrier} {ev.tracking_code&&'· کد رهگیری: '+ev.tracking_code}</small>}</div>)}{!(tracking[o.id]||[]).length&&<p className="panel-note">هنوز رویداد رهگیری برای این سفارش ثبت نشده است.</p>}</div><div className="order-customer-actions">{o.payment_status!=='PAID'&&o.status!=='CANCELLED'&&gatewayReady&&<button className="primary" onClick={()=>retryPayment(o.id)}><I.CreditCard/> پرداخت / تلاش مجدد</button>}<button className="table-action" onClick={()=>go('returns')}>درخواست مرجوعی</button></div></article>)}{!rows.length&&<Empty title="سفارشی ثبت نشده" text="پس از ثبت سفارش، وضعیت آن در این صفحه در دسترس قرار می‌گیرد."/>}</main>
}
function WorkshopPage({user,vehicles=[],onAuth=()=>{}}){
 const [profile,setProfile]=useState(null),[workshops,setWorkshops]=useState([]),[garage,setGarage]=useState([]),[jobs,setJobs]=useState([]),[name,setName]=useState(''),[city,setCity]=useState(''),[phone,setPhone]=useState(''),[address,setAddress]=useState(''),[workshopId,setWorkshopId]=useState(''),[vehicleId,setVehicleId]=useState(''),[title,setTitle]=useState(''),[description,setDescription]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const load=async()=>{const [p,w,g,j]=await Promise.all([api('/workshop/profile'),api('/workshops'),api('/garage'),api('/workshop/jobs')]);setProfile(p);setWorkshops(w);setGarage(g);setJobs(j);if(p){setName(p.name||'');setCity(p.city||'');setPhone(p.phone||'');setAddress(p.address||'')}};
 useEffect(()=>{if(user)load().catch(e=>setError(e.message))},[user]);
 const saveProfile=async e=>{e.preventDefault();setBusy(true);setError('');try{await api('/workshop/profile',{method:'POST',body:JSON.stringify({name,city,phone,address})});await load()}catch(e){setError(e.message)}finally{setBusy(false)}};
 const createJob=async e=>{e.preventDefault();setBusy(true);setError('');try{await api('/workshop/jobs',{method:'POST',body:JSON.stringify({workshop_id:Number(workshopId),customer_vehicle_id:Number(vehicleId),title,description})});setTitle('');setDescription('');await load()}catch(e){setError(e.message)}finally{setBusy(false)}};
 const updateJob=async(job,status)=>{try{await api('/workshop/jobs/'+job.id,{method:'PUT',body:JSON.stringify({status,estimated_cost:job.estimated_cost,notes:job.notes||''})});await load()}catch(e){setError(e.message)}};
 if(!user)return <main className="container page"><Empty title="ورود لازم است" text="برای استفاده از پنل تعمیرگاه وارد حساب شوید."/></main>;
 return (
  <main className="container page feature-page">
   <div className="page-hero"><span className="eyebrow">WORKSHOP & FLEET</span><h1>پنل تعمیرگاه و مدیریت خودروها</h1><p>پرونده خودروهای مشتریان، درخواست‌های تعمیر و وضعیت انجام کار را مدیریت کنید.</p></div>
   {error&&<p className="error-box">{error}</p>}
   {!profile&&<form className="table-card feature-form" onSubmit={saveProfile}>
    <h3>ثبت پروفایل تعمیرگاه</h3>
    <label>نام تعمیرگاه<input required value={name} onChange={e=>setName(e.target.value)}/></label>
    <label>شهر<input value={city} onChange={e=>setCity(e.target.value)}/></label>
    <label>تلفن<input value={phone} onChange={e=>setPhone(e.target.value)}/></label>
    <label>نشانی<textarea value={address} onChange={e=>setAddress(e.target.value)}/></label>
    <button className="primary" disabled={busy}>ثبت و ارسال برای احراز</button>
    <p className="panel-note">تا زمان تأیید مدیر، تعمیرگاه در فهرست عمومی مشاهده داده نمی‌شود.</p>
   </form>}
   {profile&&<div className="table-card workshop-profile-card"><h3>{profile.name}</h3><span className="live-pill">{profile.verified?'تأییدشده':'در انتظار احراز'}</span><p>{profile.city} · {profile.phone}</p><small>{profile.address}</small></div>}
   {profile?.verified ? (
    <div className="table-card">
     <h3>پرونده‌های تعمیر ورودی</h3>
     {jobs.map(job=><article className="workshop-job-row" key={job.id}>
      <div><b>{job.title} · {job.vehicle}</b><p>{job.customer_name} · {job.description}</p><small>{job.status}</small></div>
      <select value={job.status} onChange={e=>updateJob(job,e.target.value)}>
       <option value="REQUESTED">درخواست جدید</option><option value="ACCEPTED">پذیرفته شد</option><option value="DIAGNOSIS">در حال عیب‌یابی</option><option value="WAITING_PART">در انتظار قطعه</option><option value="IN_REPAIR">در حال تعمیر</option><option value="READY">آماده تحویل</option><option value="DELIVERED">تحویل شد</option><option value="REJECTED">رد شد</option>
      </select>
     </article>)}
    </div>
   ) : (
    <>
     <form className="table-card feature-form" onSubmit={createJob}>
      <h3>ثبت درخواست تعمیر برای خودروی من</h3>
      <label>تعمیرگاه تأییدشده<select required value={workshopId} onChange={e=>setWorkshopId(e.target.value)}><option value="">انتخاب تعمیرگاه</option>{workshops.map(w=><option key={w.id} value={w.id}>{w.name} · {w.city}</option>)}</select></label>
      <label>خودرو<select required value={vehicleId} onChange={e=>setVehicleId(e.target.value)}><option value="">انتخاب از گاراژ من</option>{garage.map(g=><option key={g.id} value={g.id}>{g.brand} {g.model} · {g.nickname}</option>)}</select></label>
      <label>عنوان مشکل<input required value={title} onChange={e=>setTitle(e.target.value)} placeholder="مثلاً صدای جلوبندی"/></label>
      <label>شرح مشکل<textarea value={description} onChange={e=>setDescription(e.target.value)}/></label>
      <button className="primary" disabled={busy||!workshopId||!vehicleId}>ارسال درخواست تعمیر</button>
     </form>
     <div className="table-card">
      <h3>درخواست‌های تعمیر من</h3>
      {jobs.map(job=><div className="return-row" key={job.id}><b>{job.workshop_name} · {job.vehicle}</b><span>{job.title} · {job.status}</span></div>)}
      {!jobs.length&&<Empty title="درخواستی ثبت نشده" text="برای شروع، تعمیرگاه و خودروی خود را انتخاب کنید."/>}
     </div>
    </>
   )}
  </main>
 );
}
function GaragePage({vehicles=[],user,onAuth=()=>{}}){
 const [rows,setRows]=useState([]),[vehicleId,setVehicleId]=useState(''),[vin,setVin]=useState(''),[nickname,setNickname]=useState(''),[year,setYear]=useState(''),[mileage,setMileage]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const [expanded,setExpanded]=useState(null),[history,setHistory]=useState({}),[compatible,setCompatible]=useState({}),[record,setRecord]=useState({part_id:'',part_name:'',brand:'',supplier_name:'',installed_at:'',mileage_km:'',next_due_km:'',satisfaction:'',notes:''}),[transferLink,setTransferLink]=useState('');
 const load=()=>api('/garage').then(setRows).catch(e=>setError(e.message));
 useEffect(()=>{if(user)load()},[user]);
 useEffect(()=>{const query=window.location.hash.split('?')[1]||'';const token=new URLSearchParams(query).get('transfer');if(!user||!token)return;api('/garage/transfer/accept',{method:'POST',body:JSON.stringify({token})}).then(r=>{setError('');window.history.replaceState(null,'',window.location.pathname+window.location.search+'#/garage');load();alert(r.message)}).catch(e=>{setError(e.message);window.history.replaceState(null,'',window.location.pathname+window.location.search+'#/garage')})},[user]);
 const add=async e=>{e.preventDefault();if(!user){onAuth();return}setBusy(true);setError('');try{await api('/garage',{method:'POST',body:JSON.stringify({vehicle_id:Number(vehicleId),vin,nickname,model_year:year?Number(year):null,mileage_km:Number(mileage||0)})});setVehicleId('');setVin('');setNickname('');setYear('');setMileage('');await load()}catch(e){setError(e.message)}finally{setBusy(false)}};
 const remove=async id=>{if(!confirm('خودرو از گاراژ حذف شود؟ سوابق ثبت‌شده این خودرو نیز حذف می‌شوند.'))return;try{await api('/garage/'+id,{method:'DELETE'});await load()}catch(e){setError(e.message)}};
 const updateMileage=async vehicle=>{const value=prompt('کارکرد فعلی خودرو بر حسب کیلومتر را وارد کنید:',String(vehicle.mileage_km||0));if(value===null)return;try{await api('/garage/'+vehicle.id,{method:'PATCH',body:JSON.stringify({mileage_km:Number(value)})});await load()}catch(e){setError(e.message)}};
 const openDetails=async id=>{if(expanded===id){setExpanded(null);return}setExpanded(id);setTransferLink('');setError('');try{const [h,c]=await Promise.all([api('/garage/'+id+'/history'),api('/garage/'+id+'/compatible-parts')]);setHistory(x=>({...x,[id]:h}));setCompatible(x=>({...x,[id]:c}))}catch(e){setError(e.message)}};
 const submitRecord=async(e,id)=>{e.preventDefault();setError('');try{await api('/garage/'+id+'/history',{method:'POST',body:JSON.stringify({...record,part_id:record.part_id?Number(record.part_id):null,mileage_km:Number(record.mileage_km||0),next_due_km:record.next_due_km?Number(record.next_due_km):null,satisfaction:record.satisfaction?Number(record.satisfaction):null})});setRecord({part_id:'',part_name:'',brand:'',supplier_name:'',installed_at:'',mileage_km:'',next_due_km:'',satisfaction:'',notes:''});setHistory(x=>({...x,[id]:[]}));const h=await api('/garage/'+id+'/history');setHistory(x=>({...x,[id]:h}));await load()}catch(e){setError(e.message)}};
 const share=async id=>{try{const r=await api('/garage/'+id+'/transfer',{method:'POST'});const link=window.location.origin+window.location.pathname+'#/garage?transfer='+encodeURIComponent(r.token);setTransferLink(link);try{await navigator.clipboard.writeText(link)}catch{} }catch(e){setError(e.message)}};
 if(!user)return <main className="container page"><Empty title="ورود لازم است" text="برای ساخت گاراژ شخصی وارد حساب شوید."/></main>;
 return <main className="container page feature-page"><div className="page-hero"><span className="eyebrow">MY GARAGE & VEHICLE HISTORY</span><h1>گاراژ و دفترچه هوشمند خودرو</h1><p>خودرو را یک‌بار ثبت کنید؛ قطعات سازگار، قطعات نصب‌شده، برند، تأمین‌کننده، کارکرد تعویض و رضایت از قطعه را در پرونده اختصاصی همان خودرو نگه دارید. هنگام فروش خودرو می‌توانید کل پرونده را به مالک بعدی منتقل کنید.</p></div>
 <form className="table-card feature-form" onSubmit={add}><h3>افزودن خودرو به گاراژ</h3><label>خودرو از بانک استاتور<select required value={vehicleId} onChange={e=>setVehicleId(e.target.value)}><option value="">انتخاب خودرو</option>{vehicles.map(v=><option key={v.id} value={v.id}>{v.brand} {v.model} {v.trim||''}</option>)}</select></label><div className="feature-form-grid"><label>عنوان دلخواه<input value={nickname} onChange={e=>setNickname(e.target.value)} placeholder="مثلاً خودروی شخصی"/></label><label>سال ساخت<input type="number" value={year} onChange={e=>setYear(e.target.value)} placeholder="۱۴۰۲"/></label><label>کارکرد فعلی (کیلومتر)<input type="number" min="0" value={mileage} onChange={e=>setMileage(e.target.value)}/></label></div><label>شماره VIN (اختیاری)<input value={vin} onChange={e=>setVin(e.target.value.toUpperCase())} maxLength="17" placeholder="۱۷ نویسه"/></label><button className="primary" disabled={busy||!vehicleId}>{busy?'در حال ثبت...':'افزودن به گاراژ'}</button>{error&&<p className="error-box">{error}</p>}</form>
 <div className="garage-grid">{rows.map(x=><article className="table-card garage-card" key={x.id}><span className="garage-icon"><I.CarFront/></span><h3>{x.nickname||x.brand+' '+x.model}</h3><p>{x.brand} {x.model} · {x.year||'سال نامشخص'}</p><small>کارکرد: {new Intl.NumberFormat('fa-IR').format(x.mileage_km)} کیلومتر</small>{x.vin&&<code>VIN: {x.vin}</code>}<div className="garage-actions"><button className="table-action" onClick={()=>updateMileage(x)}><I.Gauge/> به‌روزرسانی کارکرد</button><button className="primary small" onClick={()=>openDetails(x.id)}>{expanded===x.id?'بستن پرونده':'پرونده و قطعات سازگار'}</button><button className="table-action" onClick={()=>share(x.id)}><I.Share2/> انتقال سوابق به خریدار</button><button className="table-action danger" onClick={()=>remove(x.id)}>حذف از گاراژ</button></div>
 {expanded===x.id&&<div className="vehicle-dossier"><section><div className="dash-card-head"><h3>قطعات سازگار با {x.brand} {x.model}</h3><I.BadgeCheck/></div><p className="panel-note">فقط قطعاتی در دسترس قرار می‌گیرند که سازگاری آن‌ها در بانک استاتور تأیید شده باشد.</p>{(compatible[x.id]||[]).length?(compatible[x.id]||[]).map(p=><button type="button" className="garage-compatible-row" key={p.id} onClick={()=>setRecord(r=>({...r,part_id:String(p.id),part_name:p.name,brand:p.brand||''}))}><span><b>{p.name}</b><small>{p.brand} · OEM: {p.oem} · {p.category}</small></span><I.PlusCircle/></button>):<p className="panel-note">فعلاً قطعه سازگارِ تأییدشده‌ای در بانک برای این خودرو ثبت نشده است.</p>}</section>
 <section><div className="dash-card-head"><h3>دفترچه قطعات نصب‌شده</h3><I.ClipboardList/></div>{(history[x.id]||[]).map(h=><div className="garage-history-row" key={h.id}><div><b>{h.part_name}</b><small>{h.brand||'برند ثبت نشده'} {h.supplier_name?' · '+h.supplier_name:''}</small><small>تعویض: {h.installed_at?new Date(h.installed_at).toLocaleDateString('fa-IR'):'ثبت نشده'} · کیلومتر: {new Intl.NumberFormat('fa-IR').format(h.mileage_km)}</small>{h.next_due_km&&<small className={x.mileage_km>=h.next_due_km?'garage-due-now':'garage-due-later'}>{x.mileage_km>=h.next_due_km?'موعد تهیه و تعویض مجدد این قطعه رسیده است': 'تا موعد تعویض بعدی: '+new Intl.NumberFormat('fa-IR').format(h.next_due_km-x.mileage_km)+' کیلومتر'} · هدف: {new Intl.NumberFormat('fa-IR').format(h.next_due_km)}</small>}{h.satisfaction&&<small>رضایت مالک قبلی: {h.satisfaction} از ۵</small>}{h.notes&&<p>{h.notes}</p>}</div><button className="table-action danger" onClick={async()=>{await api('/garage/'+x.id+'/history/'+h.id,{method:'DELETE'});setHistory(z=>({...z,[x.id]:z[x.id].filter(a=>a.id!==h.id)}))}}>حذف</button></div>)}{!(history[x.id]||[]).length&&<p className="panel-note">هنوز سابقه‌ای برای قطعات این خودرو ثبت نشده است.</p>}</section>
 <form className="garage-record-form" onSubmit={e=>submitRecord(e,x.id)}><h4>ثبت قطعه نصب‌شده یا تعویض‌شده</h4><div className="feature-form-grid"><label>نام قطعه<input required value={record.part_name} onChange={e=>setRecord(r=>({...r,part_name:e.target.value,part_id:''}))} placeholder="مثلاً لنت ترمز جلو"/></label><label>برند قطعه<input value={record.brand} onChange={e=>setRecord(r=>({...r,brand:e.target.value}))} placeholder="برند سازنده"/></label><label>تأمین‌کننده / فروشنده<input value={record.supplier_name} onChange={e=>setRecord(r=>({...r,supplier_name:e.target.value}))} placeholder="نام فروشنده"/></label><label>تاریخ نصب<input type="date" value={record.installed_at} onChange={e=>setRecord(r=>({...r,installed_at:e.target.value}))}/></label><label>کیلومتر هنگام نصب<input required type="number" min="0" value={record.mileage_km} onChange={e=>setRecord(r=>({...r,mileage_km:e.target.value}))}/></label><label>کیلومتر پیشنهادی تعویض بعدی<input type="number" min="0" value={record.next_due_km} onChange={e=>setRecord(r=>({...r,next_due_km:e.target.value}))}/></label><label>رضایت از قطعه<select value={record.satisfaction} onChange={e=>setRecord(r=>({...r,satisfaction:e.target.value}))}><option value="">ثبت نشده</option><option value="5">عالی · ۵</option><option value="4">خوب · ۴</option><option value="3">متوسط · ۳</option><option value="2">ضعیف · ۲</option><option value="1">خیلی ضعیف · ۱</option></select></label></div><label>یادداشت تعمیر یا نتیجه استفاده<textarea rows="2" value={record.notes} onChange={e=>setRecord(r=>({...r,notes:e.target.value}))} placeholder="علت تعویض، کیفیت قطعه، ایراد مشاهده‌شده و..."/></label><button className="primary small" type="submit">ثبت در دفترچه خودرو</button></form>
 {transferLink&&<div className="garage-transfer-link"><b>پیوند انتقال آماده شد (اعتبار ۷ روز)</b><p>این پیوند را فقط در اختیار خریدار خودرو قرار دهید. با پذیرش آن، خودرو و تمام سوابق به حساب او منتقل می‌شود.</p><input readOnly value={transferLink} onFocus={e=>e.target.select()}/><button className="table-action" onClick={()=>navigator.clipboard?.writeText(transferLink)}>کپی پیوند</button></div>}</div>}</article>)}</div>
 {!rows.length&&<Empty title="گاراژ شما خالی است" text="اولین خودرو را از فرم بالا اضافه کنید."/>}{error&&<p className="error-box">{error}</p>}</main>
}
function VinLookupPage({user,onAuth=()=>{}}){
 const [vin,setVin]=useState(''),[brand,setBrand]=useState(''),[model,setModel]=useState(''),[year,setYear]=useState(''),[result,setResult]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const submit=async e=>{e.preventDefault();if(!user){onAuth();return}setBusy(true);setError('');setResult(null);try{setResult(await api('/vin/lookup',{method:'POST',body:JSON.stringify({vin,brand_hint:brand,model_hint:model,model_year:year?Number(year):null})}))}catch(e){setError(e.message)}finally{setBusy(false)}};
 return <main className="container page feature-page"><div className="page-hero"><span className="eyebrow">VIN VEHICLE LOOKUP</span><h1>شناسایی خودرو با VIN</h1><p>شماره شناسایی ۱۷ نویسه‌ای خودرو را وارد کنید. برای خودروهای ایرانی که رمزگشایی خودکارشان هنوز تأیید نشده، درخواست تطبیق ثبت می‌شود.</p></div><form className="table-card feature-form" onSubmit={submit}><label>شماره VIN<input required minLength="17" maxLength="17" value={vin} onChange={e=>setVin(e.target.value.toUpperCase())} placeholder="VIN 17-character"/></label><div className="feature-form-grid"><label>برند (در صورت اطلاع)<input value={brand} onChange={e=>setBrand(e.target.value)} placeholder="مثلاً ایران‌خودرو"/></label><label>مدل (در صورت اطلاع)<input value={model} onChange={e=>setModel(e.target.value)} placeholder="مثلاً دنا پلاس"/></label><label>سال ساخت<input type="number" value={year} onChange={e=>setYear(e.target.value)}/></label></div><button className="primary" disabled={busy||vin.length!==17}>{busy?'در حال بررسی...':'بررسی VIN'}</button>{error&&<p className="error-box">{error}</p>}{result&&<div className="feature-result"><b>درخواست #{result.request_id} ثبت شد</b><p>{result.message}</p><small>وضعیت: در انتظار تطبیق اطلاعات</small></div>}</form><div className="panel-note">پوشش رمزگشایی VIN برای همه سازندگان ایرانی هنوز کامل نیست؛ سامانه در موارد نامطمئن مدل خودرو را حدس نمی‌زند.</div></main>
}
function ReturnsPage({user,onAuth=()=>{}}){
 const [orders,setOrders]=useState([]),[rows,setRows]=useState([]),[orderId,setOrderId]=useState(''),[reason,setReason]=useState('DAMAGED'),[quantity,setQuantity]=useState(1),[description,setDescription]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const load=async()=>{const [o,r]=await Promise.all([api('/orders/mine'),api('/returns/mine')]);setOrders(o);setRows(r)};
 useEffect(()=>{if(user)load().catch(e=>setError(e.message))},[user]);
 const submit=async e=>{e.preventDefault();if(!orders.length){setError('برای ثبت درخواست مرجوعی ابتدا باید سفارش ثبت کنید.');return}if(!orderId||!orders.some(o=>String(o.id)===String(orderId))){setError('لطفاً یکی از سفارش‌های خود را انتخاب کنید.');return}setBusy(true);setError('');try{await api('/orders/'+orderId+'/returns',{method:'POST',body:JSON.stringify({reason,quantity:Number(quantity),description})});setDescription('');await load()}catch(e){setError(e.message)}finally{setBusy(false)}};
 if(!user)return <main className="container page"><Empty title="ورود لازم است" text="برای ثبت مرجوعی وارد حساب شوید."/></main>;
 return <main className="container page feature-page"><div className="page-hero"><span className="eyebrow">RETURNS CENTER</span><h1>درخواست مرجوعی</h1><p>درخواست مرجوعی سفارش خود را ثبت و وضعیت بررسی آن را پیگیری کنید.</p></div>{orders.length>0?<form className="table-card feature-form" onSubmit={submit}><label>سفارش<select required value={orderId} onChange={e=>setOrderId(e.target.value)}><option value="">انتخاب سفارش</option>{orders.map(o=><option key={o.id} value={o.id}>#{o.id} · {money(o.total)} · {o.status}</option>)}</select></label><label>دلیل مرجوعی<select value={reason} onChange={e=>setReason(e.target.value)}><option value="DAMAGED">کالا آسیب‌دیده</option><option value="WRONG_ITEM">کالای اشتباه</option><option value="NOT_COMPATIBLE">عدم سازگاری</option><option value="MISSING_PARTS">کسری اقلام</option><option value="OTHER">سایر</option></select></label><label>تعداد<input type="number" min="1" value={quantity} onChange={e=>setQuantity(e.target.value)}/></label><label>توضیحات<textarea value={description} onChange={e=>setDescription(e.target.value)}/></label><button className="primary" disabled={busy||!orderId}>{busy?'در حال ثبت...':'ثبت درخواست مرجوعی'}</button>{error&&<p className="error-box">{error}</p>}</form>:<div className="table-card"><Empty title="هنوز سفارشی ندارید" text="برای ثبت درخواست مرجوعی، ابتدا باید یک سفارش در حساب خود ثبت کنید."/></div>}{error&&orders.length===0&&<p className="error-box">{error}</p>}<div className="table-card"><h3>سوابق درخواست‌ها</h3>{rows.map(x=><div className="return-row" key={x.id}><b>درخواست #{x.id} · سفارش #{x.order_id}</b><span>{x.reason} · {x.status}</span><small>{x.description}</small></div>)}{!rows.length&&<Empty title="درخواستی ثبت نشده" text="درخواست‌های مرجوعی شما اینجا در دسترس قرار می‌گیرد."/>}</div></main>
}
function WarrantyVerifyPage(){
 const [code,setCode]=useState(''),[result,setResult]=useState(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const verify=async e=>{e.preventDefault();setBusy(true);setError('');setResult(null);try{setResult(await api('/warranties/verify/'+encodeURIComponent(code)))}catch(e){setError(e.message)}finally{setBusy(false)}};
 return <main className="container page feature-page"><div className="page-hero"><span className="eyebrow">AUTHENTICITY & WARRANTY</span><h1>بررسی اصالت و ضمانت قطعه</h1><p>کد اعتبارسنجی درج‌شده روی کارت ضمانت یا بسته‌بندی را وارد کنید.</p></div><form className="table-card feature-form" onSubmit={verify}><label>کد ضمانت<input required value={code} onChange={e=>setCode(e.target.value)} placeholder="کد اعتبارسنجی"/></label><button className="primary" disabled={busy||!code.trim()}>{busy?'در حال بررسی...':'بررسی کد'}</button>{error&&<p className="error-box">{error}</p>}{result&&<div className="feature-result"><b>{result.valid?'گواهی فعال و معتبر':'گواهی معتبر نیست یا منقضی شده'}</b><p>{result.part_name} · کد OEM: {result.oem}</p><p>تأمین‌کننده: {result.supplier_name}</p><p>شماره سریال: {result.serial_number}</p><small>انقضا: {result.expires_at||'بدون تاریخ انقضا'}</small></div>}</form><p className="panel-note">اعتبار گواهی فقط نشان می‌دهد این کد در سامانه ثبت شده است؛ اصالت فیزیکی قطعه بدون بررسی زنجیره تأمین و بسته‌بندی قابل تضمین نیست.</p></main>
}

function MissingPartRequestModal({user,close}){
 const [form,setForm]=useState({part_name:'',oem:'',vehicle:'',contact:user?.full_name||'',phone:user?.phone||'',quantity:'1',note:'',website:''});
 const [photo,setPhoto]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[result,setResult]=useState(null);
 const change=(key,value)=>setForm(x=>({...x,[key]:value}));
 const submit=async e=>{e.preventDefault();if(busy)return;setBusy(true);setError('');try{const body=new FormData();Object.entries(form).forEach(([k,v])=>body.append(k,v));if(photo)body.append('photo',photo);const data=await api('/market/missing',{method:'POST',body});if(!data?.ok||!data?.tracking_code)throw new Error('کد رهگیری از سرور دریافت نشد.');setResult(data)}catch(e){setError(e.message||'ثبت درخواست انجام نشد.')}finally{setBusy(false)}};
 return <Modal close={close}><div className="ux-modal-shell missing-request-modal" dir="rtl">
  <div className="ux-modal-head"><div><span className="eyebrow">MISSING PART REQUEST</span><h2>درخواست تأمین قطعه</h2><p>مشخصات قطعه را وارد کنید تا کارشناسان استاتور پیگیری کنند.</p></div><button type="button" className="ux-modal-close" onClick={close}><I.X/></button></div>
  {result?<div className="missing-request-success"><I.CheckCircle2/><h3>درخواست شما ثبت شد</h3><p>{result.message}</p><div className="tracking-code">{result.tracking_code}</div><button type="button" className="secondary" onClick={()=>navigator.clipboard?.writeText(result.tracking_code)}>کپی کد رهگیری</button><p className="panel-note">{user?'در بخش درخواست قطعات نایاب حساب کاربری‌تان نیز قابل مشاهده است.':'کد رهگیری را برای پیگیری نزد خود نگه دارید.'}</p>{!user&&<button type="button" className="secondary" onClick={()=>{close();window.location.hash='#/missing-requests'}}>پیگیری با کد رهگیری</button>}<button className="primary" onClick={close}>متوجه شدم</button></div>
  :<form className="missing-request-form" onSubmit={submit}>
   <label>نام قطعه *<input required minLength="2" maxLength="180" value={form.part_name} onChange={e=>change('part_name',e.target.value)} placeholder="مثلاً چراغ جلو پژو ۲۰۷"/></label>
   <div className="missing-form-grid"><label>کد فنی یا OEM<input maxLength="80" value={form.oem} onChange={e=>change('oem',e.target.value)}/></label><label>خودرو، مدل و سال<input maxLength="160" value={form.vehicle} onChange={e=>change('vehicle',e.target.value)} placeholder="مثلاً دنا پلاس ۱۴۰۲"/></label></div>
   <div className="missing-form-grid"><label>تعداد موردنیاز<input type="number" min="1" max="999" value={form.quantity} onChange={e=>change('quantity',e.target.value)}/></label><label>نام و نام خانوادگی *<input required minLength="2" maxLength="120" value={form.contact} onChange={e=>change('contact',e.target.value)}/></label></div>
   <label>شماره تماس *<input required minLength="8" maxLength="24" value={form.phone} onChange={e=>change('phone',e.target.value)} placeholder="شماره‌ای که پاسخ‌گو هستید"/></label>
   <label>تصویر قطعه (اختیاری)<input type="file" accept="image/jpeg,image/png,image/webp" onChange={e=>setPhoto(e.target.files?.[0]||null)}/><small>حداکثر ۵ مگابایت؛ JPG، PNG یا WEBP</small></label>
   <label>توضیحات تکمیلی<textarea rows="3" maxLength="2000" value={form.note} onChange={e=>change('note',e.target.value)} placeholder="برند، سمت قطعه یا مشخصات دیگری که می‌دانید..."/></label>
   <label className="missing-part-honeypot">وب‌سایت<input tabIndex="-1" autoComplete="off" value={form.website} onChange={e=>change('website',e.target.value)}/></label>
   {error&&<p className="error-box">{error}</p>}<button className="primary" disabled={busy}>{busy?'در حال ثبت درخواست...':'ثبت درخواست و دریافت کد رهگیری'} <I.ArrowLeft/></button>
  </form>}
 </div></Modal>
}
function missingStatus(status){return ({NEW:'ثبت‌شده و در انتظار بررسی',SEARCHING:'در حال جست‌وجوی تأمین‌کننده',QUOTED:'پیشنهاد تأمین ثبت شده',AVAILABLE:'قابل تأمین',FULFILLED:'تأمین‌شده',UNAVAILABLE:'فعلاً غیرقابل تأمین'})[status]||status}
function MissingRequestCard({row}){return <article className="table-card missing-request-card"><div className="dash-card-head"><div><b>{row.part_name}</b><small>{row.tracking_code}</small></div><span className="live-pill">{missingStatus(row.status)}</span></div><p>{row.vehicle||'خودرو مشخص نشده'} · تعداد {row.quantity||1}</p>{row.oem&&<p>کد OEM: {row.oem}</p>}{row.image_url&&<a href={row.image_url} target="_blank" rel="noreferrer">مشاهده تصویر ارسالی</a>}{row.note&&<p>{row.note}</p>}{row.quoted_price!=null&&<p>قیمت پیشنهادی: {money(row.quoted_price)}</p>}{row.response_note&&<div className="feature-result"><b>پاسخ کارشناس</b><p>{row.response_note}</p></div>}</article>}
function MyMissingPartRequests({user,onAuth}){
 const [rows,setRows]=useState([]),[code,setCode]=useState(''),[tracked,setTracked]=useState(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const load=()=>api('/market/missing/mine').then(data=>{setRows(Array.isArray(data)?data:[]);setError('')}).catch(e=>{setRows([]);setError(e?.message||'بارگذاری درخواست‌ها انجام نشد؛ دوباره تلاش کنید.')});
 useEffect(()=>{if(user)load()},[user]);
 const track=async e=>{e.preventDefault();setBusy(true);setError('');setTracked(null);try{setTracked(await api('/market/missing/track/'+encodeURIComponent(code.trim().toUpperCase())))}catch(e){setError(e.message)}finally{setBusy(false)}};
 if(!user)return <main className="container page feature-page"><div className="page-hero"><h1>درخواست‌های قطعات نایاب</h1><p>برای مشاهده درخواست‌های متصل به حساب وارد شوید؛ مهمان‌ها با کد رهگیری می‌توانند پیگیری کنند.</p><button className="primary" onClick={onAuth}>ورود به حساب</button></div><form className="table-card feature-form" onSubmit={track}><label>کد رهگیری<input required value={code} onChange={e=>setCode(e.target.value)}/></label><button className="primary" disabled={busy}>{busy?'در حال بررسی...':'پیگیری درخواست'}</button>{error&&<p className="error-box">{error}</p>}{tracked&&<MissingRequestCard row={tracked}/>}</form></main>;
 return <main className="container page feature-page"><div className="page-hero"><h1>درخواست‌های قطعات نایاب من</h1><p>درخواست‌های ثبت‌شده و آخرین پاسخ کارشناسان را پیگیری کنید.</p></div>{error&&<p className="error-box">{error}</p>}<div className="missing-request-list">{rows.map(row=><MissingRequestCard key={row.id} row={row}/>)}{!rows.length&&<Empty title="هنوز درخواست قطعه‌ای ثبت نکرده‌اید" text="از صفحه اصلی روی درخواست قطعه بزنید و مشخصات موردنیاز را ارسال کنید."/>}</div><form className="table-card feature-form" onSubmit={track}><h3>پیگیری با کد رهگیری</h3><label>کد رهگیری<input required value={code} onChange={e=>setCode(e.target.value)}/></label><button className="primary" disabled={busy}>{busy?'در حال بررسی...':'پیگیری'}</button>{tracked&&<MissingRequestCard row={tracked}/ >}{error&&<p className="error-box">{error}</p>}</form></main>
}
function MissingRequestsAdmin({rows=[],onChanged=()=>{}}){
 const [drafts,setDrafts]=useState({}),[busy,setBusy]=useState(null),[error,setError]=useState('');
 const save=async row=>{setBusy(row.id);setError('');try{const d=drafts[row.id]||{};await api('/market/admin/missing/'+row.id,{method:'PATCH',body:JSON.stringify({status:d.status||row.status,admin_note:d.admin_note??row.admin_note??'',response_note:d.response_note??row.response_note??'',assigned_to:d.assigned_to??row.assigned_to??'',quoted_price:d.quoted_price??row.quoted_price??''})});await onChanged()}catch(e){setError(e.message)}finally{setBusy(null)}};
 return <div className="missing-admin-list"><div className="table-card"><div className="dash-card-head"><h3>رسیدگی به درخواست قطعات نایاب</h3><span className="live-pill">{rows.length} درخواست</span></div><p className="panel-note">وضعیت و پاسخ قابل مشاهده برای مشتری را ثبت کنید. یادداشت داخلی فقط در پنل مدیریت نگهداری می‌شود.</p></div>{error&&<p className="error-box">{error}</p>}{rows.map(row=>{const d=drafts[row.id]||{};return <article className="table-card missing-admin-card" key={row.id}><div className="dash-card-head"><div><b>{row.part_name}</b><small>{row.tracking_code} · {row.created_at?new Date(row.created_at).toLocaleString('fa-IR'):'—'}</small></div><span className="live-pill">{missingStatus(row.status)}</span></div><p>{row.contact} · {row.phone} · تعداد {row.quantity}</p><p>{row.vehicle||'خودرو مشخص نشده'} {row.oem?'· OEM: '+row.oem:''}</p>{row.note&&<p>{row.note}</p>}{row.image_url&&<a href={row.image_url} target="_blank" rel="noreferrer">مشاهده تصویر مشتری</a>}<label>وضعیت<select value={d.status||row.status} onChange={e=>setDrafts(x=>({...x,[row.id]:{...x[row.id],status:e.target.value}}))}>{[['NEW','جدید'],['SEARCHING','در حال جست‌وجو'],['QUOTED','پیشنهاد ارسال شد'],['AVAILABLE','قابل تأمین'],['FULFILLED','تأمین شد'],['UNAVAILABLE','غیرقابل تأمین']].map(([v,t])=><option key={v} value={v}>{t}</option>)}</select></label><label>کارشناس مسئول<input value={d.assigned_to??row.assigned_to??''} onChange={e=>setDrafts(x=>({...x,[row.id]:{...x[row.id],assigned_to:e.target.value}}))} placeholder="نام کارشناس"/></label><label>قیمت پیشنهادی (تومان)<input type="number" min="0" value={d.quoted_price??row.quoted_price??''} onChange={e=>setDrafts(x=>({...x,[row.id]:{...x[row.id],quoted_price:e.target.value}}))}/></label><label>پاسخ قابل مشاهده برای مشتری<textarea rows="2" value={d.response_note??row.response_note??''} onChange={e=>setDrafts(x=>({...x,[row.id]:{...x[row.id],response_note:e.target.value}}))}/></label><label>یادداشت داخلی مدیر<textarea rows="2" value={d.admin_note??row.admin_note??''} onChange={e=>setDrafts(x=>({...x,[row.id]:{...x[row.id],admin_note:e.target.value}}))}/></label><button className="primary" disabled={busy===row.id} onClick={()=>save(row)}>{busy===row.id?'در حال ذخیره...':'ذخیره رسیدگی'}</button></article>})}{!rows.length&&<Empty title="درخواستی ثبت نشده" text="درخواست‌های جدید مشتریان اینجا نمایش داده می‌شود."/>}</div>
}

function PersonalUserProfile({user,go,onUserUpdate=()=>{},logout}){
 const [draft,setDraft]=useState({full_name:user?.full_name||'',email:user?.email||'',company_name:user?.company_name||'',city:user?.city||'',address:user?.address||'',postal_code:user?.postal_code||'',notes:user?.notes||''});
 const [saving,setSaving]=useState(false),[error,setError]=useState(''),[success,setSuccess]=useState('');
 useEffect(()=>{setDraft({full_name:user?.full_name||'',email:user?.email||'',company_name:user?.company_name||'',city:user?.city||'',address:user?.address||'',postal_code:user?.postal_code||'',notes:user?.notes||''});setError('');setSuccess('')},[user]);
 if(!user)return <main className="container page"><Empty title="ورود لازم است" text="برای مشاهده پروفایل شخصی وارد حساب شوید."/></main>;
 const role=roleMeta[user.role]||roleMeta.CUSTOMER;
 const title=user.role==='CUSTOMER'?'حساب کاربری شخصی '+user.full_name:'پروفایل کاربری '+user.full_name+' به عنوان '+role.label;
 const roleHome=user.role==='CUSTOMER'?'dashboard':user.role==='SHOPKEEPER'?'shopkeeper:overview':['SUPPLIER','SUPPLIER_ADMIN'].includes(user.role)?'supplier:overview':user.role==='STAFF'?'staff:overview':user.role==='DEVELOPER'?'developer:overview':'admin:overview';
 const setField=(key,value)=>setDraft(current=>({...current,[key]:value}));
 const save=async()=>{setSaving(true);setError('');setSuccess('');try{const updated=await api('/auth/me',{method:'PUT',body:JSON.stringify(draft)});onUserUpdate(updated);setDraft({full_name:updated.full_name||'',email:updated.email||'',company_name:updated.company_name||'',city:updated.city||'',address:updated.address||'',postal_code:updated.postal_code||'',notes:updated.notes||''});setSuccess('اطلاعات پروفایل با موفقیت ذخیره شد.')}catch(e){setError(e.message||'ذخیره اطلاعات انجام نشد.')}finally{setSaving(false)}};
 const editable=[['full_name','نام و نام خانوادگی','text'],['email','ایمیل','email'],['company_name','نام شرکت','text'],['city','شهر','text'],['address','نشانی','textarea'],['postal_code','کد پستی','text'],['notes','توضیحات حساب','textarea']];
 const readonly=[['شماره موبایل / شناسه ورود',user.phone],['نقش حساب',role.label],['وضعیت حساب',user.account_status||(user.is_active?'فعال':'غیرفعال')],['تاریخ ایجاد حساب',user.created_at?new Date(user.created_at).toLocaleDateString('fa-IR'):null]];

 return <main className="container page dashboard personal-user-profile" dir="rtl">
  <div className="dash-hero"><div className="profile"><div className={'profile-avatar '+role.color}><role.icon size={30}/></div><div><span className="eyebrow">PERSONAL ACCOUNT</span><h1>{title}</h1><p>اطلاعات شخصی و تماس شما؛ مستقل از پنل‌ها و دسترسی‌های نقش سازمانی.</p></div></div><div className={"dash-hero-actions"+(logout?" native-account-actions":"")}><button type="button" className="secondary" onClick={()=>go(roleHome)} aria-label="ورود به پنل" title="ورود به پنل"><I.LayoutDashboard/></button>{logout&&<button type="button" className="danger native-full-logout" onClick={logout}><I.LogOut/>خروج کامل از حساب</button>}</div></div>
  <section className="dash-card profile-edit-card"><div className="dash-card-head"><div><h3>اطلاعات شخصی و راه‌های ارتباطی</h3><p className="panel-note">اطلاعات زیر را ویرایش کنید و در پایان ذخیره بزنید.</p></div><I.UserRound/></div>
   <div className="profile-edit-grid">{editable.map(([key,label,type])=><label className={type==='textarea'?'profile-edit-wide':''} key={key}>{label}{type==='textarea'?<textarea rows={key==='address'?3:2} value={draft[key]} onChange={e=>setField(key,e.target.value)} maxLength={2000}/>:<input type={type} value={draft[key]} onChange={e=>setField(key,e.target.value)} maxLength={key==='full_name'?120:key==='email'?254:key==='company_name'?180:key==='city'?100:20}/>}</label>)}</div>
   <div className="profile-edit-actions">{error&&<p className="profile-edit-error" role="alert">{error}</p>}{success&&<p className="profile-edit-success" role="status">{success}</p>}<button type="button" className="primary" onClick={save} disabled={saving}>{saving?'در حال ذخیره...':'ذخیره تغییرات'} <I.Save size={16}/></button></div></section>
  <section className="dash-card"><div className="dash-card-head"><h3>اطلاعات حساب و دسترسی</h3><I.ShieldCheck/></div><div className="profile-readonly-grid">{readonly.map(([label,value])=><div className="table-card" key={label}><small>{label}</small><b>{value===null||value===undefined||value===''?'ثبت نشده':String(value)}</b></div>)}</div><p className="panel-note">شماره موبایل / شناسه ورود، نقش و وضعیت دسترسی از این صفحه قابل تغییر نیستند. رمز عبور نیز نمایش داده نمی‌شود.</p></section>
 </main>;
}

function FinanceAdminWorkspace(){
 const [report,setReport]=useState(null),[loading,setLoading]=useState(true),[error,setError]=useState('');
 const load=async()=>{setLoading(true);setError('');try{const result=await api('/admin/finance/overview');setReport(result)}catch(e){setError(e.message||'دریافت اطلاعات مالی ناموفق بود')}finally{setLoading(false)}};
 useEffect(()=>{load()},[]);
 const fmt=value=>new Intl.NumberFormat('fa-IR',{maximumFractionDigits:0}).format(Number(value)||0);
 const total=(rows,key)=>rows.reduce((sum,row)=>sum+(Number(row[key])||0),0);
 const paymentCount=total(report?.payment_summary||[],'count');
 const ledgerCount=total(report?.ledger_summary||[],'count');
 const payoutCount=total(report?.payout_summary||[],'count');
 const capabilities=report?.capabilities||{};
 return <div className="finance-admin" dir="rtl">
  <div className="finance-admin-heading"><div><span className="eyebrow">STATOUR FINANCIAL NETWORK</span><h3>مرکز مدیریت مالی</h3><p>نمای یکپارچه پرداخت‌ها، دفتر مالی بازارگاه، کارمزد و تسویه شرکا</p></div><button type="button" className="table-action" onClick={load}>به‌روزرسانی</button></div>
  {error&&<div className="panel-warning">{error}</div>}
  {loading?<div className="panel-loading">در حال دریافت اطلاعات مالی…</div>:report&&<>
   <div className="finance-admin-notice"><b>وضعیت زیرساخت:</b> این نسخه اطلاعات موجود پرداخت و دفتر مالی بازارگاه را تجمیع می‌کند. دفتر کل دوبل و تسویه خودکار چندطرفه هنوز فعال نیستند؛ بنابراین این صفحه دستور پرداخت یا انتقال وجه صادر نمی‌کند.</div>
   <div className="finance-admin-kpis">
    <article><small>تعداد سفارش‌ها</small><strong>{fmt(report.orders_total)}</strong><span>تمام سفارش‌های ثبت‌شده</span></article>
    <article><small>تراکنش‌های پرداخت</small><strong>{fmt(paymentCount)}</strong><span>تمام وضعیت‌های ثبت‌شده</span></article>
    <article><small>ردیف‌های دفتر بازارگاه</small><strong>{fmt(ledgerCount)}</strong><span>فروش، کارمزد و خالص فروشنده</span></article>
    <article><small>سوابق تسویه</small><strong>{fmt(payoutCount)}</strong><span>درخواست‌ها و نتایج ثبت‌شده</span></article>
   </div>
   <div className="finance-admin-grid">
    <section className="finance-admin-panel"><h4>وضعیت پرداخت‌ها</h4>{report.payment_summary?.length?report.payment_summary.map(x=><div className="finance-admin-row" key={x.status}><span>{x.status}</span><b>{fmt(x.count)} مورد · {fmt(x.amount)}</b></div>):<p>هنوز تراکنش پرداختی ثبت نشده است.</p>}</section>
    <section className="finance-admin-panel"><h4>وضعیت دفتر مالی بازارگاه</h4>{report.ledger_summary?.length?report.ledger_summary.map(x=><div className="finance-admin-row" key={x.status}><span>{x.status}</span><b>{fmt(x.count)} ردیف · کارمزد {fmt(x.commission)}</b></div>):<p>هنوز ردیف دفتر مالی بازارگاه ثبت نشده است.</p>}</section>
    <section className="finance-admin-panel"><h4>وضعیت تسویه‌ها</h4>{report.payout_summary?.length?report.payout_summary.map(x=><div className="finance-admin-row" key={x.status}><span>{x.status}</span><b>{fmt(x.count)} مورد · {fmt(x.amount)}</b></div>):<p>هنوز سابقه تسویه‌ای ثبت نشده است.</p>}</section>
    <section className="finance-admin-panel"><h4>قابلیت‌های هسته مالی</h4>{[['دفتر کل دوبل',capabilities.double_entry_ledger],['تسویه خودکار چندطرفه',capabilities.automated_multi_party_payout],['تسهیم وجه درگاه',capabilities.gateway_split_settlement],['موتور قرارداد کارمزد',capabilities.commission_contract_engine]].map(([label,enabled])=><div className="finance-admin-row" key={label}><span>{label}</span><b className={enabled?'finance-ready':'finance-pending'}>{enabled?'فعال':'در برنامه پیاده‌سازی'}</b></div>)}</section>
   </div>
   <section className="finance-admin-panel"><h4>آخرین تراکنش‌های پرداخت</h4><div className="finance-admin-table-wrap"><table><thead><tr><th>شناسه</th><th>سفارش</th><th>درگاه</th><th>مبلغ ثبت‌شده</th><th>وضعیت</th><th>شناسه مرجع</th><th>تاریخ</th></tr></thead><tbody>{(report.payments||[]).map(x=><tr key={x.id}><td>{x.id}</td><td>{x.order_id}</td><td>{x.gateway}</td><td>{fmt(x.amount)}</td><td>{x.status}</td><td>{x.ref_id||'—'}</td><td>{x.created_at?new Date(x.created_at).toLocaleString('fa-IR'):'—'}</td></tr>)}</tbody></table></div></section>
   <section className="finance-admin-panel"><h4>آخرین ردیف‌های دفتر بازارگاه</h4><div className="finance-admin-table-wrap"><table><thead><tr><th>شناسه</th><th>فروشگاه</th><th>سفارش</th><th>مبلغ ناخالص</th><th>کارمزد</th><th>خالص فروشنده</th><th>وضعیت</th></tr></thead><tbody>{(report.ledger||[]).map(x=><tr key={x.id}><td>{x.id}</td><td>{x.store_id}</td><td>{x.order_id||'—'}</td><td>{fmt(x.gross)}</td><td>{fmt(x.commission)}</td><td>{fmt(x.net)}</td><td>{x.status}</td></tr>)}</tbody></table></div></section>
   <section className="finance-admin-panel"><h4>شرکای بازارگاه و نرخ فعلی کارمزد</h4><div className="finance-admin-table-wrap"><table><thead><tr><th>شناسه فروشگاه</th><th>نام فروشگاه</th><th>وضعیت</th><th>طرح</th><th>کارمزد فعلی</th><th>حساب مقصد</th></tr></thead><tbody>{(report.partners||[]).map(x=><tr key={x.store_id}><td>{x.store_id}</td><td>{x.name}</td><td>{x.status}</td><td>{x.plan_code}</td><td>{fmt(x.commission_rate)}٪</td><td>{x.payout_iban_masked||'ثبت نشده'}</td></tr>)}</tbody></table></div></section>
  </>}
 </div>
}

function AdminAnalyticsDashboard({data}){
 const n=value=>new Intl.NumberFormat('fa-IR').format(Number(value)||0);
 const money=value=>n(value)+' تومان';
 const users=data?.users||{},stores=data?.stores||{},orders=data?.orders||{},sales=data?.sales||{},traffic=data?.traffic||{};
 const daily=data?.daily||[],maxViews=Math.max(1,...daily.map(x=>Number(x.views)||0)),maxOrders=Math.max(1,...daily.map(x=>Number(x.orders)||0));
 const metrics=[['کل مغازه‌داران',users.shopkeepers,'حساب‌های دارای نقش مغازه‌دار',I.Store],['مغازه‌های تأییدشده',stores.active,'فروشگاه‌های فعال در بازار',I.ShoppingBag],['در انتظار تأیید',stores.pending,'درخواست‌های افتتاح فروشگاه',I.Clock3],['کل سفارش‌ها',orders.total,'تمام سفارش‌های ثبت‌شده',I.ClipboardList],['سفارش‌های در جریان',orders.in_progress,'در انتظار پردازش یا ارسال',I.Truck],['سفارش‌های نهایی',orders.final,'تحویل‌شده یا تکمیل‌شده',I.BadgeCheck],['مجموع فروش پرداخت‌شده',money(sales.paid_total),'بر اساس وضعیت پرداخت ثبت‌شده',I.Banknote],['فروش ۳۰ روز اخیر',money(sales.paid_last_30_days),'مجموع سفارش‌های پرداخت‌شده در ۳۰ روز اخیر',I.TrendingUp],['بازدید ۳۰ روز اخیر',traffic.last_30_days,'از زمان فعال‌شدن ثبت بازدید',I.Eye]];
 return <div className="admin-analytics-dashboard" dir="rtl">
  <div className="admin-analytics-heading"><div><span className="eyebrow">BUSINESS INTELLIGENCE</span><h3>نمای کلی عملکرد کسب‌وکار</h3><p>شاخص‌های فروش، عملیات بازار و رفتار بازدیدکنندگان سایت</p></div><span className="admin-analytics-updated">به‌روزرسانی: {data?.generated_at?new Date(data.generated_at).toLocaleString('fa-IR'):'—'}</span></div>
  <div className="admin-analytics-grid">{metrics.map(([label,value,description,Icon])=><article className="admin-analytics-card" key={label}><span className="admin-analytics-icon"><Icon size={19}/></span><small>{label}</small><strong>{value===undefined?'—':value}</strong><p>{description}</p></article>)}</div>
  <div className="admin-analytics-secondary">
   <section className="admin-analytics-panel"><div className="dash-card-head"><h3>وضعیت سفارش‌ها</h3><I.ClipboardList/></div><div className="admin-analytics-status-grid">{[['در جریان',orders.in_progress],['نهایی‌شده',orders.final],['لغو یا برگشت',orders.cancelled],['پرداخت‌شده',orders.paid]].map(([label,value])=><div key={label}><b>{n(value)}</b><small>{label}</small></div>)}</div>{(orders.by_status||[]).length>0&&<div className="admin-analytics-status-list">{orders.by_status.map(x=><div key={x.status}><span>{x.status}</span><b>{n(x.count)}</b></div>)}</div>}</section>
   <section className="admin-analytics-panel"><div className="dash-card-head"><h3>وضعیت شبکه مغازه‌داران</h3><I.Store/></div><div className="admin-analytics-status-grid"><div><b>{n(users.total)}</b><small>کل کاربران</small></div><div><b>{n(users.active_shopkeepers)}</b><small>مغازه‌دار فعال</small></div><div><b>{n(stores.total)}</b><small>کل فروشگاه‌ها</small></div><div><b>{n(stores.pending)}</b><small>در انتظار بررسی</small></div></div></section>
  </div>
  <section className="admin-analytics-panel admin-analytics-trends"><div className="dash-card-head"><div><h3>روند ۱۴ روز اخیر</h3><p className="panel-note">تعداد بازدید صفحات و سفارش‌های ثبت‌شده در هر روز</p></div><I.BarChart3/></div><div className="admin-analytics-legend"><span><i className="views"/> بازدید</span><span><i className="orders"/> سفارش</span></div><div className="admin-analytics-chart">{daily.map(x=><div className="admin-analytics-day" key={x.date}><div className="admin-analytics-bars"><span className="views" title={n(x.views)+' بازدید'} style={{height:Math.max(3,Number(x.views||0)/maxViews*100)+'%'}}/><span className="orders" title={n(x.orders)+' سفارش'} style={{height:Math.max(3,Number(x.orders||0)/maxOrders*100)+'%'}}/></div><small>{new Date(x.date+'T00:00:00').toLocaleDateString('fa-IR',{day:'numeric',month:'numeric'})}</small></div>)}</div></section>
  <div className="admin-analytics-secondary">
   <section className="admin-analytics-panel"><div className="dash-card-head"><h3>پربازدیدترین صفحات · ۳۰ روز</h3><I.Eye/></div>{traffic.top_pages?.length?<div className="admin-analytics-top-pages">{traffic.top_pages.map(x=><div key={x.path}><span><b>{x.title||x.path}</b><small dir="ltr">{x.path}</small></span><strong>{n(x.views)}</strong></div>)}</div>:<p className="panel-note">هنوز داده‌ای برای بازدید صفحات ثبت نشده است. شمارش بازدیدها پس از انتشار این نسخه آغاز می‌شود.</p>}</section>
   <section className="admin-analytics-panel"><div className="dash-card-head"><h3>شاخص‌های بازدید</h3><I.Users/></div><div className="admin-analytics-status-grid"><div><b>{n(traffic.last_7_days)}</b><small>بازدید ۷ روز</small></div><div><b>{n(traffic.last_30_days)}</b><small>بازدید ۳۰ روز</small></div><div><b>{n(traffic.unique_sessions_30_days)}</b><small>نشست یکتا · ۳۰ روز</small></div><div><b>{n(traffic.all_time_views)}</b><small>کل بازدید ثبت‌شده</small></div></div><p className="panel-note">بازدیدهای قبلی که پیش از فعال‌شدن رهگیری ثبت نشده‌اند، قابل بازیابی نیستند.</p></section>
  </div>
 </div>;
}
function Dashboard({texts={},user,data,go,setModal,unread,nUnread,logout}){if(!user)return <Empty title="ورود لازم است" text="برای مشاهده پنل کاربری وارد حساب شوید."/>;const m=roleMeta[user.role]||roleMeta.CUSTOMER;return <main className="container page dashboard"><div className="dash-hero"><div className="profile"><div className={'profile-avatar '+m.color}><m.icon size={30}/></div><div><span className="eyebrow">{texts['dashboard.header.eyebrow']||'MY WORKSPACE'}</span><h1>{texts['dashboard.header.title']||'سلام، '+user.full_name}</h1><p>{texts['dashboard.header.description']||m.label+' • '+user.phone}</p></div></div><div className="dash-hero-actions"><button className="primary" onClick={()=>go('messages')}><I.MessageCircle/> صندوق پیام {unread>0&&<b>{unread}</b>}</button>{logout&&<button type="button" className="danger" onClick={logout}><I.LogOut/> خروج کامل از حساب</button>}</div></div><div className="kpi-grid"><Kpi icon={I.FileSearch} title="استعلام‌ها" value={data?.rfqs??'—'}/><Kpi icon={I.ShoppingBag} title="سفارش‌ها" value={data?.orders??'—'}/><Kpi icon={I.Heart} title="علاقه‌مندی" value={data?.favorites??'—'}/><Kpi icon={I.Bell} title="اعلان جدید" value={nUnread}/></div><div className="dash-grid"><div className="dash-card"><div className="dash-card-head"><h3>{texts['dashboard.overview.quick_title']||'دسترسی سریع'}</h3><I.Zap/></div><div className="quick-grid"><Quick icon={I.Search} t="جستجوی قطعه" onClick={()=>go('catalog')}/><Quick icon={I.FilePlus2} t="ثبت استعلام" onClick={()=>go('rfqs')}/><Quick icon={I.PackageSearch} t="درخواست قطعات نایاب" onClick={()=>go('missing-requests')}/><Quick icon={I.MessageCircle} t="پیام‌های من" onClick={()=>go('messages')}/><Quick icon={I.ShoppingBag} t="سفارش‌ها" onClick={()=>go('orders')}/><Quick icon={I.CarFront} t="خودروهای من" onClick={()=>go('garage')}/><Quick icon={I.ScanSearch} t="شناسایی با VIN" onClick={()=>go('vin')}/><Quick icon={I.RefreshCw} t="درخواست مرجوعی" onClick={()=>go('returns')}/><Quick icon={I.BadgeCheck} t="بررسی ضمانت" onClick={()=>go('warranty')}/><Quick icon={I.Wrench} t="پنل تعمیرگاه" onClick={()=>go('workshop')}/></div></div><div className="dash-card"><div className="dash-card-head"><h3>{texts['dashboard.overview.security_title']||'امنیت حساب'}</h3><I.ShieldCheck/></div><div className="security-list"><span><I.CheckCircle2/> رمز عبور فعال</span><span><I.CheckCircle2/> نشست امن</span><span><I.MessageSquareLock/> هشدار پیام و اعلان فعال</span></div></div></div></main>}
function Kpi({icon:Icon,title,value}){return <div className="kpi"><span><Icon/></span><div><small>{title}</small><b>{value}</b></div></div>};function Quick({icon:Icon,t,onClick,href}){return href?<a href={href}><span><Icon/></span><b>{t}</b><I.ArrowLeft/></a>:<button onClick={onClick}><span><Icon/></span><b>{t}</b><I.ArrowLeft/></button>}
function ShopkeeperManagementWorkspace({go,page,logout}){return <RolePanel role="ADMIN" go={go} page={page} logout={logout} shopkeeperWorkspace/>}
function StoreManagementWorkspace({go,page,logout}){return <RolePanel role="ADMIN" go={go} page={page} logout={logout} storeWorkspace/>}
function RolePanel({role,go,page,logout,setToast=()=>{},siteMenus=null,setSiteMenus=()=>{},shopkeeperWorkspace=false,storeWorkspace=false}){
 const m=roleMeta[role]||roleMeta.ADMIN;
 const isShopkeeper=role==='SHOPKEEPER';
 const isSup=role==='SUPPLIER'||role==='SUPPLIER_ADMIN';
 const isStaff=role==='STAFF';
 const isDeveloper=role==='DEVELOPER';
 const prefix=isDeveloper?'developer':isShopkeeper?'shopkeeper':isSup?'supplier':isStaff?'staff':'admin';
 const isShopkeeperAdminArea=prefix==='admin'&&(shopkeeperWorkspace||page.startsWith('admin:shopkeepers:'));
 const isStoreAdminArea=prefix==='admin'&&(storeWorkspace||page.startsWith('admin:store:'));
 const active=(isShopkeeperAdminArea||isStoreAdminArea)?(page.split(':')[2]||'overview'):(page.split(':')[1]||'overview');
 const items=isShopkeeperAdminArea?[
  ['داشبورد چندفروشندگی',I.LayoutDashboard,'marketplace_overview'],['فهرست مغازه‌دارها',I.Users,'users'],['فروشگاه‌های مغازه‌داران',I.Store,'stores'],['محصولات فروشگاه‌ها',I.Package,'products'],['طرح‌ها و کارمزد',I.Percent,'plans'],['دفترکل مالی چندفروشندگی',I.BookOpen,'marketplace_ledger'],['تسویه‌های مغازه‌داران',I.Banknote,'payouts']
 ]:isStoreAdminArea?[
  ['داشبورد فروشگاه استاتور',I.LayoutDashboard,'overview'],['مدیریت فروشگاه',I.Store,'store_overview'],['کاتالوگ محصولات',I.Package,'catalog'],['قیمت‌گذاری محصولات',I.DollarSign,'store_pricing'],['سفارش‌ها و ارسال',I.ClipboardList,'store_orders'],['تراکنش‌ها و امور مالی',I.Wallet,'store_payments'],['کدهای تخفیف',I.TicketPercent,'store_coupons'],['گروه‌بندی محصولات',I.Folders,'store_groups'],['فروش عمده و خرده',I.Package,'store_wholesale'],['قیمت‌گذاری اختصاصی B2B',I.BadgePercent,'store_b2b_pricing'],['تبلیغات و آفرها',I.Megaphone,'store_ads']
 ]:isShopkeeper?[
  ['داشبورد مغازه‌دار',I.LayoutDashboard,'overview'],['مدیریت فروشگاه و محصولات',I.Store,'marketplace']
 ]:isSup?[
  ['داشبورد تأمین‌کننده',I.LayoutDashboard,'overview'],['بازار چندفروشندگی',I.Store,'marketplace'],['محصولات من',I.Package,'catalog'],['درخواست‌های تصویری قطعه',I.Image,'image_inbox'],['ثبت ضمانت قطعات',I.BadgeCheck,'warranties'],['RFQهای دریافتی',I.FileSearch,'rfqs'],['گفتگوها',I.MessageCircle,'messages'],['اعلان‌ها',I.Bell,'notifications'],['پروفایل شرکت',I.Building2,'profile']
 ]:isStaff?[
  ['داشبورد عملیات',I.LayoutDashboard,'overview'],['CRM و تیکتینگ',I.Headset,'tickets'],['درخواست‌های صوتی قطعه‌یابی',I.Mic,'voice_requests'],['RFQ و استعلام‌ها',I.FileSearch,'rfqs'],['سفارش‌ها',I.ShoppingBag,'orders'],['گفتگوها',I.MessageCircle,'messages'],['اعلان‌ها',I.Bell,'notifications']
 ]:[
  ['داشبورد مدیریت',I.LayoutDashboard,'overview'],['کارتابل تأیید و انتشار',I.ShieldCheck,'moderation'],['مدیریت مغازه‌دارها',I.Store,'shopkeepers'],['مدیریت فروشگاه استاتور',I.ShoppingBag,'store'],['هوشمندی بازار و پایش قیمت',I.BarChart3,'market'],['دستیار صوتی و آرشیو درخواست‌ها',I.Mic,'voice_archive'],['CRM و تیکتینگ',I.Headset,'tickets'],['کاربران',I.Users,'users'],['مدیریت پیام‌ها',I.MessagesSquare,'chat_management'],['تأمین‌کنندگان',I.Store,'suppliers'],['درگاه‌ها و پیامک (پلاگین‌ها)',I.Plug,'plugins'],['دسته‌بندی‌ها',I.Folders,'categories'],['برندها',I.Tags,'brands'],['خودروها',I.CarFront,'vehicles'],['سازگاری قطعات',I.Wrench,'fitments'],['متون سایت',I.Type,'texts'],['تنظیمات سایت',I.Settings,'site_settings'],['مدیریت تصاویر',I.Images,'media'],['درخواست شناسایی با عکس',I.ScanSearch,'image_requests'],['رسیدگی به درخواست قطعات نایاب',I.PackageSearch,'missing_requests'],['درخواست VIN',I.CarFront,'vin_requests'],['تعمیرگاه‌ها',I.Wrench,'workshops'],['RFQ و Quote',I.FileSearch,'rfqs'],['مرجوعی‌ها',I.RefreshCcw,'returns'],['نقشه انفجاری قطعات',I.Layers,'diagrams'],['اعلان‌ها',I.Bell,'notifications'],['بازاریابی و کمپین‌ها',I.Megaphone,'marketing'],['مرکز مانیتورینگ',I.Activity,'audit'],['مدیریت مالی',I.Wallet,'finance'],['نقش‌ها و دسترسی‌ها',I.KeyRound,'roles'],['گزارش‌ها',I.BarChart3,'reports'],['نسخه‌های اپ اندروید',I.Smartphone,'android_releases']
 ];
 const [adminMenuConfig,setAdminMenuConfig]=useState(null);
 useEffect(()=>{if(prefix!=='admin')return;let alive=true;api('/admin/menu-config').then(result=>{if(alive&&result.configured&&Array.isArray(result.items))setAdminMenuConfig(result.items)}).catch(()=>{});return()=>{alive=false}},[prefix]);
 const visibleItems=prefix==='admin'&&adminMenuConfig?(()=>{const configured=adminMenuConfig.map(item=>[item.label,I[item.icon]||I.Circle,item.target,item.key,item.pageTitle]);return configured.some(item=>item[2]==='finance')?configured:[...configured,['مدیریت مالی',I.Wallet,'finance','finance','مدیریت مالی']];})():items.map(([label,Icon,target])=>[label,Icon,target,target]);
 const [stats,setStats]=useState(null),[data,setData]=useState([]),[supplierUsers,setSupplierUsers]=useState([]),[loading,setLoading]=useState(false),[error,setError]=useState(''),[editor,setEditor]=useState(null),[saving,setSaving]=useState(false),[editError,setEditError]=useState(''),[passwordReset,setPasswordReset]=useState(''),[fitmentVehicles,setFitmentVehicles]=useState([]),[fitmentParts,setFitmentParts]=useState([]),[fitmentForm,setFitmentForm]=useState({vehicle_id:'',part_id:'',note:'',verified:true}),[fitmentSaving,setFitmentSaving]=useState(false),[fitmentError,setFitmentError]=useState('');
 const [panelSearch,setPanelSearch]=useState(''),[panelSearchOpen,setPanelSearchOpen]=useState(false);
 const [mobileMenuOpen,setMobileMenuOpen]=useState(false);
 useEffect(()=>{
  if(prefix!=='admin')return;
  const search=document.querySelector('.role-panel-search-workspace');
  if(!search)return;
  const parent=search.parentElement;
  const header=document.querySelector('.header');
  let placeholder=null,fixed=false,fixedTop=0;
  const headerOffset=()=>Math.max(0,(header?.getBoundingClientRect().bottom||0)+8);
  const updatePosition=()=>{
   if(!fixed)return;
   if(placeholder){const rect=placeholder.getBoundingClientRect();search.style.left=rect.left+'px';search.style.width=rect.width+'px';}
   fixedTop=headerOffset();search.style.setProperty('top',fixedTop+'px','important');
  };
  const restore=()=>{
   if(!fixed)return;
   search.classList.remove('is-scroll-fixed');
   search.style.removeProperty('left');search.style.removeProperty('width');search.style.removeProperty('top');
   if(placeholder&&placeholder.parentNode)placeholder.parentNode.replaceChild(search,placeholder);
   placeholder=null;fixed=false;
  };
  const onScroll=()=>{
   const anchorTop=headerOffset();
   const currentTop=fixed&&placeholder?placeholder.getBoundingClientRect().top:search.getBoundingClientRect().top;
   const shouldFix=currentTop<=anchorTop;
   if(shouldFix&&!fixed){
    const rect=search.getBoundingClientRect(),computed=window.getComputedStyle(search);
    fixedTop=anchorTop;
    placeholder=document.createElement('div');placeholder.setAttribute('aria-hidden','true');
    placeholder.style.flex=computed.flex;placeholder.style.width=rect.width+'px';placeholder.style.height=rect.height+'px';
    placeholder.style.minWidth=computed.minWidth;placeholder.style.maxWidth=computed.maxWidth;placeholder.style.margin=computed.margin;
    parent.insertBefore(placeholder,search);
    search.style.left=rect.left+'px';search.style.width=rect.width+'px';search.style.setProperty('top',fixedTop+'px','important');search.classList.add('is-scroll-fixed');fixed=true;
   }else if(!shouldFix&&fixed){restore();}
   else if(fixed){updatePosition();}
  };
  const onResize=()=>{updatePosition();onScroll();};
  updatePosition();window.addEventListener('scroll',onScroll,{passive:true});window.addEventListener('resize',onResize);
  return()=>{window.removeEventListener('scroll',onScroll);window.removeEventListener('resize',onResize);restore();};
 },[prefix,page]);
 useEffect(()=>{
   let alive=true; setLoading(true); setError(''); setData([]);
   const load=async()=>{
    try{
     if(active==='overview'&&isShopkeeper) { /* فروشگاه‌دار داده‌های داشبورد را از پنل فروشگاه دریافت می‌کند. */ }
     else if(active==='overview') { const r=await api(prefix==='admin'?'/admin/analytics':'/admin/overview'); if(alive)setStats(r); }
     else if(active==='moderation'&&prefix==='admin') { const r=await api('/admin/moderation/queue'); if(alive)setData(r.items||[]); }
     else if(active==='market'&&prefix==='admin') { const r=await api('/market/admin/prices'); if(alive)setData(r); }
     else if(active==='users'&&prefix==='admin') { const r=await api('/admin/users'); if(alive)setData(isShopkeeperAdminArea?r.filter(x=>x.role==='SHOPKEEPER'):r); }
     else if(active==='suppliers') { if(prefix==='admin'){const [r,accounts]=await Promise.all([api('/admin/suppliers'),api('/admin/supplier-users')]);if(alive){setData(r);setSupplierUsers(accounts)}}else{const r=await api('/suppliers');if(alive)setData(r)} }
     else if(active==='catalog') { const r=await api(prefix==='admin'?'/admin/content/parts':isSup?'/inventory/mine':'/parts'); if(alive)setData(r); }
     else if(active==='inventory'&&isSup) { const r=await api('/inventory/mine'); if(alive)setData(r); }
     else if(active==='image_inbox'&&isSup) { const r=await api('/parts/image-identify/supplier/inbox'); if(alive)setData(r); }
     else if(active==='categories') { const r=await api('/admin/content/categories'); if(alive)setData(r); }
     else if(active==='brands') { const r=await api('/admin/content/brands'); if(alive)setData(r); }
     else if(active==='vehicles') { const r=await api('/admin/content/vehicles'); if(alive)setData(r); }
     else if(active==='fitments'&&prefix==='admin') { const [r,v,p]=await Promise.all([api('/fitments/admin/list'),api('/vehicles'),api('/admin/content/parts')]); if(alive){setData(r);setFitmentVehicles(v);setFitmentParts(p);if(!fitmentForm.vehicle_id&&v[0])setFitmentForm(x=>({...x,vehicle_id:String(v[0].id)}));if(!fitmentForm.part_id&&p[0])setFitmentForm(x=>({...x,part_id:String(p[0].id)}));} }
     else if(active==='texts') { const r=await api('/admin/content/texts'); if(alive)setData(r); }
      else if(active==='tickets'&&['admin','staff'].includes(prefix)) { const r=await api('/admin/tickets'); if(alive)setData(r); }
     else if(active==='image_requests'&&prefix==='admin') { const r=await api('/parts/image-identify/admin'); if(alive)setData(r); }
     else if(active==='missing_requests'&&prefix==='admin') { const r=await api('/market/admin/missing'); if(alive)setData(r); }
     else if(active==='returns'&&prefix==='admin') { const r=await api('/admin/returns'); if(alive)setData(r); }
     else if(active==='vin_requests'&&prefix==='admin') { const [r,v]=await Promise.all([api('/admin/vin/requests'),api('/vehicles')]); if(alive){setData(r);setFitmentVehicles(v);} }
     else if(active==='workshops'&&prefix==='admin') { const r=await api('/admin/workshops'); if(alive)setData(r); }
     else if(active==='diagrams'&&prefix==='admin') { const r=await api('/admin/content/parts'); if(alive)setData(r); }
     else if(active==='warranties'&&isSup) { const r=await api('/parts'); if(alive)setData(r); }
     else if(active==='rfqs') { const r=prefix==='admin'?await api('/admin/rfqs'):isSup?await api('/rfqs/supplier/inbox'):await api('/rfqs/mine'); if(alive)setData(r); }
     else if(active==='orders') { const r=prefix==='admin'?await api('/admin/orders'):await api('/orders/mine'); if(alive)setData(r); }
     else if(active==='audit'&&prefix==='admin') { const r=await api('/admin/audit'); if(alive)setData(r); }
    }catch(e){
      if(!alive)return;
      setError(e.message||'اتصال به سرور برقرار نشد');


    }finally{if(alive)setLoading(false)}
   };
   load(); return()=>{alive=false};
 },[active,prefix]);
 const counts=stats||{};
 const cards=isSup?[['RFQ فعال',counts.rfqs??'—',I.FileSearch],['سفارش فعال',counts.orders??'—',I.ShoppingBag],['پیام','صندوق',I.MessageCircle],['اعلان','مرکز',I.Bell]]:isStaff?[['RFQ فعال',counts.rfqs??'—',I.FileSearch],['سفارش فعال',counts.orders??'—',I.ShoppingBag],['پیام','صندوق',I.MessageCircle],['اعلان','مرکز',I.Bell]]:prefix==='admin'?[['مغازه‌داران',counts.users?.shopkeepers??'—',I.Store],['فروشگاه فعال',counts.stores?.active??'—',I.ShoppingBag],['سفارش‌ها',counts.orders?.total??'—',I.ClipboardList],['فروش پرداخت‌شده',counts.sales?.paid_total===undefined?'—':money(counts.sales.paid_total),I.Banknote]]:[['کاربران',counts.users??'—',I.Users],['تأمین‌کنندگان',counts.suppliers??'—',I.Store],['RFQ',counts.rfqs??'—',I.FileSearch],['سفارش',counts.orders??'—',I.ShoppingBag]];
 const routeFor=target=>target.startsWith('admin:')?target:target==='messages'?'messages':target==='notifications'?'notifications':(prefix==='admin'&&target==='shopkeepers')?'admin:shopkeepers:users':(prefix==='admin'&&target==='store')?'admin:store:overview':isShopkeeperAdminArea?'admin:shopkeepers:'+target:isStoreAdminArea?'admin:store:'+target:prefix+':'+target;
 const panelSearchResults=visibleItems.filter(([label])=>!panelSearch.trim()||label.toLocaleLowerCase('fa').includes(panelSearch.trim().toLocaleLowerCase('fa'))).slice(0,8);
 const title=visibleItems.find(x=>x[2]===active||x[2]===prefix+':'+active)?.[4]||visibleItems.find(x=>x[2]===active||x[2]===prefix+':'+active)?.[0]||({store_overview:'مدیریت فروشگاه',store_pricing:'قیمت‌گذاری محصولات',store_orders:'سفارش‌ها و ارسال فروشگاه',store_payments:'تراکنش‌ها و امور مالی',store_coupons:'کدهای تخفیف',store_groups:'گروه‌بندی محصولات',store_wholesale:'فروش عمده و خرده',store_b2b_pricing:'قیمت‌گذاری اختصاصی B2B',store_ads:'مرکز تبلیغات و آفرها',marketplace_overview:'بازار چندفروشندگی · داشبورد',marketplace_stores:'بازار چندفروشندگی · مدیریت فروشگاه‌ها',marketplace_products:'بازار چندفروشندگی · بررسی محصولات',marketplace_plans:'بازار چندفروشندگی · طرح‌ها و کارمزد',marketplace_ledger:'بازار چندفروشندگی · دفترکل مالی',marketplace_payouts:'بازار چندفروشندگی · تسویه فروشندگان',plugins:'مدیریت پلاگین‌ها و کلیدهای API',market:'هوشمندی بازار و پایش قیمت',site_settings:'تنظیمات مرکزی سایت'}[active])||items[0][0];
 useEffect(()=>{if(prefix==='admin'&&title)document.title=title+' | STATOUR'},[prefix,title]);
 const openEditor=(kind,row)=>{
   const values=kind==='user'?{full_name:row.full_name,phone:row.phone,email:row.email||'',company_name:row.company_name||'',city:row.city||'',address:row.address||'',postal_code:row.postal_code||'',notes:row.notes||'',role:row.role,account_status:row.account_status||(row.is_active?'ACTIVE':'INACTIVE'),status_reason:row.status_reason||'',password:''}
    :kind==='supplier'?{name:row.name,city:row.city,phone:row.phone||'',verified:row.verified,is_active:!!row.account_is_active,rating:row.rating??0,delivery_days:row.delivery_days??0,description:row.description||'',owner_user_id:row.owner_user_id??''}
    :kind==='rfq'?{status:row.status}
    :{status:row.status,payment_status:row.payment_status};
   setEditError('');setPasswordReset('');setEditor({kind,row,values});
  };
  const createUser=()=>{setEditError('');setPasswordReset('');setEditor({kind:'user',row:{id:0},values:{full_name:'',phone:'',email:'',company_name:'',city:'',address:'',postal_code:'',notes:'',role:isShopkeeperAdminArea?'SHOPKEEPER':'CUSTOMER',password:'',account_status:'ACTIVE',status_reason:''}})};
  const changeUserStatus=async(row,status)=>{const reason=status==='ACTIVE'?'رفع محدودیت توسط مدیر':window.prompt(status==='SUSPENDED'?'علت تعلیق حساب را وارد کنید:':'علت غیرفعال‌سازی حساب را وارد کنید:',row.status_reason||'');if(reason===null)return;if(status!=='ACTIVE'&&!reason.trim()){window.alert('ثبت علت برای غیرفعال‌سازی یا تعلیق الزامی است');return;}try{const updated=await api('/admin/users/'+row.id,{method:'PUT',body:JSON.stringify({account_status:status,status_reason:reason})});setData(rows=>rows.map(x=>x.id===row.id?{...x,...updated}:x));}catch(e){window.alert(e.message||'تغییر وضعیت انجام نشد')}};
  const archiveUser=async row=>{if(!window.confirm('حساب کاربر بایگانی شود؟ سوابق سفارش و مالی حفظ می‌شود و حذف فیزیکی انجام نمی‌شود.'))return;try{const result=await api('/admin/users/'+row.id,{method:'DELETE'});setData(rows=>rows.map(x=>x.id===row.id?{...x,is_active:false,account_status:result.account_status,status_reason:'حذف نرم‌افزاری توسط مدیر'}:x));}catch(e){window.alert(e.message||'بایگانی انجام نشد')}};
  const resetPassword=async()=>{if(!editor||editor.kind!=='user'||!editor.row.id)return;if(!window.confirm('رمز ورود این کاربر بازنشانی شود؟ نشست‌های فعال ممکن است تا پایان اعتبار توکن همچنان برقرار بمانند.'))return;setSaving(true);setEditError('');setPasswordReset('');try{const result=await api('/admin/users/'+editor.row.id+'/reset-password',{method:'POST'});setPasswordReset(result.temporary_password||'');}catch(e){setEditError(e.message||'بازنشانی رمز انجام نشد')}finally{setSaving(false)}};
  const saveFitment=async()=>{
   if(!fitmentForm.vehicle_id||!fitmentForm.part_id){setFitmentError('انتخاب خودرو و قطعه الزامی است');return}
   setFitmentSaving(true);setFitmentError('');
   try{
    await api('/fitments',{method:'POST',body:JSON.stringify({...fitmentForm,vehicle_id:Number(fitmentForm.vehicle_id),part_id:Number(fitmentForm.part_id)})});
    const rows=await api('/fitments/admin/list');setData(rows);
    setFitmentForm(x=>({...x,note:''}));
   }catch(e){setFitmentError(e.message||'ثبت سازگاری انجام نشد')}finally{setFitmentSaving(false)}
  };
  const removeFitment=async id=>{
   if(!window.confirm('این رابطه سازگاری حذف شود؟'))return;
   try{await api('/fitments/'+id,{method:'DELETE'});setData(rows=>rows.filter(x=>x.id!==id))}
   catch(e){setFitmentError(e.message||'حذف انجام نشد')}
  };
  const saveEditor=async()=>{
   if(!editor)return;setSaving(true);setEditError('');
   const {kind,row,values}=editor;
   const path=kind==='user'?'/admin/users/':kind==='supplier'?'/admin/suppliers/':kind==='rfq'?'/admin/rfqs/':'/admin/orders/';
   try{const creating=kind==='user'&&!row.id;const updated=await api(creating?'/admin/users':(path+row.id),{method:creating?'POST':'PUT',body:JSON.stringify(values)});setData(current=>creating?[updated,...current]:current.map(item=>item.id===row.id?{...item,...updated}:item));setEditor(null)}
   catch(e){setEditError(e.message||'ذخیره تغییرات انجام نشد')}finally{setSaving(false)}
  };
 return <main className={`container page role-panel ${prefix==='admin'?'role-panel-admin':''} ${isShopkeeper?'shopkeeper-seller-workspace':''} ${isShopkeeperAdminArea?'shopkeeper-management-workspace':''} ${isStoreAdminArea?'store-management-workspace':''} ${editor?'is-editing':''}`}>
   <div className="role-sticky-sections">{logout&&<div className="workspace-toolbar"><button type="button" className="toolbar-btn danger" onClick={logout}><I.LogOut/> خروج کامل از حساب</button></div>}
   {!isShopkeeper&&role!=='SUPER_ADMIN'&&<div className="role-hero">
    <div className={'role-icon '+m.color}><m.icon/></div>
    <div><span className="eyebrow">{isShopkeeper?'SHOPKEEPER CONTROL CENTER':isSup?'SUPPLIER CONTROL CENTER':isStaff?'OPERATIONS CONTROL CENTER':'ADMIN CONTROL CENTER'}</span><h1>{m.label}</h1><p>{isShopkeeper?'مدیریت مستقل فروشگاه، محصولات، سفارش‌ها و تسویه‌های مغازه‌دار.':isSup?'پنل مستقل تأمین‌کننده برای کاتالوگ، موجودی، ضمانت و استعلام‌ها.':'پنل اختصاصی این نقش؛ دسترسی‌ها در Backend نیز با RBAC کنترل می‌شوند.'}</p></div>
    <span className="role-chip">RBAC • {role}</span>
   </div>}

   {prefix!=='admin'&&<div className="workspace-toolbar">
   <a className="toolbar-btn" href={"#/"+prefix+":overview"}><I.LayoutDashboard/> داشبورد</a>
   <a className="toolbar-btn" href="#/home"><I.Home/> بازگشت به سایت</a>
   </div>}
   </div>
  <div className="role-layout">
   <aside className={mobileMenuOpen?"mobile-menu-open":""}>
    {prefix==='admin'&&<div className="admin-sidebar-actions">
     <button type="button" className="admin-mobile-menu-toggle" aria-label="باز کردن منوی پنل" aria-expanded={mobileMenuOpen} onClick={()=>setMobileMenuOpen(value=>!value)}><I.Menu/><span>منو</span></button>
     {logout&&<button type="button" className="admin-mobile-logout" onClick={logout}><I.LogOut/> خروج کامل از حساب</button>}
     {(isShopkeeperAdminArea||isStoreAdminArea)&&<a className="admin-sidebar-action" href="#/admin:overview"><I.ArrowRight/> بازگشت به داشبورد مدیر</a>}
     {!isShopkeeperAdminArea&&!isStoreAdminArea&&<a className="admin-sidebar-action" href="#/home"><I.Home/> بازگشت به سایت</a>}
    </div>}
    {visibleItems.map(([t,Icon,target,key])=>{const external=/^https?:\/\//i.test(target);return <a href={external?target:'#/'+(active===target?routeFor('overview'):routeFor(target))} target={external?'_blank':undefined} rel={external?'noopener noreferrer':undefined} onClick={e=>{if(external)return;e.preventDefault();setMobileMenuOpen(false);if(active===target){go(routeFor('overview'));window.scrollTo({top:0,behavior:'smooth'})}else go(routeFor(target))}} className={active===target||target===prefix+':'+active?'selected':''} key={key}><Icon/>{t}<I.ChevronLeft/></a>})}
   </aside>
   <section className="role-content">
    {!isShopkeeper&&<div className="role-top"><div><span className="eyebrow">{prefix.toUpperCase()} / WORKSPACE</span><h2>{title}</h2></div>{prefix==='admin'&&<div className="role-panel-search role-panel-search-workspace"><div className="role-panel-search-field"><I.Search size={18}/><input type="search" value={panelSearch} onFocus={()=>setPanelSearchOpen(true)} onChange={e=>{setPanelSearch(e.target.value);setPanelSearchOpen(true)}} onKeyDown={e=>{if(e.key==='Escape')setPanelSearchOpen(false);if(e.key==='Enter'&&panelSearchResults[0]){go(routeFor(panelSearchResults[0][2]));setPanelSearch('');setPanelSearchOpen(false)}}} placeholder="جستجوی منوها و بخش‌های پنل مدیریت..." aria-label="جستجوی بخش‌های پنل مدیریت"/>{panelSearch&&<button type="button" onClick={()=>{setPanelSearch('');setPanelSearchOpen(false)}} aria-label="پاک کردن جستجو"><I.X size={16}/></button>}<kbd>Enter</kbd></div>{panelSearchOpen&&panelSearch.trim()&&<div className="role-panel-search-results">{panelSearchResults.length?panelSearchResults.map(([label,Icon,target])=><button type="button" key={target} onClick={()=>{go(routeFor(target));setPanelSearch('');setPanelSearchOpen(false)}}><Icon size={16}/><span>{label}</span><I.ArrowUpLeft size={14}/></button>):<p>بخشی با این عبارت پیدا نشد.</p>}</div>}</div>}<span className="live-pill"><i/> LIVE</span></div>}
    {error&&<div className="panel-warning"><I.Info/> بارگذاری اطلاعات با مشکل مواجه شد.</div>}
    {loading&&<div className="panel-loading"><I.LoaderCircle className="spin"/> در حال بارگذاری...</div>}
    {!loading&&isShopkeeper&&active==='overview'&&<MarketplaceSellerPanel/>}
    {!loading&&!isShopkeeper&&active==='overview'&&<>{prefix==='admin'?<AdminAnalyticsDashboard data={stats}/>:<><div className="admin-kpis">{cards.map(([t,v,Icon])=><Kpi key={t} icon={Icon} title={t} value={v}/>)}</div><div className="table-card"><div className="dash-card-head"><h3>دسترسی سریع</h3><I.Activity/></div><div className="quick-grid"><Quick icon={I.FileSearch} t="استعلام‌ها" href={"#/"+routeFor('rfqs')}/><Quick icon={I.ShoppingBag} t="سفارش‌ها" href={"#/"+routeFor('orders')}/><Quick icon={I.MessageCircle} t="صندوق پیام" href="#/messages"/><Quick icon={I.Bell} t="اعلان‌ها" href="#/notifications"/></div></div></>}</>}
    {!loading&&active==='diagnostics'&&prefix==='developer'&&<DeveloperDiagnostics/>}
    {!loading&&active==='dev_audit'&&prefix==='developer'&&<AdminMonitoringCenter/>}
    {!loading&&active==='runtime'&&prefix==='developer'&&<DeveloperRuntime/>}
    {!loading&&active==='android_releases'&&prefix==='admin'&&<AndroidReleaseManagement/>}
    {!loading&&active==='voice_requests'&&prefix==='staff'&&<VoiceExpertInbox/>}
    {!loading&&active==='tickets'&&['admin','staff'].includes(prefix)&&<SupportDesk rows={data} onChanged={async()=>setData(await api('/admin/tickets'))}/>}
     {!loading&&active==='users'&&prefix==='admin'&&isShopkeeperAdminArea&&<><div className="user-admin-tools"><div><b>{isShopkeeperAdminArea?'مدیریت پرونده مغازه‌داران':'مدیریت کاربران سیستم'}</b><small>جزئیات حساب، سوابق استعلام و سفارش، و کنترل وضعیت دسترسی</small></div><button className="primary" type="button" onClick={createUser}>افزودن کاربر جدید</button></div><AdminTable title={isShopkeeperAdminArea?'مغازه‌دارهای ثبت‌نام‌شده':'کاربران سیستم'} columns={['شناسه','نام','موبایل','ایمیل','شرکت','شهر','تاریخ ثبت','نقش','استعلام','سفارش','وضعیت','عملیات']} rows={data.map(x=>[x.id,x.full_name,x.phone,x.email||'—',x.company_name||'—',x.city||'—',x.created_at?new Date(x.created_at).toLocaleDateString('fa-IR'):'—',x.role,x.rfq_count??0,x.order_count??0,x.account_status==='SUSPENDED'?'تعلیق‌شده':x.account_status==='DELETED'?'بایگانی':x.account_status==='INACTIVE'?'غیرفعال':'فعال',<div className="user-row-actions"><button type="button" className="table-action" onClick={()=>openEditor('user',x)}>پرونده / ویرایش</button>{x.account_status==='SUSPENDED'||x.account_status==='INACTIVE'||x.account_status==='DELETED'?<button type="button" className="table-action" onClick={()=>changeUserStatus(x,'ACTIVE')}>فعال‌سازی</button>:<button type="button" className="table-action danger" onClick={()=>changeUserStatus(x,'SUSPENDED')}>تعلیق</button>}<button type="button" className="table-action danger" onClick={()=>archiveUser(x)}>بایگانی</button></div>])}/></>}
    {!loading&&active==='users'&&prefix==='admin'&&!isShopkeeperAdminArea&&<AdminTable title="کاربران سیستم" columns={['شناسه','نام','موبایل','ایمیل','شرکت','شهر','نقش','وضعیت','عملیات']} rows={data.map(x=>[x.id,x.full_name,x.phone,x.email||'—',x.company_name||'—',x.city||'—',x.role,x.is_active?'فعال':'غیرفعال',<button type="button" className="table-action" onClick={()=>openEditor('user',x)}>ویرایش</button>])}/>}
    {!loading&&active==='suppliers'&&<AdminTable title="شبکه تأمین‌کنندگان" columns={['شناسه','نام','شهر','حساب متصل','احراز','امتیاز','تحویل','عملیات']} rows={data.map(x=>[x.id,x.name,x.city,x.owner_user_id||'بدون اتصال',x.verified?'احراز شده':'در انتظار',x.rating,x.delivery_days+' روز',<button type="button" className="table-action" onClick={()=>openEditor('supplier',x)}>مدیریت</button>])}/>}
    {!loading&&active==='moderation'&&prefix==='admin'&&<CommerceModerationDesk api={api}/>}
    {!loading&&active==='market'&&prefix==='admin'&&<MarketIntelligenceAdmin rows={data} onChanged={async()=>setData(await api('/market/admin/prices'))}/>}
    {!loading&&active==='voice_archive'&&prefix==='admin'&&<VoiceArchiveAdmin/>}
    {!loading&&active==='catalog'&&prefix==='admin'&&<AdminContentManager section="catalog"/>}
    {!loading&&isStoreAdminArea&&['store_overview','store_pricing','store_orders','store_payments','store_coupons'].includes(active)&&<StoreAdminPanel section={active}/ >}
    {!loading&&isStoreAdminArea&&['store_groups','store_wholesale','store_b2b_pricing','store_ads'].includes(active)&&<CatalogCommerceAdmin section={active}/>}{!loading&&isShopkeeperAdminArea&&active.startsWith('marketplace_')&&<MarketplaceAdmin section={active}/ >}
    {!loading&&isShopkeeperAdminArea&&active==='stores'&&<MarketplaceAdmin section="marketplace_stores"/>}
    {!loading&&isShopkeeperAdminArea&&active==='products'&&<MarketplaceAdmin section="marketplace_products"/>}
    {!loading&&isShopkeeperAdminArea&&active==='plans'&&<MarketplaceAdmin section="marketplace_plans"/>}
    {!loading&&isShopkeeperAdminArea&&active==='payouts'&&<MarketplaceAdmin section="marketplace_payouts"/>}{!loading&&isSup&&active==='marketplace'&&<MarketplaceSellerPanel/>}{!loading&&isShopkeeper&&active==='marketplace'&&<MarketplaceSellerPanel/>}
    {!loading&&prefix==='admin'&&active==='chat_management'&&<RouteErrorBoundary resetKey={page}><ChatAdminManagement setToast={setToast}/></RouteErrorBoundary>}
        {!loading&&prefix==='admin'&&active==='plugins'&&<PluginManager/>}
    {!loading&&prefix==='admin'&&active==='site_settings'&&<SiteSettings api={api} menuDefaults={items.filter(x=>x[2]!=='menu_management')} onMenusSaved={setAdminMenuConfig} onSiteMenusSaved={setSiteMenus}/>}
    {!loading&&active==='returns'&&prefix==='admin'&&<AdminReturns rows={data} onChanged={async()=>setData(await api('/admin/returns'))}/>}
    {!loading&&active==='vin_requests'&&prefix==='admin'&&<AdminVinRequests rows={data} vehicles={fitmentVehicles}/ >}
    {!loading&&active==='workshops'&&prefix==='admin'&&<AdminWorkshops rows={data} onChanged={async()=>setData(await api('/admin/workshops'))}/>}
    {!loading&&active==='diagrams'&&prefix==='admin'&&<PartDiagramManager parts={data}/>}
    {!loading&&active==='warranties'&&isSup&&<SupplierWarrantyManager parts={data}/>} {!loading&&active==='missing_requests'&&prefix==='admin'&&<MissingRequestsAdmin rows={data} onChanged={async()=>setData(await api('/market/admin/missing'))}/>}
    {!loading&&active==='image_requests'&&prefix==='admin'&&<div className="image-request-admin"><div className="table-card"><div className="dash-card-head"><h3>درخواست‌های شناسایی قطعه با عکس</h3><span className="live-pill">{data.length} درخواست</span></div><p className="panel-note">تصویرها برای بررسی انسانی ثبت می‌شوند؛ تا زمان تأیید کارشناس، هیچ نتیجه‌ای به‌عنوان تشخیص قطعی مشاهده داده نمی‌شود.</p></div>{data.map(row=><ImageRequestAdminCard key={row.id} row={row} onSaved={async()=>setData(await api('/parts/image-identify/admin'))}/>) }{!data.length&&<Empty title="درخواست تصویری ثبت نشده" text="درخواست‌های مشتریان پس از ارسال عکس در اینجا دیده می‌شوند."/>}</div>}
    {!loading&&active==='fitments'&&prefix==='admin'&&<div className="table-card fitment-admin">
     <div className="dash-card-head"><h3>تعریف سازگاری قطعه و خودرو</h3><span className="live-pill">{data.length} رابطه</span></div>
     <p className="panel-note">فقط رابطه‌هایی که تأیید شده‌اند در جست‌وجوی مشتری در دسترس قرار می‌گیرند. اطلاعات باید با کاتالوگ فنی معتبر بررسی شوند.</p>
     <div className="fitment-form">
      <label>خودرو<select value={fitmentForm.vehicle_id} onChange={e=>setFitmentForm(x=>({...x,vehicle_id:e.target.value}))}><option value="">انتخاب خودرو</option>{fitmentVehicles.map(v=><option key={v.id} value={v.id}>{v.brand} {v.model}{v.trim?' - '+v.trim:''}</option>)}</select></label>
      <label>قطعه<select value={fitmentForm.part_id} onChange={e=>setFitmentForm(x=>({...x,part_id:e.target.value}))}><option value="">انتخاب قطعه</option>{fitmentParts.map(p=><option key={p.id} value={p.id}>{p.name} · {p.oem}</option>)}</select></label>
      <label>توضیح سازگاری<input value={fitmentForm.note} onChange={e=>setFitmentForm(x=>({...x,note:e.target.value}))} placeholder="مثلاً تیپ ۵، مدل‌های ۱۳۹۵ تا ۱۴۰۰"/></label>
      <label className="fitment-verified"><input type="checkbox" checked={fitmentForm.verified} onChange={e=>setFitmentForm(x=>({...x,verified:e.target.checked}))}/> سازگاری تأیید شده است</label>
      <button className="primary" onClick={saveFitment} disabled={fitmentSaving}>{fitmentSaving?'در حال ثبت...':'ثبت رابطه سازگاری'}</button>
     </div>
     {fitmentError&&<div className="error-box">{fitmentError}</div>}
     <AdminTable title="روابط ثبت‌شده" columns={['شناسه','خودرو','قطعه','کد OEM','وضعیت','توضیح','عملیات']} rows={data.map(x=>[x.id,x.vehicle,x.part,x.oem,x.verified?'تأییدشده':'در انتظار تأیید',x.note||'—',<button className="table-action danger" onClick={()=>removeFitment(x.id)}>حذف</button>])}/>
    </div>}

    {!loading&&['categories','brands','vehicles','texts','media'].includes(active)&&prefix==='admin'&&<AdminContentManager section={active}/>}
    {!loading&&active==='catalog'&&isSup&&<SupplierInventoryManager rows={data} onChanged={async()=>setData(await api('/inventory/mine'))}/>}
    {!loading&&active==='catalog'&&prefix!=='admin'&&!isSup&&<AdminTable title="کاتالوگ قطعات" columns={['شناسه','قطعه','OEM','دسته','برند','موجودی','قیمت']} rows={data.map(x=>[x.id,x.name,x.oem,x.category,x.brand,x.stock,money(x.price)])}/>}
    {!loading&&active==='inventory'&&isSup&&<SupplierInventoryManager rows={data} onChanged={async()=>setData(await api('/inventory/mine'))}/>}
    {!loading&&active==='image_inbox'&&isSup&&<div className="image-supplier-inbox">{data.map(row=><SupplierImageRequestCard key={row.share_id} row={row}/>) }{!data.length&&<Empty title="درخواست تصویری ندارید" text="تصاویر قطعاتی که مشتریان برای تأمین‌کنندگان تأییدشده ارسال می‌کنند اینجا در دسترس قرار می‌گیرد."/>}</div>}
    {!loading&&active==='rfqs'&&isSup&&<div className="supplier-rfq-inbox"><div className="table-card"><div className="dash-card-head"><h3>درخواست‌های قیمت قابل پاسخ</h3><span className="live-pill">{data.length} درخواست</span></div><p className="panel-note">برای هر درخواست می‌توانید قیمت واحد و زمان تحویل پیشنهاد دهید. پیشنهادهای شما برای مشتری قابل مقایسه خواهد بود.</p></div>{data.map(x=><SupplierRFQCard key={x.id} row={x} onSaved={async()=>setData(await api('/rfqs/supplier/inbox'))}/>) }{!data.length&&<Empty title="درخواست فعالی وجود ندارد" text="درخواست‌های جدید مشتریان در این بخش در دسترس قرار می‌گیرند."/>}</div>}{!loading&&active==='rfqs'&&!isSup&&<AdminTable title="RFQ و استعلام‌ها" columns={['شناسه','قطعه','تعداد','وضعیت','تاریخ','عملیات']} rows={data.map(x=>[x.id,x.part_name||x.part_id,x.quantity,x.status,x.created_at?new Date(x.created_at).toLocaleString('fa-IR'):'—',<button type="button" className="table-action" onClick={()=>openEditor('rfq',x)}>مشاهده</button>])}/>}
    {!loading&&active==='orders'&&<AdminTable title="سفارش و پرداخت" columns={['شناسه','کاربر','مبلغ','وضعیت','پرداخت','تاریخ','عملیات']} rows={data.map(x=>[x.id,x.user_name||x.user_id,money(x.total),x.status,x.payment_status,x.created_at?new Date(x.created_at).toLocaleString('fa-IR'):'—',<button type="button" className="table-action" onClick={()=>openEditor('order',x)}>مشاهده</button>])}/>}
    {!loading&&active==='orders'&&prefix==='admin'&&<AdminOrderTracking rows={data}/> }
    {!loading&&active==='notifications'&&<div className="table-card"><div className="dash-card-head"><h3>مرکز اعلان‌ها</h3><I.Bell/></div><p className="panel-note">اعلان‌ها در مرکز پیام پلتفرم مدیریت می‌شوند.</p><a className="primary" href="#/notifications"><I.Bell/> باز کردن اعلان‌ها</a></div>}
    {!loading&&active==='marketing'&&prefix==='admin'&&<MarketingCenter/>}
    {!loading&&active==='audit'&&prefix==='admin'&&<AdminMonitoringCenter/>}
    {!loading&&active==='finance'&&prefix==='admin'&&<FinanceAdminWorkspace/>}
    {!loading&&active==='roles'&&<InfoPanel title="نقش‌ها و دسترسی‌ها" icon={I.KeyRound} items={['CUSTOMER — خرید، استعلام و پیام','SUPPLIER — مدیریت تأمین و پاسخ RFQ','SUPPLIER_ADMIN — مدیریت کامل شرکت تأمین‌کننده','STAFF — عملیات و پیگیری RFQ/Order','ADMIN — مدیریت پلتفرم','SUPER_ADMIN — کنترل کامل سیستم']}/>}
    {!loading&&active==='reports'&&<InfoPanel title="گزارش‌های مدیریتی" icon={I.BarChart3} items={[`تعداد کاربران: ${counts.users??'—'}`,`تعداد تأمین‌کنندگان: ${counts.suppliers??'—'}`,`تعداد RFQ: ${counts.rfqs??'—'}`,`تعداد سفارش: ${counts.orders??'—'}`]}/>}
    {!loading&&active==='profile'&&<InfoPanel title="پروفایل شرکت" icon={I.Building2} items={['اطلاعات شرکت تأمین‌کننده','اطلاعات تماس','وضعیت احراز هویت','تنظیمات همکاری']}/>}
   </section>
  </div>
  {editor&&<Modal close={()=>!saving&&setEditor(null)}><div className="simple-modal" dir="rtl"><h2>{editor.kind==='user'?(editor.row.id?'پرونده و ویرایش کاربر':'ایجاد کاربر جدید'):editor.kind==='supplier'?'مدیریت تأمین‌کننده':editor.kind==='rfq'?'مدیریت استعلام':'مدیریت سفارش'} #{editor.row.id}</h2>
   {Object.entries(editor.values).map(([key,value]) => {
     const fieldLabels = {full_name:'نام و نام خانوادگی',phone:'نام کاربری / شماره موبایل',password:'رمز عبور جدید (خالی = بدون تغییر)',email:'ایمیل',company_name:'نام شرکت / مجموعه',city:'شهر',address:'نشانی کامل',postal_code:'کد پستی',notes:'یادداشت مدیر',role:'نقش کاربری',is_active:'وضعیت حساب',account_status:'وضعیت دسترسی',status_reason:'علت تعلیق / غیرفعال‌سازی',name:'نام شرکت',verified:'وضعیت احراز',owner_user_id:'شناسه حساب تأمین‌کننده (User ID)',rating:'امتیاز',delivery_days:'زمان تحویل (روز)',description:'توضیحات',status:'وضعیت',payment_status:'وضعیت پرداخت'};
     const updateValue = next => setEditor(v => ({...v, values:{...v.values,[key]:next}}));
     let control;
     if (key === 'role') {
       const roles = ['CUSTOMER','SHOPKEEPER','SUPPLIER','SUPPLIER_ADMIN','STAFF','ADMIN',...(role === 'SUPER_ADMIN' ? ['DEVELOPER','SUPER_ADMIN'] : [])];
       control = <select value={value} onChange={e=>updateValue(e.target.value)}>{roles.map(x=><option key={x} value={x}>{x}</option>)}</select>;
     } else if (key === 'account_status') {
       control = <select value={value} onChange={e=>setEditor(v=>({...v,values:{...v.values,account_status:e.target.value,is_active:e.target.value==='ACTIVE'}}))}><option value="ACTIVE">فعال</option><option value="INACTIVE">غیرفعال</option><option value="SUSPENDED">تعلیق‌شده</option></select>;
     } else if (key === 'status') {
       const statuses = editor.kind === 'rfq' ? ['OPEN','IN_PROGRESS','QUOTED','CLOSED','CANCELLED','REJECTED'] : ['PENDING','CONFIRMED','PROCESSING','SHIPPED','DELIVERED','CANCELLED','COMPLETED'];
       control = <select value={value} onChange={e=>updateValue(e.target.value)}>{statuses.map(x=><option key={x}>{x}</option>)}</select>;
     } else if (key === 'payment_status') {
       control = <select value={value} onChange={e=>updateValue(e.target.value)}>{['UNPAID','PENDING','PAID','FAILED','REFUNDED'].map(x=><option key={x}>{x}</option>)}</select>;
     } else if (key === 'owner_user_id') {
       control = <select value={value??''} onChange={e=>setEditor(v=>({...v,values:{...v.values,owner_user_id:e.target.value===''?'':Number(e.target.value),is_active:e.target.value===''?false:(supplierUsers.find(a=>a.id===Number(e.target.value))?.is_active??false)}}))}><option value="">اتصال حساب کاربری تأمین‌کننده</option>{supplierUsers.map(a=><option key={a.id} value={a.id}>#{a.id} · {a.full_name||'بدون نام'} · {a.phone}</option>)}</select>;
     } else if (typeof value === 'boolean') {
       control = <select value={String(value)} onChange={e=>updateValue(e.target.value==='true')}><option value="true">فعال / بله</option><option value="false">غیرفعال / خیر</option></select>;
     } else if (['address','notes'].includes(key)) {
       control = <textarea value={value??''} onChange={e=>updateValue(e.target.value)}/>;
     } else {
       control = <input type={key==='password'?'password':['rating','delivery_days'].includes(key)?'number':'text'} autoComplete={key==='password'?'new-password':undefined} value={value??''} onChange={e=>updateValue(['rating','delivery_days'].includes(key)?Number(e.target.value):e.target.value)}/>;
     }
     return <label key={key}>{fieldLabels[key]||key}{control}</label>;
   })}
   {editError&&<div className="error-box">{editError}</div>}
   {passwordReset&&<div className="panel-note"><b>رمز موقت جدید (فقط همین بار در دسترس قرار می‌گیرد):</b><code dir="ltr">{passwordReset}</code><button type="button" className="table-action" onClick={()=>navigator.clipboard?.writeText(passwordReset)}>کپی رمز</button><small>این رمز را امن به کاربر تحویل دهید و از او بخواهید پس از ورود آن را تغییر دهد.</small></div>}
   <div className="modal-actions">{editor.kind==='user'&&editor.row.id>0&&<button type="button" onClick={resetPassword} disabled={saving}>بازنشانی رمز عبور</button>}<button onClick={()=>setEditor(null)} disabled={saving}>بستن</button><button className="primary" onClick={saveEditor} disabled={saving}>{saving?'در حال ذخیره...':'ذخیره تغییرات'}</button></div>
  </div></Modal>}
 </main>
}

function AdminContentManager({section}){
 const [rows,setRows]=useState([]),[selected,setSelected]=useState(null),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false);
 const [form,setForm]=useState({}),[support,setSupport]=useState({vehicles:[],groups:[],categories:[]}),[imagePreview,setImagePreview]=useState(''),[imageUploading,setImageUploading]=useState(false),[pendingImageFile,setPendingImageFile]=useState(null);
 const editorRef=useRef(null);
 useEffect(()=>()=>{if(imagePreview.startsWith('blob:'))URL.revokeObjectURL(imagePreview)},[imagePreview]);
 const load=async({keepNotice=false}={})=>{if(!keepNotice)setNotice('');const path={catalog:'/admin/content/parts',categories:'/admin/content/categories',brands:'/admin/content/brands',vehicles:'/admin/content/vehicles',texts:'/admin/content/texts'}[section];if(path){try{const data=await api(path);if(section==='catalog'){try{const dashboard=await api('/admin/pricing/dashboard');const byId=Object.fromEntries((dashboard.products||[]).map(item=>[String(item.id),item]));setRows(data.map(row=>({...row,effective_pricing:byId[String(row.id)]||null})));}catch{setRows(data)}}else setRows(data)}catch(e){setNotice(e.message)}}};
 useEffect(()=>{setRows([]);setSelected(null);setForm({});setPendingImageFile(null);setImagePreview('');setNotice('');load();if(['catalog','categories'].includes(section)){Promise.all([api('/admin/content/vehicles'),api('/admin/catalog/groups'),api('/admin/content/categories')]).then(([vehicles,groups,categories])=>setSupport({vehicles,groups,categories})).catch(e=>setNotice(e.message))}},[section]);
 const fields={
  catalog:[['name','نام قطعه'],['image_url','نشانی تصویر'],['oem','کد OEM'],['category','نام دسته‌بندی'],['brand','برند'],['price','قیمت پایه خرده (تومان)'],['compare_at_price','قیمت قبل از تخفیف (اختیاری)'],['pricing_group','گروه قیمت‌گذاری'],['wholesale_price','قیمت عمده (تومان)'],['wholesale_min_qty','حداقل تعداد عمده'],['stock','موجودی'],['warranty','گارانتی'],['manufacturer_country','کشور سازنده'],['authenticity_status','وضعیت اصالت'],['technical_specs','مشخصات فنی'],['description','توضیحات'],['custom_attributes','ویژگی‌های دلخواه (JSON)']],
  categories:[['name','نام دسته'],['image_url','نشانی تصویر'],['slug','شناسه لاتین'],['description','توضیحات'],['sort_order','ترتیب نمایش']],
  brands:[['name','نام برند'],['slug','شناسه لاتین'],['country','کشور سازنده'],['description','توضیحات']],
  vehicles:[['brand','برند خودرو'],['model','مدل'],['image_url','نشانی تصویر'],['year_from','از سال'],['year_to','تا سال'],['engine','موتور'],['trim','تیپ'],['generation','نسل']]
 };
 const start=async row=>{setPendingImageFile(null);setSelected(row||null);setImagePreview(row?.image_url||'');setNotice('');let values=row?{...row}:{price_on_request:false,price_mode:'FIXED',discount_type:'PERCENT',discount_value:10,compare_at_price:'',pricing_group:'',wholesale_price:'',wholesale_min_qty:1,sales_mode:'BOTH',cart_enabled:true,cart_disabled_reason:'',vehicle_ids:[],group_ids:[],custom_attributes:'{}'};if(row&&section==='catalog'){try{const rel=await api('/admin/catalog/parts/'+row.id+'/relations');values={...values,...rel,custom_attributes:JSON.stringify(rel.custom_attributes||{},null,2)}}catch(e){setNotice(e.message)}try{const pricing=await api('/admin/pricing/parts/'+row.id);const mode=pricing.policy_mode||pricing.price_mode||'FIXED';values={...values,price:String(pricing.policy_price??row.price??''),price_mode:mode,discount_type:pricing.policy_discount_type||'PERCENT',discount_value:pricing.policy_discount_value??10,pricing_effective:pricing,pricing_load_failed:false,pricing_initial:{price:String(pricing.policy_price??row.price??''),compare_at_price:String(row.compare_at_price??''),price_mode:mode,discount_type:pricing.policy_discount_type||'PERCENT',discount_value:String(pricing.policy_discount_value??10)}}}catch(e){values={...values,pricing_load_failed:true};setNotice('وضعیت فعلی قیمت‌گذاری بارگذاری نشد؛ برای جلوگیری از بازنویسی ناخواسته، ابتدا دوباره ویرایش را باز کنید. '+e.message)}if(typeof values.custom_attributes!=='string')values.custom_attributes=JSON.stringify(values.custom_attributes||{},null,2)}if(row)requestAnimationFrame(()=>editorRef.current?.scrollIntoView({behavior:'smooth',block:'start'}));setForm(values)};
 const change=(k,v)=>setForm(x=>({...x,[k]:v}));
 const save=async e=>{e.preventDefault();if(imageUploading){setNotice('لطفاً تا پایان آپلود تصویر صبر کنید.');return}setBusy(true);setNotice('');try{
  const path=section==='catalog'?'/admin/content/parts':section==='categories'?'/admin/content/categories':section==='vehicles'?'/admin/content/vehicles':section==='brands'?'/admin/content/brands':'';
  if(section==='catalog'&&selected&&form.pricing_load_failed)throw new Error('وضعیت قیمت‌گذاری فعلی در دسترس نیست؛ ویرایش را دوباره باز کنید.');
  const pricingInitial=form.pricing_initial||{};
  const pricingChanged=!!selected&&(['price','compare_at_price','price_mode','discount_type','discount_value'].some(key=>String(key==='price_mode'?form[key]??'FIXED':form[key]??'')!==String(pricingInitial[key]??'')));
  const payload={...form};if(['catalog','categories','vehicles'].includes(section)){let imageUrl=String(form.image_url||'').trim();if(pendingImageFile){setImageUploading(true);try{imageUrl=await uploadImageFile(pendingImageFile);setForm(current=>({...current,image_url:imageUrl}));setImagePreview(imageUrl);setPendingImageFile(null)}catch(uploadError){throw new Error('تصویر هنوز روی سرور بارگذاری نشده است: '+uploadError.message)}finally{setImageUploading(false)}}payload.image_url=imageUrl;}
  if(section==='catalog'){payload.cart_enabled=form.cart_enabled!==false;payload.cart_disabled_reason=String(form.cart_disabled_reason||'').trim();if(!payload.cart_enabled&&!payload.cart_disabled_reason)throw new Error('برای غیرفعال‌کردن سبد خرید، دلیل قابل نمایش به مشتری را وارد کنید.');}
  delete payload.pricing_initial;delete payload.pricing_effective;delete payload.pricing_load_failed;delete payload.discount_type;delete payload.discount_value;
  if(section==='catalog'){try{payload.custom_attributes=JSON.parse(form.custom_attributes||'{}')}catch{throw new Error('ویژگی‌های دلخواه باید JSON معتبر باشند')}payload.vehicle_ids=(form.vehicle_ids||[]).map(Number);payload.group_ids=(form.group_ids||[]).map(Number);payload.category_id=form.category_id?Number(form.category_id):null;payload.wholesale_price=form.wholesale_price===''?null:Number(form.wholesale_price);payload.wholesale_min_qty=Math.max(1,Number(form.wholesale_min_qty)||1);payload.sales_mode=form.sales_mode||'BOTH';}
  if(section==='categories')payload.parent_id=form.parent_id?Number(form.parent_id):null;
  const method=selected?'PUT':'POST',url=selected?path+'/'+selected.id:path;
  if(section==='catalog'&&selected){delete payload.price;delete payload.price_on_request;delete payload.price_mode;delete payload.compare_at_price;}
  if(section==='catalog'&&!selected)payload.price_on_request=form.price_mode==='CALL';
  const saved=await api(url,{method,body:JSON.stringify(payload)});
  const partId=selected?.id||saved?.id;
  if(['catalog','categories','vehicles'].includes(section)&&payload.image_url){const checkRows=await api(path);const persisted=Array.isArray(checkRows)?checkRows.find(item=>String(item.id)===String(partId)):null;if(!persisted||String(persisted.image_url||'').trim()!==payload.image_url)throw new Error('اطلاعات ذخیره شد اما نشانی تصویر در پاسخ پایگاه داده تأیید نشد؛ تصویر ثبت نهایی نشده است. دوباره تلاش کنید.');}
  let pricingResult=null;
  if(section==='catalog'&&partId&&(pricingChanged||(!selected&&form.price_mode!=='FIXED'))){
   pricingResult=await api('/admin/pricing/parts/'+partId,{method:'PUT',body:JSON.stringify({price_mode:form.price_mode||'FIXED',price:Number(form.price||0),compare_at_price:form.compare_at_price===''?null:Number(form.compare_at_price),pricing_group:form.pricing_group||'',discount_type:form.discount_type||'PERCENT',discount_value:form.discount_value===''?null:Number(form.discount_value)})});
   const verified=await api('/admin/pricing/parts/'+partId);
   const expectedMode=form.price_mode||'FIXED';
   if(verified.policy_mode!==expectedMode)throw new Error('درخواست ذخیره شد اما وضعیت مؤثر قیمت با انتخاب شما یکسان نیست؛ صفحه را تازه‌سازی کنید یا با پشتیبانی تماس بگیرید.');
   if(expectedMode==='FIXED'&&Math.abs(Number(verified.price)-Number(form.price||0))>0.02)throw new Error('نوع قیمت‌گذاری ثبت شد اما مبلغ نهایی تأیید نشد؛ دوباره ذخیره کنید.');
  }
  await load({keepNotice:true});setSelected(null);setForm({});
  setNotice(section==='catalog'?(pricingResult?'قیمت و نوع قیمت‌گذاری محصول با موفقیت ذخیره و دوباره بررسی شد.':'مشخصات محصول با موفقیت ذخیره شد.'):'تغییرات با موفقیت ذخیره شد.');
 }catch(e){setNotice(e.message)}finally{setBusy(false)}};
 const visibilityKey=section==='catalog'?'active':'is_active';

 const setVisibility=async row=>{const visible=row[visibilityKey]!==false;const path={catalog:'/admin/content/parts',categories:'/admin/content/categories',brands:'/admin/content/brands',vehicles:'/admin/content/vehicles'}[section];if(!path)return;try{await api(path+'/'+row.id,{method:'PUT',body:JSON.stringify({[visibilityKey]:!visible})});await load({keepNotice:true});setNotice(visible?'از سایت پنهان شد':'دوباره در سایت فعال شد')}catch(e){setNotice(e.message)}};

 const saveText=async row=>{try{await api('/admin/content/texts',{method:'PUT',body:JSON.stringify(row)});setNotice('محتوا ذخیره شد');load()}catch(e){setNotice(e.message)}};
 const deleteText=async id=>{try{await api('/admin/content/texts/'+id,{method:'DELETE'});setNotice('محتوا حذف شد');load()}catch(e){setNotice(e.message)}};
 const uploadImageFile=async file=>{if(!file)throw new Error('فایلی برای بارگذاری انتخاب نشده است.');const data=new FormData();data.append('file',file);const token=localStorage.getItem('access_token');const res=await fetch(API+'/admin/content/media',{method:'POST',headers:token?{Authorization:'Bearer '+token}:{},body:data});let result={};try{result=await res.json()}catch{}if(!res.ok)throw new Error(result.detail||'بارگذاری تصویر ناموفق بود.');if(!result.url)throw new Error('سرور نشانی تصویر بارگذاری‌شده را برنگرداند.');return result.url};
 const upload=async e=>{const file=e.target.files?.[0];if(!file)return;try{const url=await uploadImageFile(file);setNotice('تصویر با موفقیت بارگذاری شد؛ برای ثبت نهایی، دکمه ذخیره را بزنید.');return url}catch(err){setNotice(err.message);return ''}};
 const titles={catalog:'مدیریت کامل کاتالوگ قطعات',categories:'مدیریت دسته‌بندی‌ها',brands:'مدیریت برندهای قطعات',vehicles:'مدیریت خودروها',texts:'ویرایش متون سایت',media:'کتابخانه تصاویر'};
 const multiSelect=(key,label,options,render)=> <label key={key}>{label}<select multiple value={(form[key]||[]).map(String)} onChange={e=>change(key,Array.from(e.target.selectedOptions).map(o=>o.value))} style={{minHeight:110}}>{options.map(x=><option key={x.id} value={x.id}>{render(x)}</option>)}</select><small>برای انتخاب چند مورد، کلید Ctrl یا Command را نگه دارید.</small></label>;
 return <div className="table-card admin-content-manager" dir="rtl">
  <div className="dash-card-head"><h3>{titles[section]}</h3><span className="live-pill">{rows.length} رکورد</span></div>
  {notice&&<p className="panel-note">{notice}</p>}
  {section==='media'&&<div className="admin-edit-form"><p>تصویر را بارگذاری کنید؛ نشانی تصویر پس از بارگذاری برای استفاده در محتوای سایت در دسترس قرار می‌گیرد.</p><input type="file" accept="image/png,image/jpeg,image/webp,image/gif" onChange={upload}/><small>حداکثر ۸ مگابایت؛ JPG، PNG، WEBP یا GIF</small></div>}
  {section==='texts'&&<SitePageContentEditor rows={rows} form={form} change={change} saveText={saveText} deleteText={deleteText} upload={upload} notice={notice}/>}
  {fields[section]&&<><button className="primary" onClick={()=>start(null)}>افزودن مورد جدید</button><form className="admin-edit-form" ref={editorRef} onSubmit={save}>
    <div className="modal-actions admin-form-actions"><button type="button" onClick={()=>start(null)}>انصراف</button><button className="primary" disabled={busy||imageUploading}>{imageUploading?'در حال آپلود تصویر…':busy?'در حال ذخیره...':'ذخیره'}</button></div>
   {section==='catalog'&&<div className="price-mode-control"><strong>نوع قیمت‌گذاری مؤثر محصول</strong><label><select value={form.price_mode||'FIXED'} onChange={e=>change('price_mode',e.target.value)}><option value="FIXED">قیمت مشخص</option><option value="CALL">تماس بگیرید</option><option value="UNANNOUNCED">قیمت اعلام نشده</option><option value="DISCOUNT">اعمال تخفیف</option></select></label>{form.price_mode==='DISCOUNT'&&<><label>نوع تخفیف<select value={form.discount_type||'PERCENT'} onChange={e=>change('discount_type',e.target.value)}><option value="PERCENT">درصدی</option><option value="FIXED">مبلغ ثابت (تومان)</option></select></label><label>{form.discount_type==='FIXED'?'مبلغ تخفیف (تومان)':'درصد تخفیف'}<input type="number" min="0.01" step="0.01" max={form.discount_type==='PERCENT'?100:undefined} required value={form.discount_value??10} onChange={e=>change('discount_value',e.target.value)}/></label></>}{form.pricing_effective&&<small>وضعیت فعلی: {({FIXED:'قیمت مشخص',CALL:'تماس بگیرید',UNANNOUNCED:'قیمت اعلام نشده',DISCOUNT:'تخفیف'})[form.pricing_effective.policy_mode]||'قیمت پایه'} · دامنه: {({PART:'محصول',GROUP:'گروه',CATEGORY:'دسته',ALL:'کل محصولات',DIRECT:'مقدار مستقیم محصول'})[form.pricing_effective.policy_scope_type]||'—'}{form.pricing_effective.policy_id?' · قانون '+form.pricing_effective.policy_id:''}</small>}</div>}
   {fields[section].map(([key,label])=><label key={key}>{label}
    {key==='authenticity_status'?<select value={form[key]||'UNKNOWN'} onChange={e=>change(key,e.target.value)}>{[['UNKNOWN','نیازمند بررسی'],['VERIFIED_GENUINE','اصل و تأییدشده'],['BRAND_NEW','نو'],['AFTERMARKET','افترمارکت'],['REFURBISHED','بازسازی‌شده'],['COUNTERFEIT_SUSPECTED','مشکوک به تقلب']].map(([v,t])=><option key={v} value={v}>{t}</option>)}</select>
    :key==='image_url'?<><input type="text" value={form[key]??''} onChange={e=>{change(key,e.target.value);setImagePreview(e.target.value)}} placeholder="نشانی تصویر یا مسیر بارگذاری"/><input type="file" accept="image/png,image/jpeg,image/webp,image/gif" onChange={async e=>{const file=e.target.files?.[0];if(!file)return;const localUrl=URL.createObjectURL(file);setPendingImageFile(file);setImagePreview(localUrl);setImageUploading(true);setNotice('پیش‌نمایش آماده است؛ در حال بارگذاری تصویر…');try{const url=await uploadImageFile(file);setForm(current=>({...current,image_url:url}));setImagePreview(url);setPendingImageFile(null);setNotice('آپلود انجام شد؛ تصویر آماده ذخیره نهایی است.')}catch(err){setNotice('پیش‌نمایش حفظ شد اما آپلود کامل نشد؛ با زدن ذخیره دوباره تلاش می‌کنیم. '+err.message)}finally{setImageUploading(false);e.target.value=''}}}/>{imagePreview&&<div className="admin-image-preview"><img src={imagePreview} alt="پیش‌نمایش تصویر انتخاب‌شده"/><span>{imageUploading?'در حال آپلود تصویر…':'پیش‌نمایش تصویر؛ برای ثبت در پایگاه داده دکمه ذخیره را بزنید.'}</span></div>}</>
    :['description','technical_specs','custom_attributes'].includes(key)?<textarea rows={key==='technical_specs'||key==='custom_attributes'?4:3} value={form[key]??(key==='custom_attributes'?'{}':'')} onChange={e=>change(key,e.target.value)}/>
    :<input type={['price','compare_at_price','wholesale_price','wholesale_min_qty','stock','sort_order','year_from','year_to'].includes(key)?'number':'text'} value={form[key]??''} onChange={e=>change(key,e.target.value)}/>}
   </label>)}
   {section==='catalog'&&<>
    <label>دسته‌بندی ساختاری<select value={form.category_id||''} onChange={e=>{const id=e.target.value;const cat=support.categories.find(x=>String(x.id)===id);change('category_id',id);if(cat)change('category',cat.name)}}><option value="">بدون اتصال ساختاری</option>{support.categories.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</select></label>
    {multiSelect('vehicle_ids','سازگاری با خودروها',support.vehicles,x=>x.brand+' '+x.model+(x.trim?' - '+x.trim:''))}
    {multiSelect('group_ids','گروه‌های محصول',support.groups,x=>x.name+' · '+x.group_type)}
    <label>نوع فروش<select value={form.sales_mode||'BOTH'} onChange={e=>change('sales_mode',e.target.value)}><option value="BOTH">عمده و خرده</option><option value="RETAIL_ONLY">فقط خرده</option><option value="WHOLESALE_ONLY">فقط عمده</option></select></label>
   </>}
   {section==='categories'&&<label>دسته مادر<select value={form.parent_id||''} onChange={e=>change('parent_id',e.target.value)}><option value="">دسته اصلی</option>{rows.filter(x=>!selected||x.id!==selected.id).map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</select></label>}
   {section==='catalog'&&<><label className="cart-control-admin"><span>امکان سبد خرید</span><select value={String(form.cart_enabled!==false)} onChange={e=>change('cart_enabled',e.target.value==='true')}><option value="true">فعال (پیش‌فرض)</option><option value="false">غیرفعال</option></select></label>{form.cart_enabled===false&&<label>دلیل عدم فروش (به مشتری نمایش داده می‌شود)<textarea rows={2} maxLength={500} required value={form.cart_disabled_reason||''} onChange={e=>change('cart_disabled_reason',e.target.value)} placeholder="مثلاً: فروش این قطعه فعلاً متوقف شده است؛ برای استعلام تماس بگیرید."/></label>}</>}
    {section==='catalog'&&<label>تأیید سازگاری خودروها<select value={String(!!form.fitment_verified)} onChange={e=>change('fitment_verified',e.target.value==='true')}><option value="false">در انتظار تأیید فنی</option><option value="true">تأیید شده</option></select></label>}
   {['catalog','categories','brands','vehicles'].includes(section)&&<label>وضعیت فعالیت در سایت<select value={String((section==='catalog'?form.active:form.is_active)!==false)} onChange={e=>change(section==='catalog'?'active':'is_active',e.target.value==='true')}><option value="true">فعال</option><option value="false">غیرفعال</option></select></label>}

  </form></>}
  {section!=='texts'&&section!=='media'&&<div className="admin-content-list">{rows.map(x=><div className="admin-content-row" key={x.id}>{['catalog','categories','vehicles'].includes(section)&&<div className="admin-content-thumb">{x.image_url?<img src={x.image_url} alt={x.name||x.brand+' '+x.model||'تصویر'} loading="lazy"/>:<span>بدون تصویر</span>}</div>}<div><b>{x.name||x.brand+' '+x.model||x.key}</b><small>{x.oem||x.slug||x.country||x.description||('شناسه '+x.id)}{section==='catalog'?' · '+(x.effective_pricing?(({FIXED:'قیمت مشخص',CALL:'تماس بگیرید',UNANNOUNCED:'قیمت اعلام نشده'})[x.effective_pricing.price_mode]||'تخفیف'):(x.price_on_request?'تماس بگیرید':money(x.price))):''}{section==='categories'&&x.parent_id?' · زیرمجموعه '+(rows.find(y=>y.id===x.parent_id)?.name||'دسته دیگر'):''}</small></div><div className="admin-row-actions">{section==='catalog'&&<button className="table-action pricing-status-action" onClick={()=>start(x)}>قیمت‌گذاری: {x.effective_pricing?(({FIXED:'مشخص',CALL:'تماس',UNANNOUNCED:'اعلام‌نشده'})[x.effective_pricing.price_mode]||'تخفیف'):(x.price_on_request?'تماس':'پایه')}</button>}{fields[section]&&<button className="table-action" onClick={()=>start(x)}>ویرایش</button>}{['catalog','categories','brands','vehicles'].includes(section)&&<button className="table-action" onClick={()=>setVisibility(x)}>{(section==='catalog'?x.active:x.is_active)===false?'فعال‌سازی':'غیرفعال‌سازی'}</button>}</div></div>)}</div>}
 </div>
}



function SitePageContentEditor({rows,form,change,saveText,deleteText,upload,notice}){
 const [page,setPage]=useState('home');
 const [sectionName,setSectionName]=useState('hero');
 const [field,setField]=useState('title');
 const [selectedSection,setSelectedSection]=useState('hero');
 const [drafts,setDrafts]=useState({});
 const pageNames={home:'صفحه اصلی',catalog:'کاتالوگ',suppliers:'تأمین‌کنندگان',hunter:'شکار بهترین پیشنهاد',rfqs:'استعلام‌ها',warranty:'اصالت و ضمانت',symptoms:'قطعه‌یابی با شرح مشکل',academy:'آکادمی قطعات',dashboard:'پنل کاربری',footer:'پاورقی و تماس',global:'بخش‌های عمومی'};
 const knownSections={
  home:{hero:'بنر اصلی',vehicles:'گالری خودروها',categories:'دسته‌بندی‌ها',parts:'قطعات منتخب',suppliers:'شبکه تأمین‌کنندگان'},
  catalog:{header:'عنوان و معرفی',filters:'فیلترها',results:'فهرست قطعات',empty:'حالت بدون نتیجه'},
  suppliers:{header:'عنوان و معرفی',network:'معرفی شبکه',list:'فهرست تأمین‌کنندگان',empty:'حالت بدون نتیجه'},
  dashboard:{header:'سربرگ پنل',overview:'نمای کلی',profile:'اطلاعات کاربر'},
  footer:{about:'معرفی',platform:'پیوندهای پلتفرم',contact:'راه‌های ارتباطی',contact_phone:'شماره تماس سایت',infrastructure:'زیرساخت'},
  hunter:{header:'سربرگ شکار پیشنهاد',filters:'فیلترها',results:'نتایج پیشنهادها',empty:'حالت بدون نتیجه'},rfqs:{header:'عنوان و معرفی',form:'فرم استعلام',status:'وضعیت استعلام'},warranty:{header:'عنوان و معرفی',details:'جزئیات اصالت و ضمانت'},symptoms:{header:'عنوان و معرفی',guide:'راهنمای عیب‌یابی',results:'قطعات پیشنهادی'},academy:{header:'عنوان و معرفی',articles:'مقالات آموزشی'},global:{header:'سربرگ سایت',navigation:'منوی اصلی',messages:'پیام‌ها',notifications:'اعلان‌ها'}
 };
 const pageRows=rows.filter(x=>(String(x.key||'').split('.')[0]||'global')===page);
 const grouped=pageRows.reduce((acc,row)=>{const bits=String(row.key||'').split('.');const group=bits.length>1?bits[1]:'عمومی';(acc[group]??=[]).push(row);return acc},{});
 const sections={...(knownSections[page]||{})};
 Object.keys(grouped).forEach(k=>{if(!sections[k])sections[k]=k});
 const selectedRows=grouped[selectedSection]||[];
 const saveDraft=async row=>{await saveText({key:row.key,value:drafts[row.key]??row.value??''});setDrafts(v=>{const n={...v};delete n[row.key];return n})};
 const add=async()=>{const key=[page,sectionName.trim(),field.trim()].filter(Boolean).join('.');if(!sectionName.trim()||!field.trim())return;await saveText({key,value:form.value||''});change('value','');setSelectedSection(sectionName.trim())};
 const addImage=async(key,event)=>{const url=await upload(event);if(url){setDrafts(v=>({...v,[key]:url}));await saveText({key,value:url})}};
 return <div className="site-page-content-editor">
  <p className="panel-note">صفحه و سپس بخش موردنظر را انتخاب کنید. محتوای ثبت‌شده همان بخش در پایین در دسترس قرار می‌گیرد و قابل ویرایش است. برای افزودن فیلد، نام بخش و فیلد را وارد کنید.</p>
  <div className="site-content-toolbar">
   <label>صفحه سایت<select value={page} onChange={e=>{setPage(e.target.value);setSelectedSection(Object.keys(knownSections[e.target.value]||{})[0]||'عمومی')}}>{Object.entries(pageNames).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
   <label>بخش سایت<select value={selectedSection} onChange={e=>setSelectedSection(e.target.value)}>{Object.entries(sections).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
  </div>
  <div className="site-content-selected">
   <h4>{sections[selectedSection]||selectedSection} — {pageNames[page]}</h4>
   {selectedRows.length?selectedRows.map(row=><div className="site-content-entry" key={row.id}>
    <div><b>{row.key.split('.').slice(2).join('.')||row.key}</b><small>{row.key}</small></div>
    <textarea aria-label={'محتوای '+row.key} value={drafts[row.key]??row.value??''} onChange={e=>setDrafts(v=>({...v,[row.key]:e.target.value}))}/>
    <div className="admin-row-actions"><button className="table-action" type="button" onClick={()=>saveDraft(row)}>ذخیره تغییر</button><button className="table-action danger" type="button" onClick={async()=>{if(!confirm('این محتوا حذف شود؟'))return;await deleteText(row.id);setDrafts(v=>{const n={...v};delete n[row.key];return n})}}>حذف</button><label className="table-action">بارگذاری تصویر<input type="file" accept="image/png,image/jpeg,image/webp,image/gif" hidden onChange={e=>addImage(row.key,e)}/></label>{/^https?:\/\//i.test(String(drafts[row.key]??row.value??''))&&<img className="site-content-preview" src={drafts[row.key]??row.value} alt="تصویر کوچک تصویر"/>}</div>
   </div>):<div className="empty-mini">برای این بخش هنوز محتوایی ثبت نشده است. از فرم پایین، فیلد موردنظر را اضافه کنید.</div>}
  </div>
  <details className="site-content-add"><summary>افزودن محتوای جدید به این بخش</summary>
   <div className="site-content-toolbar">
    <label>نام بخش<input value={sectionName} onChange={e=>setSectionName(e.target.value)} placeholder="مثلاً hero یا banner"/></label>
    <label>نام فیلد<input value={field} onChange={e=>setField(e.target.value)} placeholder="مثلاً title، description یا image"/></label>
   </div>
   <label>محتوای اولیه<textarea value={form.value||''} onChange={e=>change('value',e.target.value)} placeholder="متن یا نشانی تصویر"/></label>
   <button className="primary" type="button" onClick={add}>افزودن فیلد به صفحه</button>
  </details>
 </div>
}
function AdminOrderTracking({rows=[]}){
 const [values,setValues]=useState({});
 const update=(id,key,value)=>setValues(x=>({...x,[id]:{...x[id],[key]:value}}));
 const submit=async row=>{const x=values[row.id]||{};try{await api('/admin/orders/'+row.id+'/tracking',{method:'POST',body:JSON.stringify({status:x.status||'PROCESSING',title:x.title||'به‌روزرسانی وضعیت سفارش',description:x.description||'',carrier:x.carrier||'',tracking_code:x.tracking_code||''})});window.alert('رویداد رهگیری ثبت شد.')}catch(e){window.alert(e.message)}};
 return <div className="table-card"><h3>ثبت رویداد رهگیری سفارش</h3>{rows.map(row=><article className="admin-return-row" key={row.id}><b>سفارش #{row.id} · کاربر #{row.user_id} · {money(row.total)}</b><div><select value={values[row.id]?.status||'PROCESSING'} onChange={e=>update(row.id,'status',e.target.value)}><option value="CONFIRMED">تأیید سفارش</option><option value="PROCESSING">در حال پردازش</option><option value="PACKED">بسته‌بندی شد</option><option value="SHIPPED">ارسال شد</option><option value="IN_TRANSIT">در مسیر</option><option value="OUT_FOR_DELIVERY">در حال توزیع</option><option value="DELIVERED">تحویل شد</option><option value="CANCELLED">لغو شد</option></select><input value={values[row.id]?.carrier||''} onChange={e=>update(row.id,'carrier',e.target.value)} placeholder="شرکت حمل"/><input value={values[row.id]?.tracking_code||''} onChange={e=>update(row.id,'tracking_code',e.target.value)} placeholder="کد رهگیری"/><input value={values[row.id]?.description||''} onChange={e=>update(row.id,'description',e.target.value)} placeholder="توضیحات رویداد"/><button className="primary" onClick={()=>submit(row)}>ثبت رویداد</button></div></article>)}</div>
}
function AdminVinRequests({rows=[],vehicles=[]}){
 const [states,setStates]=useState({});
 const save=async row=>{const x=states[row.id]||{};try{await api('/admin/vin/requests/'+row.id,{method:'PUT',body:JSON.stringify({status:x.status||row.status,vehicle_id:x.vehicle_id||row.vehicle_id||null,admin_note:x.note??row.admin_note??''})});window.location.reload()}catch(e){window.alert(e.message)}};
 return <div className="table-card"><h3>درخواست‌های شناسایی VIN</h3>{rows.map(row=><article className="admin-return-row" key={row.id}><b>#{row.id} · {row.customer_name} · {row.vin}</b><span>{row.brand_hint} {row.model_hint} · {row.model_year||'سال نامشخص'}</span><div><select value={states[row.id]?.status||row.status} onChange={e=>setStates(x=>({...x,[row.id]:{...x[row.id],status:e.target.value}}))}><option value="PENDING_VERIFICATION">در انتظار بررسی</option><option value="MATCHED">تطبیق شد</option><option value="NOT_COVERED">خارج از پوشش</option><option value="REJECTED">رد شد</option></select><select value={states[row.id]?.vehicle_id||row.vehicle_id||''} onChange={e=>setStates(x=>({...x,[row.id]:{...x[row.id],vehicle_id:e.target.value}}))}><option value="">انتخاب خودرو برای تطبیق</option>{vehicles.map(v=><option key={v.id} value={v.id}>{v.brand} {v.model}</option>)}</select><input value={states[row.id]?.note??row.admin_note??''} onChange={e=>setStates(x=>({...x,[row.id]:{...x[row.id],note:e.target.value}}))} placeholder="یادداشت بررسی"/><button className="primary" onClick={()=>save(row)}>ثبت نتیجه</button></div></article>)}{!rows.length&&<Empty title="درخواست VIN وجود ندارد" text="درخواست‌های کاربران در این بخش در دسترس قرار می‌گیرند."/>}</div>
}
function AdminWorkshops({rows=[],onChanged=()=>{}}){
 const toggle=async row=>{try{await api('/admin/workshops/'+row.id,{method:'PUT',body:JSON.stringify({verified:!row.verified})});await onChanged()}catch(e){window.alert(e.message)}};
 return <div className="table-card"><h3>احراز هویت تعمیرگاه‌ها</h3>{rows.map(row=><article className="admin-return-row" key={row.id}><b>{row.name} · {row.city}</b><span>{row.owner_name} · {row.phone} · کاربر #{row.owner_user_id}</span><p>{row.address}</p><button className={row.verified?'table-action danger':'primary'} onClick={()=>toggle(row)}>{row.verified?'لغو تأیید':'تأیید تعمیرگاه'}</button></article>)}{!rows.length&&<Empty title="تعمیرگاهی ثبت نشده" text="پروفایل‌های جدید پس از ثبت در اینجا دیده می‌شوند."/>}</div>
}
function AdminReturns({rows=[],onChanged=()=>{}}){
 const [notes,setNotes]=useState({}),[statuses,setStatuses]=useState({});
 const update=async row=>{try{await api('/admin/returns/'+row.id,{method:'PUT',body:JSON.stringify({status:statuses[row.id]||row.status,admin_note:notes[row.id]??row.admin_note??''})});await onChanged()}catch(e){window.alert(e.message)}};
 return <div className="table-card"><h3>درخواست‌های مرجوعی</h3>{rows.map(row=><article className="admin-return-row" key={row.id}><b>درخواست #{row.id} · سفارش #{row.order_id} · کاربر #{row.user_id}</b><span>{row.reason} · تعداد {row.quantity}</span><p>{row.description}</p><div><select value={statuses[row.id]||row.status} onChange={e=>setStatuses(x=>({...x,[row.id]:e.target.value}))}><option value="REQUESTED">در انتظار بررسی</option><option value="APPROVED">تأیید</option><option value="REJECTED">رد</option><option value="RECEIVED">کالا دریافت شد</option><option value="REFUNDED">وجه مسترد شد</option></select><input value={notes[row.id]??row.admin_note??''} onChange={e=>setNotes(x=>({...x,[row.id]:e.target.value}))} placeholder="یادداشت مدیر"/><button className="primary" onClick={()=>update(row)}>ذخیره</button></div></article>)}{!rows.length&&<Empty title="درخواست مرجوعی وجود ندارد" text="درخواست‌های جدید اینجا در دسترس قرار می‌گیرند."/>}</div>
}
function PartDiagramManager({parts=[]}){
 const [partId,setPartId]=useState(''),[title,setTitle]=useState('نمای انفجاری قطعه'),[imageUrl,setImageUrl]=useState(''),[instructions,setInstructions]=useState(''),[markers,setMarkers]=useState('[]'),[verified,setVerified]=useState(false),[busy,setBusy]=useState(false),[message,setMessage]=useState('');
 const save=async e=>{e.preventDefault();setBusy(true);setMessage('');try{const parsed=JSON.parse(markers);await api('/admin/parts/'+partId+'/diagram',{method:'POST',body:JSON.stringify({title,image_url:imageUrl,instructions,markers:parsed,verified})});setMessage('نقشه ثبت شد.')}catch(e){setMessage(e.message||'ساختار نقاط باید JSON معتبر باشد.')}finally{setBusy(false)}};
 return <form className="table-card feature-form" onSubmit={save}><h3>ثبت نقشه انفجاری قطعه</h3><label>قطعه<select required value={partId} onChange={e=>setPartId(e.target.value)}><option value="">انتخاب قطعه</option>{parts.map(p=><option key={p.id} value={p.id}>{p.name} · {p.oem}</option>)}</select></label><label>عنوان نقشه<input value={title} onChange={e=>setTitle(e.target.value)}/></label><label>آدرس تصویر نقشه<input required value={imageUrl} onChange={e=>setImageUrl(e.target.value)} placeholder="/uploads/diagram.webp"/></label><label>توضیحات نصب<textarea value={instructions} onChange={e=>setInstructions(e.target.value)}/></label><label>نقاط شماره‌گذاری‌شده (JSON)<textarea rows="4" value={markers} onChange={e=>setMarkers(e.target.value)}/></label><label className="inline-check"><input type="checkbox" checked={verified} onChange={e=>setVerified(e.target.checked)}/> مشاهده عمومی پس از تأیید</label><button className="primary" disabled={busy||!partId}>{busy?'در حال ذخیره...':'ثبت نقشه'}</button>{message&&<p>{message}</p>}</form>
}
function SupplierWarrantyManager({parts=[]}){
 const [partId,setPartId]=useState(''),[serial,setSerial]=useState(''),[days,setDays]=useState(365),[note,setNote]=useState(''),[result,setResult]=useState(null),[error,setError]=useState('');
 const submit=async e=>{e.preventDefault();setError('');setResult(null);try{setResult(await api('/warranties',{method:'POST',body:JSON.stringify({part_id:Number(partId),serial_number:serial,warranty_days:Number(days),note})}))}catch(e){setError(e.message)}};
 return <form className="table-card feature-form" onSubmit={submit}><h3>صدور شناسنامه ضمانت قطعه</h3><p className="panel-note">برای هر قطعه یک شماره سریال یکتا ثبت کنید. کد اعتبارسنجی به مشتری داده می‌شود.</p><label>قطعه<select required value={partId} onChange={e=>setPartId(e.target.value)}><option value="">انتخاب قطعه</option>{parts.map(p=><option key={p.id} value={p.id}>{p.name} · {p.oem}</option>)}</select></label><label>شماره سریال یکتا<input required minLength="4" value={serial} onChange={e=>setSerial(e.target.value)}/></label><label>مدت ضمانت (روز)<input type="number" min="0" max="3650" value={days} onChange={e=>setDays(e.target.value)}/></label><label>توضیحات ضمانت<input value={note} onChange={e=>setNote(e.target.value)}/></label><button className="primary">صدور کد ضمانت</button>{error&&<p className="error-box">{error}</p>}{result&&<div className="feature-result"><b>کد ضمانت صادر شد</b><code>{result.verification_code}</code><p>این کد را به مشتری تحویل دهید.</p></div>}</form>
}
function ImageRequestAdminCard({row,onSaved=()=>{}}){
 const [status,setStatus]=useState(row.status||'PENDING_REVIEW'),[note,setNote]=useState(row.admin_note||''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const save=async()=>{setBusy(true);setError('');try{await api('/parts/image-identify/admin/'+row.id,{method:'PUT',body:JSON.stringify({status,admin_note:note})});await onSaved()}catch(e){setError(e.message||'ذخیره وضعیت انجام نشد')}finally{setBusy(false)}};
 return <article className="table-card image-request-card"><a href={row.image_url} target="_blank" rel="noopener noreferrer"><img src={row.image_url} alt="عکس قطعه ارسالی مشتری"/></a><div className="image-request-info"><b>درخواست #{row.id} · {row.customer_name}</b><small>{row.customer_phone} · {row.created_at?new Date(row.created_at).toLocaleString('fa-IR'):'—'}</small><p>{row.description||'بدون توضیح تکمیلی'}</p><div className="image-request-actions"><select value={status} onChange={e=>setStatus(e.target.value)}><option value="PENDING_REVIEW">در انتظار بررسی</option><option value="IDENTIFIED">شناسایی شد</option><option value="UNIDENTIFIED">قابل شناسایی نبود</option><option value="CLOSED">بسته شد</option></select><input value={note} onChange={e=>setNote(e.target.value)} placeholder="نتیجه بررسی یا نام قطعه شناسایی‌شده"/><button className="primary" onClick={save} disabled={busy}>{busy?'در حال ذخیره...':'ثبت نتیجه بررسی'}</button></div>{error&&<p className="error-box">{error}</p>}</div></article>
}
function AdminTable({title,columns,rows}){return <div className="table-card admin-table-wrap"><div className="dash-card-head"><h3>{title}</h3><span className="live-pill">{new Intl.NumberFormat('fa-IR').format(rows.length)} رکورد</span></div>{rows.length?<div className="data-table"><table><thead><tr>{columns.map(c=><th key={c}>{c}</th>)}</tr></thead><tbody>{rows.map((r,i)=><tr key={i}>{r.map((v,j)=><td key={j}>{v}</td>)}</tr>)}</tbody></table></div>:<div className="empty-mini">رکوردی برای مشاهده وجود ندارد.</div>}</div>}
function InfoPanel({title,icon:Icon,items}){return <div className="table-card info-panel"><span className="modal-icon"><Icon/></span><h3>{title}</h3><div className="info-items">{items.map((x,i)=><div key={i}><I.CheckCircle2/>{x}</div>)}</div></div>}


function ChatAdminManagement({setToast}){
 const [settings,setSettings]=useState(null),[conversations,setConversations]=useState([]),[selected,setSelected]=useState(null),[transcript,setTranscript]=useState([]),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const load=async()=>{setBusy(true);setError('');try{setSettings(await api('/messages/admin/settings'))}catch(e){setError(e.message)}finally{setBusy(false)}};
 useEffect(()=>{load()},[]);
 const save=async()=>{if(!settings)return;setBusy(true);setError('');try{const value=await api('/messages/admin/settings',{method:'PUT',body:JSON.stringify(settings)});setSettings(value);setToast('تنظیمات پیام‌رسان ذخیره شد.')}catch(e){setError(e.message)}finally{setBusy(false)}};
 const loadConversations=async()=>{setBusy(true);setError('');try{const value=await api('/messages/admin/conversations');setConversations(Array.isArray(value)?value:[]);setSelected(null);setTranscript([])}catch(e){setError(e.message)}finally{setBusy(false)}};
 const openConversation=async id=>{setBusy(true);setError('');try{const value=await api('/messages/admin/conversations/'+id);setSelected(id);setTranscript(Array.isArray(value)?value:[])}catch(e){setError(e.message)}finally{setBusy(false)}};
 return <div className="chat-admin-workspace" dir="rtl">
  <section className="table-card chat-admin-panel"><div className="dash-card-head"><div><h3>تنظیمات پیام‌رسان</h3><small>مدیریت قابلیت‌ها و سطح دسترسی نظارتی، فقط در پنل مدیریت.</small></div></div>
   {settings&&<div className="chat-admin-controls">
    <label>حداکثر حجم تصویر (مگابایت)<input type="number" min="0.001" max="25" step="0.5" value={(settings.max_image_bytes/1048576).toFixed(2)} onChange={e=>setSettings(x=>({...x,max_image_bytes:Math.max(1024,Math.min(25*1048576,Math.round(Number(e.target.value||0)*1048576)))}))}/></label>
    <label><input type="checkbox" checked={!!settings.allow_edit} onChange={e=>setSettings(x=>({...x,allow_edit:e.target.checked}))}/> اجازهٔ ویرایش پیام توسط فرستنده</label>
    <label><input type="checkbox" checked={!!settings.allow_delete} onChange={e=>setSettings(x=>({...x,allow_delete:e.target.checked}))}/> اجازهٔ حذف پیام توسط فرستنده</label>
    <label><input type="checkbox" checked={!!settings.admin_review_enabled} onChange={e=>setSettings(x=>({...x,admin_review_enabled:e.target.checked}))}/> اجازهٔ مشاهدهٔ محتوای گفتگوها توسط مدیر</label>
   </div>}
   <div className="chat-admin-actions"><button type="button" className="primary" disabled={!settings||busy} onClick={save}>ذخیره تنظیمات</button><button type="button" className="toolbar-btn" disabled={!settings?.admin_review_enabled||busy} onClick={loadConversations}>بارگذاری گفتگوها</button></div>
   {settings&&!settings.admin_review_enabled&&<p className="panel-note">بازبینی گفتگوها خاموش است. در صورت فعال‌سازی، مشاهدهٔ گفتگوها در گزارش حسابرسی مدیر ثبت می‌شود.</p>}
  </section>
  {settings?.admin_review_enabled&&<section className="table-card chat-admin-panel"><div className="dash-card-head"><div><h3>گفتگوها و رسیدگی</h3><small>دسترسی مدیر به محتوا فقط با ثبت رویداد حسابرسی.</small></div><span className="live-pill">{conversations.length} گفتگو</span></div>
   <div className="chat-admin-review">{conversations.map(c=><button type="button" key={c.id} className="toolbar-btn" onClick={()=>openConversation(c.id)}>گفتگوی #{c.id} · {(Array.isArray(c.members)?c.members:[]).map(m=>m?.name||'کاربر').join(' و ')}</button>)}</div>
   {selected&&<div className="chat-admin-transcript"><b>محتوای گفتگوی #{selected}</b>{transcript.map(m=><article key={m.id}><small>کاربر #{m.sender_id} · {m.created_at?new Date(m.created_at).toLocaleString('fa-IR'):''}</small><p>{m.deleted?'[پیام حذف‌شده]':m.message_type==='text'?m.body:m.message_type==='gif'?'[GIF متحرک]':'[تصویر]'}</p></article>)}</div>}
   {!conversations.length&&<p className="empty-mini">برای مشاهده، فهرست گفتگوها را بارگذاری کنید.</p>}
  </section>}
  {error&&<p className="error-box" role="alert">{error}</p>}{busy&&<p className="panel-note">در حال دریافت اطلاعات...</p>}
 </div>
}

function Messages({messages,setMessages,user,setToast,go}){
 const [selected,setSelected]=useState(messages[0]?.id),[rows,setRows]=useState([]),[body,setBody]=useState(''),[sending,setSending]=useState(false);
 const [mobileList,setMobileList]=useState(true);
 const [showNew,setShowNew]=useState(false),[query,setQuery]=useState(''),[results,setResults]=useState([]),[searching,setSearching]=useState(false),[starting,setStarting]=useState(false),[searchError,setSearchError]=useState('');
 const [background,setBackground]=useState('default'),[chatSettings,setChatSettings]=useState({max_image_bytes:5242880,allow_edit:false,allow_delete:false}),[mediaBusy,setMediaBusy]=useState(false);
 const editMessage=async row=>{const value=window.prompt('متن جدید پیام را وارد کنید:',row.body||'');if(value===null||!value.trim())return;try{await api('/messages/conversations/'+selected+'/messages/'+row.id,{method:'PUT',body:JSON.stringify({body:value.trim()})});const data=await api('/messages/conversations/'+selected);setRows(Array.isArray(data)?data:[])}catch(e){setToast(e.message)}};
 const deleteMessage=async row=>{if(!window.confirm('این پیام حذف شود؟'))return;try{await api('/messages/conversations/'+selected+'/messages/'+row.id,{method:'DELETE'});const data=await api('/messages/conversations/'+selected);setRows(Array.isArray(data)?data:[])}catch(e){setToast(e.message)}};
 const refreshInbox=async(preferred)=>{const data=await api('/messages/inbox');if(Array.isArray(data)){setMessages(data);if(preferred)setSelected(preferred);else if(!selected&&data[0])setSelected(data[0].id)}};
 useEffect(()=>{api('/messages/settings').then(setChatSettings).catch(()=>{});api('/messages/preferences').then(x=>setBackground(x.background||'default')).catch(()=>{})},[]);
 useEffect(()=>{if(!selected){setRows([]);return}let alive=true;const load=()=>api('/messages/conversations/'+selected).then(data=>{if(alive)setRows(Array.isArray(data)?data:[])});load().catch(e=>alive&&setToast(e.message));const timer=setInterval(()=>{load().catch(()=>{})},3000);return()=>{alive=false;clearInterval(timer)}},[selected]);
 useEffect(()=>{if(!selected&&messages[0])setSelected(messages[0].id)},[messages,selected]);
 useEffect(()=>{const q=query.trim();if(q.length<1){setResults([]);setSearchError('');setSearching(false);return}let cancelled=false;const controller=new AbortController();const timer=setTimeout(async()=>{setSearching(true);setSearchError('');try{const data=await api('/messages/users/search?q='+encodeURIComponent(q),{signal:controller.signal});if(!cancelled){if(!Array.isArray(data))throw new Error('پاسخ جست‌وجوی سرور معتبر نیست.');setResults(data)}}catch(error){if(!cancelled&&error.name!=='AbortError'){setResults([]);setSearchError(error.message||'جست‌وجو انجام نشد.')}}finally{if(!cancelled)setSearching(false)}},300);return()=>{cancelled=true;clearTimeout(timer);controller.abort()}},[query]);
 const searchUsers=e=>{e?.preventDefault?.();setQuery(value=>value.trim())};
 const startChat=async target=>{if(starting)return;setStarting(true);try{const result=await api('/messages/send',{method:'POST',body:JSON.stringify({recipient_user_id:target.id,subject:'گفتگوی خصوصی',body:'سلام'})});await refreshInbox(result.conversation_id);setRows(await api('/messages/conversations/'+result.conversation_id));setBody('');setShowNew(false);setMobileList(false);setQuery('');setResults([]);setToast('گفتگوی خصوصی ایجاد شد.')}catch(error){setToast(error.message)}finally{setStarting(false)}};
 const pickPhoneContact=async()=>{try{if(!('contacts'in navigator)||!navigator.contacts?.select){setToast('انتخاب مستقیم دفترچه تلفن در این دستگاه پشتیبانی نمی‌شود؛ می‌توانید شماره یا شناسه را جستجو کنید.');return}const contacts=await navigator.contacts.select(['name','tel'],{multiple:false});const contact=contacts?.[0];const phone=contact?.tel?.[0]?.replace(/[^0-9+]/g,'');if(!phone)return;setSearchError('');setResults([]);setQuery(phone)}catch(error){if(error?.name!=='AbortError')setToast('دسترسی به مخاطبین انجام نشد. شماره یا شناسه را دستی جستجو کنید.')}};
 const send=async()=>{if(!body.trim()||sending)return;if(!selected){setToast('ابتدا یک گفتگو را انتخاب یا ایجاد کنید.');return}setSending(true);try{await api('/messages/conversations/'+selected+'/reply',{method:'POST',body:JSON.stringify({body:body.trim(),message_type:'text'})});setBody('');const r=await api('/messages/conversations/'+selected);setRows(Array.isArray(r)?r:[]);await refreshInbox(selected)}catch(e){setToast(e.message)}finally{setSending(false)}};
 const uploadMedia=async file=>{if(!file||!selected)return;setMediaBusy(true);try{const form=new FormData();form.append('file',file);const uploaded=await api('/messages/upload',{method:'POST',body:form});await api('/messages/conversations/'+selected+'/reply',{method:'POST',body:JSON.stringify({body:'',message_type:uploaded.message_type,media_url:uploaded.url})});const data=await api('/messages/conversations/'+selected);setRows(Array.isArray(data)?data:[]);await refreshInbox(selected);setToast(uploaded.message_type==='gif'?'GIF متحرک ارسال شد.':'تصویر ارسال شد.')}catch(e){setToast(e.message)}finally{setMediaBusy(false)}};
 const chooseBackground=async value=>{setBackground(value);try{await api('/messages/preferences',{method:'PUT',body:JSON.stringify({background:value})})}catch(e){setToast(e.message)}};
 const active=messages.find(x=>x.id===selected);
 const mediaBase=API.replace(/\/api\/v1\/?$/,'');
 const bgClass='chat-body chat-bg-'+background;
 return <main className="container page inbox"><div className="page-title"><div><span className="eyebrow">STATOUR MESSENGER</span><h1>پیام‌رسان استاتور</h1><p>جستجوی اعضا بر اساس نام، موبایل، نقش یا شناسهٔ کاربر و شروع گفتگوی خصوصی.</p></div><div className="notification-page-actions"><span className="live-pill"><i/> LIVE</span><button type="button" className="primary" onClick={()=>setShowNew(v=>!v)}><I.UserPlus/> گفتگوی جدید</button></div></div>
{showNew&&<section className="table-card" style={{padding:18,marginBottom:18}}><div className="dash-card-head"><div><h3>یافتن افراد در استاتور</h3><small>نام، نام کاربری، شماره موبایل یا شناسه عددی کاربر را وارد کنید.</small></div><button type="button" className="table-action" onClick={()=>setShowNew(false)}>بستن</button></div><form onSubmit={searchUsers} style={{display:'flex',gap:8,flexWrap:'wrap',marginTop:12}}><input value={query} onChange={e=>{setQuery(e.target.value);setSearchError('');setResults([])}} placeholder="نام، موبایل، نقش یا شناسه کاربر (ID)" aria-label="جستجوی اعضا" style={{flex:'1 1 240px',minWidth:0}}/><button className="primary" disabled={searching||query.trim().length<1}>{searching?'در حال جستجو...':'جستجو'}</button><button type="button" className="toolbar-btn" onClick={pickPhoneContact}><I.Contact/> انتخاب از مخاطبین</button></form>{searchError&&<p className="messenger-search-error" role="alert">{searchError}</p>}<div className="collection-items messenger-search-results" style={{marginTop:12}}>{results.map(person=><div key={person.id} style={{display:'flex',alignItems:'center',justifyContent:'space-between',gap:12}}><span><b>{person.full_name}</b><small>{person.username?'@'+person.username+' · ':''}موبایل: {person.phone_masked||'—'} · شناسه: {person.id} · {roleMeta[person.role]?.label||person.role}{person.city?' · '+person.city:''}</small></span><button type="button" className="primary" disabled={starting} onClick={()=>startChat(person)}><I.MessageCircle/> پیام</button></div>)}{!results.length&&query.trim().length>=1&&!searching&&!searchError&&<p className="empty-mini">کاربری با این عبارت پیدا نشد. املای نام یا نام کاربری را بررسی کنید.</p>}</div><small>حریم خصوصی: شماره تلفن کاربران در نتایج نمایش داده نمی‌شود؛ فقط حساب‌های فعال قابل جستجو هستند.</small></section>}
 <div className={"inbox-layout "+(mobileList?"mobile-list-view":"mobile-chat-view")}><aside className="conversation-list"><div className="inbox-head"><div className="inbox-head-title"><b>گفتگوها</b><span>{messages.length}</span></div><button type="button" className="inbox-new-chat" onClick={()=>setShowNew(v=>!v)}><I.UserPlus size={17}/><span>گفتگوی جدید</span></button></div>{messages.map(m=><button type="button" className={selected===m.id?'selected':''} key={m.id} onClick={()=>{setSelected(m.id);setMobileList(false)}}><div className="conv-avatar"><span>{(m.other_user_name||'؟').trim().slice(0,1)}</span></div><div className="conversation-preview"><b>{m.other_user_name}</b><small>{m.subject||'گفتگوی خصوصی'}</small><p>{m.last_message||'برای شروع گفتگو پیام بفرستید'}</p></div><time>{(m.last_message_at||m.updated_at||m.created_at)?new Date(m.last_message_at||m.updated_at||m.created_at).toLocaleTimeString('fa-IR',{hour:'2-digit',minute:'2-digit'}):''}</time>{m.unread_count>0&&<em>{m.unread_count}</em>}</button>)}{!messages.length&&<div className="empty-mini">هنوز گفتگویی ندارید. از گزینه «گفتگوی جدید» افراد را پیدا کنید.</div>}</aside><section className="chat"><div className="chat-head"><div><button type="button" className="chat-back" onClick={()=>setMobileList(true)} aria-label="بازگشت به گفتگوها"><I.ArrowRight/></button><span className="conv-avatar"><span>{(active?.other_user_name||'؟').trim().slice(0,1)}</span></span><div><b>{active?.other_user_name||'گفتگوی خصوصی'}</b><small>{active?.subject||'یک گفتگو را انتخاب کنید یا گفتگوی جدید بسازید'}</small></div></div><label className="chat-background-picker">پس‌زمینه <select value={background} onChange={e=>chooseBackground(e.target.value)}><option value="default">پیش‌فرض</option><option value="mint">سبز روشن</option><option value="blue">آبی</option><option value="lavender">بنفش</option><option value="dark">تیره</option><option value="rose">صورتی</option></select></label></div><div className={bgClass}>{rows.map(r=><div key={r.id} className={'bubble '+(r.sender_id===user?.id?'mine':'')}>{r.deleted?<p>این پیام حذف شده است.</p>:r.message_type==='image'||r.message_type==='gif'?<img src={mediaBase+r.media_url} alt={r.message_type==='gif'?'GIF متحرک':'تصویر ارسال‌شده'} style={{display:'block',maxWidth:'min(100%,320px)',maxHeight:320,borderRadius:12}}/>:<p>{r.body}</p>}<small>{new Date(r.created_at).toLocaleTimeString('fa-IR',{hour:'2-digit',minute:'2-digit'})}{r.edited_at?' · ویرایش‌شده':''}{r.sender_id===user?.id&&<span className={'message-receipt '+(r.read_at||r.is_read?'is-read':r.delivered_at?'is-delivered':'is-sent')} aria-label={r.read_at||r.is_read?'خوانده‌شده':r.delivered_at?'تحویل‌شده':'ارسال‌شده'}>{r.read_at||r.is_read?'✓✓':r.delivered_at?'✓✓':'✓'}</span>}</small>{r.sender_id===user?.id&&!r.deleted&&<div className="chat-message-actions">{chatSettings.allow_edit&&r.message_type==='text'&&<button type="button" onClick={()=>editMessage(r)}>ویرایش</button>}{chatSettings.allow_delete&&<button type="button" onClick={()=>deleteMessage(r)}>حذف</button>}</div>}</div>)}{!rows.length&&<Empty title={selected?'هنوز پیامی در این گفتگو نیست':'گفتگو را انتخاب کنید'} text={selected?'پیام خود را در کادر پایین بنویسید.':'با گزینه گفتگوی جدید، هر عضو استاتور را پیدا کنید.'}/>}</div><div className="composer"><textarea value={body} onChange={e=>setBody(e.target.value)} placeholder={selected?'پیام خود را بنویسید...':'ابتدا یک گفتگو انتخاب یا ایجاد کنید'} onFocus={e=>{if(window.Capacitor?.isNativePlatform?.())setTimeout(()=>e.target.scrollIntoView({block:'nearest',behavior:'smooth'}),120)}} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();send()}}} disabled={!selected||sending||mediaBusy} aria-label="متن پیام" autoComplete="off" autoCorrect="on" spellCheck={true} inputMode="text" enterKeyHint="send"/><button type="button" className="primary" onClick={send} disabled={!selected||!body.trim()||sending||mediaBusy}><I.Send/> {sending?'در حال ارسال...':'ارسال'}</button>{mediaBusy&&<small>در حال بارگذاری تصویر… (حداکثر {Math.round(chatSettings.max_image_bytes/1024)} کیلوبایت)</small>}</div></section></div></main>
}
function Notifications({data,setNotifications,setUnread,go}){const unreadCount=data.filter(n=>!n.is_read).length;const markOne=async id=>{try{await api('/notifications/'+id+'/read',{method:'POST'});setNotifications(rows=>rows.map(n=>n.id===id?{...n,is_read:true}:n));setUnread?.(count=>Math.max(0,count-1));}catch(e){}};const markAll=async()=>{if(!unreadCount)return;try{await api('/notifications/read-all',{method:'POST'});setNotifications(rows=>rows.map(n=>({...n,is_read:true})));setUnread?.(0);}catch(e){}};return <main className="container page"><div className="page-title notification-page-title"><div><span className="eyebrow">NOTIFICATION CENTER</span><h1>مرکز اعلان‌ها</h1><p>اعلان‌های سیستمی، پیام‌ها و وضعیت‌های مهم حساب.</p></div><div className="notification-page-actions"><button type="button" className="toolbar-btn" onClick={()=>go('marketing-preferences')}><I.Settings/> تنظیمات پیشنهادها</button><button type="button" className="toolbar-btn" onClick={()=>go('dashboard')}><I.ArrowRight/> بازگشت به داشبورد</button><button type="button" className="primary" disabled={!unreadCount} onClick={markAll}>خواندن همه اعلان‌ها ({unreadCount})</button></div></div><div className="notification-list">{data.map(n=><article className={n.is_read?'read':''} key={n.id}><span><I.Bell/></span><div><b>{n.title}</b><div className="notification-rich-body" dangerouslySetInnerHTML={{__html:safeNotificationHtml(n.body)}}/><small>{new Date(n.created_at).toLocaleString('fa-IR')}</small></div><button type="button" disabled={n.is_read} onClick={()=>markOne(n.id)}>{n.is_read?'خوانده شده':'خوانده شد'}</button></article>)}{!data.length&&<Empty title="اعلانی نیست" text="وقتی پیام یا رویداد جدیدی داشته باشید اینجا در دسترس قرار می‌گیرد."/>}</div></main>}
function AuthModal({close,success,native=false}){
 const [method,setMethod]=useState('phone'),[phase,setPhase]=useState('phone'),[role,setRole]=useState('CUSTOMER');
 const [form,setForm]=useState({phone:'',code:'',full_name:'',email:'',username:'',password:'',identifier:''});
 const [loading,setLoading]=useState(false),[err,setErr]=useState(''),[showPassword,setShowPassword]=useState(false),[termsAccepted,setTermsAccepted]=useState(false),[showTerms,setShowTerms]=useState(false),[otpExpiresIn,setOtpExpiresIn]=useState(0),[resendIn,setResendIn]=useState(0);
 const [siteTerms,setSiteTerms]=useState('');
 useEffect(()=>{api('/site-content').then(data=>setSiteTerms(String(data?.['legal.terms.body']||''))).catch(()=>{})},[]);
 const termsLink=<button type="button" className="terms-inline-link" onClick={e=>{e.preventDefault();e.stopPropagation();setShowTerms(true)}}>قوانین و مقررات</button>;
 useEffect(()=>{if(!showTerms)return;const onKeyDown=e=>{if(e.key==='Escape')setShowTerms(false)};window.addEventListener('keydown',onKeyDown);return()=>window.removeEventListener('keydown',onKeyDown)},[showTerms]);
 const startSmsConsent=()=>{if(!native||!Capacitor.isNativePlatform())return;try{SmsUserConsent.startListening().then(({message})=>{const code=String(message||'').match(/(?:^|\D)(\d{6})(?:\D|$)/)?.[1];if(code){change('code',code)}}).catch(()=>{})}catch{}};
 const change=(key,value)=>setForm(x=>({...x,[key]:value}));
 const finish=async result=>{if(native&&Capacitor.isNativePlatform())SmsUserConsent.stopListening().catch(()=>{});localStorage.setItem('access_token',result.access_token);localStorage.setItem('refresh_token',result.refresh_token);const u=await api('/auth/me');success(u)};
 const sendCode=async e=>{e?.preventDefault?.();if(native&&!termsAccepted){setErr('برای دریافت کد، ابتدا شرایط و قوانین سایت را بپذیرید.');return}startSmsConsent();setLoading(true);setErr('');try{const result=await api('/auth/send-otp',{method:'POST',body:JSON.stringify({phone:form.phone})});setOtpExpiresIn(result.expires_in||300);setResendIn(60);setPhase('code')}catch(e){if(native&&Capacitor.isNativePlatform())SmsUserConsent.stopListening().catch(()=>{});setErr(e.message)}finally{setLoading(false)}};
  const resendCode=async()=>{if(resendIn>0||loading)return;startSmsConsent();setLoading(true);setErr('');try{const result=await api('/auth/send-otp',{method:'POST',body:JSON.stringify({phone:form.phone})});setOtpExpiresIn(result.expires_in||300);setResendIn(60);setForm(x=>({...x,code:''}));setErr('کد جدید ارسال شد.')}catch(e){if(native&&Capacitor.isNativePlatform())SmsUserConsent.stopListening().catch(()=>{});setErr(e.message)}finally{setLoading(false)}};
 const verifyCode=async e=>{e.preventDefault();setLoading(true);setErr('');try{const result=await api('/auth/verify-otp',{method:'POST',body:JSON.stringify({phone:form.phone,code:form.code})});if(result.needs_registration){setPhase('profile');return}await finish(result)}catch(e){setErr(e.message)}finally{setLoading(false)}};
 const finishPhoneRegistration=async e=>{e.preventDefault();setLoading(true);setErr('');try{const result=await api('/auth/verify-otp',{method:'POST',body:JSON.stringify({phone:form.phone,code:form.code,full_name:form.full_name,role})});await finish(result)}catch(e){setErr(e.message)}finally{setLoading(false)}};
 const passwordSubmit=async e=>{e.preventDefault();setLoading(true);setErr('');try{const result=phase==='register'?await api('/auth/register',{method:'POST',body:JSON.stringify({phone:form.phone,full_name:form.full_name,email:form.email,username:form.username||undefined,password:form.password,role})}):await api('/auth/login',{method:'POST',body:JSON.stringify({phone:form.identifier,password:form.password})});await finish(result)}catch(e){setErr(e.message)}finally{setLoading(false)}};
 const requestReset=async e=>{e.preventDefault();setLoading(true);setErr('');try{await api('/auth/password-reset/request',{method:'POST',body:JSON.stringify({phone:form.phone})});setPhase('reset-code')}catch(e){setErr(e.message)}finally{setLoading(false)}};
 const confirmReset=async e=>{e.preventDefault();setLoading(true);setErr('');try{await api('/auth/password-reset/confirm',{method:'POST',body:JSON.stringify({phone:form.phone,code:form.code,new_password:form.password})});change('identifier',form.phone);setPhase('login');setErr('رمز عبور تغییر کرد؛ اکنون با رمز جدید وارد شوید.')}catch(e){setErr(e.message)}finally{setLoading(false)}};
 const roleChoices=[['CUSTOMER','مشتری',I.UserRound],['WORKSHOP','تعمیرکار',I.Wrench],['SHOPKEEPER','مغازه‌دار',I.Store],['SUPPLIER','تأمین‌کننده',I.Package]];
 return <Modal close={close}><div className={`auth-modal${native?' auth-modal-native':''}`}><div className="auth-side"><span className="brand-mark"><img src="/images/statour-mark.svg" alt="لوگوی استاتور" width="72" height="72"/></span><span className="eyebrow">STATOUR</span><h2>به استاتور خوش آمدید</h2><p>برای ادامه و استفاده از خدمات هوشمند جستجو و تأمین قطعات خودرو، وارد حساب کاربری خود شوید.</p><div className="auth-points"><span><I.ShieldCheck/> ورود امن و محافظت‌شده</span><span><I.MessageCircle/> ورود با کد پیامکی</span><span><I.Smartphone/> دسترسی به خدمات استاتور</span></div></div><div className="auth-form">{native&&<div className="auth-mobile-brand" style={{display:"flex",alignItems:"center",justifyContent:"center",gap:"12px",margin:"0 auto 22px",textAlign:"right"}}><img src="/images/statour-mark.svg" alt="لوگوی استاتور" width="58" height="58"/><div><strong style={{display:"block",fontSize:"22px",color:"#243940"}}>استاتور</strong><span style={{fontSize:"12px",color:"#667780"}}>به استاتور خوش آمدید</span></div></div>}{!native&&<button className="close" onClick={close}><I.X/></button>}
 <div className="tabs"><button type="button" className={method==='phone'?'active':''} onClick={()=>{setMethod('phone');setPhase('phone');setErr('')}}>ورود با موبایل</button><button type="button" className={method==='email'?'active':''} onClick={()=>{setMethod('email');setPhase('login');setErr('')}}>ایمیل و رمز</button><button type="button" className={method==='username'?'active':''} onClick={()=>{setMethod('username');setPhase('login');setErr('')}}>نام کاربری</button></div>
 <h2>{method==='phone'?(phase==='phone'?'شماره موبایل':phase==='code'?'کد پیامکی':'تکمیل ثبت‌نام'):phase==='register'?'ثبت‌نام با ایمیل':'ورود به حساب'}</h2>
 {method==='phone'&&phase==='phone'&&<form onSubmit={sendCode}><label>شماره تلفن همراه<input required value={form.phone} onChange={e=>change('phone',e.target.value)} placeholder="09xxxxxxxxx" inputMode="tel"/></label>{native&&<label className="auth-terms-check"><input type="checkbox" checked={termsAccepted} onChange={e=>setTermsAccepted(e.target.checked)}/><span>با {termsLink} و سیاست حریم خصوصی موافقم.</span></label>}{err&&<div className="error-box">{err}</div>}<button className="primary full" disabled={loading||(native&&!termsAccepted)}>{loading?'در حال ارسال...':'دریافت کد پیامکی'}</button>{native&&<p className="auth-sms-hint">کد تأیید تا ۵ دقیقه معتبر است. پس از دریافت پیامک، اندروید برای خواندن همان پیام از شما اجازه می‌گیرد؛ در صورت عدم تأیید، کد را دستی وارد کنید.</p>}</form>}
 {method==='phone'&&phase==='code'&&<form onSubmit={verifyCode}><label>کد تأیید ۶ رقمی<input required value={form.code} onChange={e=>change('code',e.target.value.replace(/[^0-9]/g,'').slice(0,6))} inputMode="numeric" autoComplete="one-time-code"/></label><div className="otp-timers"><span>اعتبار کد: <b>{timeLabel(otpExpiresIn)}</b></span><span>ارسال مجدد: <b>{resendIn>0?timeLabel(resendIn):'آماده ارسال'}</b></span></div><div className="otp-actions"><button type="button" className="table-action" onClick={()=>{setPhase('phone');setErr('')}}>اصلاح شماره</button><button type="button" className="table-action" disabled={loading||resendIn>0} onClick={resendCode}>{loading?'در حال ارسال...':resendIn>0?`ارسال مجدد (${timeLabel(resendIn)})`:'ارسال مجدد کد'}</button></div>{otpExpiresIn===0&&<div className="error-box">زمان اعتبار کد تمام شده است؛ کد جدید درخواست کنید.</div>}{err&&<div className="error-box">{err}</div>}<button className="primary full" disabled={loading||form.code.length!==6||otpExpiresIn===0}>{loading?'در حال بررسی...':'تأیید و ورود'}</button></form>}
 {method==='phone'&&phase==='profile'&&<form onSubmit={finishPhoneRegistration}><label>نام و نام خانوادگی<input required minLength="2" value={form.full_name} onChange={e=>change('full_name',e.target.value)}/></label><div className="role-select">{roleChoices.map(([r,t,Icon])=><button type="button" className={role===r?'selected':''} onClick={()=>setRole(r)} key={r}><Icon/><b>{t}</b></button>)}</div><label>کد تأیید<input required value={form.code} onChange={e=>change('code',e.target.value.replace(/[^0-9]/g,'').slice(0,6))} inputMode="numeric"/></label><div className="otp-timers"><span>اعتبار کد: <b>{timeLabel(otpExpiresIn)}</b></span><span>ارسال مجدد: <b>{resendIn>0?timeLabel(resendIn):'آماده ارسال'}</b></span></div>{err&&<div className="error-box">{err}</div>}<button className="primary full" disabled={loading||otpExpiresIn===0}>{loading?'در حال ثبت‌نام...':'تکمیل ثبت‌نام'}</button>{resendIn===0&&<button type="button" className="table-action" disabled={loading} onClick={resendCode}>ارسال مجدد کد</button>}</form>}
 {method!=='phone'&&<><div className="auth-mode-switch"><button type="button" className={phase==='login'?'active':''} onClick={()=>setPhase('login')}>ورود</button>{method==='email'&&<button type="button" className={phase==='register'?'active':''} onClick={()=>setPhase('register')}>ثبت‌نام با ایمیل</button>}</div>{!phase.startsWith('reset-')&&<form onSubmit={passwordSubmit}>
 {phase==='register'&&<><label>نام و نام خانوادگی<input required value={form.full_name} onChange={e=>change('full_name',e.target.value)}/></label><label>شماره موبایل تماس<input required value={form.phone} onChange={e=>change('phone',e.target.value)} placeholder="09xxxxxxxxx"/></label><label>ایمیل<input type="email" required value={form.email} onChange={e=>change('email',e.target.value)}/></label><label>نام کاربری اختیاری<input value={form.username} onChange={e=>change('username',e.target.value)}/></label><div className="role-select">{roleChoices.map(([r,t,Icon])=><button type="button" className={role===r?'selected':''} onClick={()=>setRole(r)} key={r}><Icon/><b>{t}</b></button>)}</div></>}
 {phase==='login'&&<label>{method==='email'?'ایمیل یا شماره موبایل':'نام کاربری یا شماره موبایل'}<input required value={form.identifier} onChange={e=>change('identifier',e.target.value)}/></label>}
 <label>رمز عبور<div className="password-input-wrap"><input required type={showPassword?'text':'password'} value={form.password} onChange={e=>change('password',e.target.value)} autoComplete={phase==='login'?'current-password':'new-password'}/><button type="button" className="password-visibility-toggle" onClick={()=>setShowPassword(v=>!v)}>{showPassword?'مخفی کردن':'مشاهده'}</button></div></label>
 {err&&<div className="error-box">{err}</div>}<button className="primary full" disabled={loading}>{loading?'در حال پردازش...':phase==='login'?'ورود امن':'ایجاد حساب با ایمیل'}</button></form>}
 {phase==='login'&&<button type="button" className="table-action" onClick={()=>{setErr('');setPhase('reset-request')}}>فراموشی رمز عبور؟</button>}
 {phase==='reset-request'&&<form onSubmit={requestReset}><p>شماره موبایل ثبت‌شده در حساب را وارد کنید تا کد بازیابی ارسال شود.</p><label>شماره موبایل<input required value={form.phone} onChange={e=>change('phone',e.target.value)} placeholder="09xxxxxxxxx" inputMode="tel"/></label>{err&&<div className="error-box">{err}</div>}<button className="primary full" disabled={loading}>{loading?'در حال ارسال...':'ارسال کد بازیابی'}</button><button type="button" className="table-action" onClick={()=>{setPhase('login');setErr('')}}>بازگشت به ورود</button></form>}
 {phase==='reset-code'&&<form onSubmit={confirmReset}><label>کد بازیابی ۶ رقمی<input required value={form.code} onChange={e=>change('code',e.target.value.replace(/[^0-9]/g,'').slice(0,6))} inputMode="numeric"/></label><label>رمز عبور جدید<input required minLength="8" type="password" value={form.password} onChange={e=>change('password',e.target.value)} autoComplete="new-password"/></label>{err&&<div className="error-box">{err}</div>}<button className="primary full" disabled={loading||form.code.length!==6}>{loading?'در حال ذخیره...':'تغییر رمز عبور'}</button><button type="button" className="table-action" onClick={()=>{setPhase('reset-request');setErr('')}}>ارسال مجدد کد</button></form>}
 </>}
 <small className="terms">با ادامه، {termsLink} و سیاست حریم خصوصی پلتفرم را می‌پذیرید.</small>{showTerms&&<div className="terms-dialog-backdrop" role="presentation" onMouseDown={e=>{if(e.target===e.currentTarget)setShowTerms(false)}}><section className="terms-dialog" role="dialog" aria-modal="true" aria-labelledby="statour-terms-title" dir="rtl"><header><div><span className="eyebrow">STATOUR</span><h2 id="statour-terms-title">قوانین و مقررات استفاده از استاتور</h2><p>آخرین به‌روزرسانی: ۵ دی ۱۴۰۵</p></div><button type="button" className="close" aria-label="بستن قوانین" onClick={()=>setShowTerms(false)}><I.X/></button></header><div className="terms-dialog-body">{siteTerms?<div style={{whiteSpace:"pre-wrap"}}>{siteTerms}</div>:<><p><strong>لطفاً پیش از استفاده از خدمات استاتور، این مقررات را با دقت مطالعه کنید.</strong> ایجاد حساب، ورود و ادامه استفاده از خدمات به معنی مطالعه و پذیرش این مقررات و سیاست حریم خصوصی است.</p><h3>۱. تعاریف و دامنه خدمات</h3><p>«استاتور» بستر دیجیتال جستجو، معرفی، استعلام و تسهیل ارتباط میان خریداران، تعمیرکاران، فروشگاه‌ها و تأمین‌کنندگان قطعات و خدمات خودرو است. «کاربر» هر شخصی است که از وب‌سایت یا اپلیکیشن استفاده می‌کند. برخی کالاها و پیشنهادها توسط فروشندگان مستقل ارائه می‌شوند.</p><h3>۲. شرایط ایجاد حساب و مسئولیت اطلاعات</h3><ul><li>کاربر باید اطلاعات صحیح، کامل و به‌روز ارائه کند و در صورت تغییر، آن‌ها را اصلاح نماید.</li><li>استفاده از خدمات برای اشخاصی مجاز است که مطابق قوانین محل استفاده، اهلیت و اختیار لازم را دارند.</li><li>حفاظت از رمز عبور، کد یک‌بارمصرف و ابزارهای دسترسی بر عهده کاربر است؛ هر فعالیت انجام‌شده از طریق حساب، تا زمان اعلام و بررسی سوءاستفاده، به حساب مربوط منتسب خواهد بود.</li><li>ایجاد حساب جعلی، جعل هویت، ارائه اطلاعات گمراه‌کننده یا استفاده از حساب دیگران بدون مجوز ممنوع است.</li></ul><h3>۳. استفاده مجاز از سامانه</h3><p>کاربر متعهد است از سامانه برای مقاصد قانونی استفاده کند و از هرگونه اقدام مختل‌کننده، دسترسی غیرمجاز، مهندسی معکوسِ غیرمجاز، انتشار بدافزار، ارسال هرزنامه، استخراج انبوه داده یا نقض حقوق دیگران خودداری نماید.</p><h3>۴. اطلاعات قطعات، قیمت و موجودی</h3><ul><li>اطلاعات فنی، شماره فنی، سازگاری با خودرو، قیمت، موجودی، تصاویر و زمان تحویل ممکن است از سوی فروشنده یا منابع دیگر ارائه شوند و باید پیش از خرید با فروشنده بررسی و تأیید شوند.</li><li>نمایش کالا یا قیمت در سامانه به‌تنهایی تضمین‌کننده موجودی، اصالت، سازگاری یا امکان فروش آن نیست؛ مگر آنکه صراحتاً تعهد دیگری اعلام شده باشد.</li><li>قیمت نهایی، هزینه ارسال، مالیات، شرایط پرداخت و زمان تحویل باید پیش از نهایی‌کردن معامله مشخص شوند.</li><li>کاربر باید پیش از نصب یا استفاده، تناسب قطعه با خودرو و مشخصات اعلامی را با متخصص واجد صلاحیت بررسی کند.</li></ul><h3>۵. نقش فروشندگان و معاملات</h3><p>فروشندگان مستقل مسئول صحت اطلاعات کالا، مجوزهای لازم، اصالت و کیفیت کالای عرضه‌شده، بسته‌بندی، ارسال، صورتحساب، ضمانت و انجام تعهدات فروش خود هستند. در مواردی که استاتور صرفاً بستر معرفی یا ارتباط است، قرارداد خرید میان خریدار و فروشنده منعقد می‌شود. مسئولیت‌های قانونی غیرقابل‌اسقاط استاتور، در هر حال محفوظ است.</p><h3>۶. پرداخت، لغو و بازگشت کالا</h3><p>روش پرداخت، شرایط لغو سفارش، مرجوعی، تعویض و بازپرداخت باید پیش از خرید به کاربر اعلام شود و تابع قوانین لازم‌الاجرای حمایت از مصرف‌کننده و شرایط اعلام‌شده فروشنده است. کاربر نباید اطلاعات کارت بانکی، رمز پویا یا رمزهای محرمانه خود را در پیام‌ها یا برای اشخاص ناشناس ارسال کند.</p><h3>۷. درخواست استعلام و ارتباطات</h3><p>ثبت درخواست استعلام یا ارسال پیام، به معنی پذیرش پیشنهاد، تضمین یافتن کالا یا ایجاد تعهد قطعی برای فروشنده نیست. هر پیشنهاد باید از نظر قیمت، مشخصات، موجودی، زمان تحویل و شرایط ضمانت جداگانه بررسی شود.</p><h3>۸. محتوای کاربران و حقوق مالکیت فکری</h3><p>کاربر مسئول محتوایی است که بارگذاری یا منتشر می‌کند و تضمین می‌نماید حق استفاده از آن را دارد. انتشار محتوای غیرقانونی، ناقض مالکیت فکری، توهین‌آمیز، فریبنده یا حاوی اطلاعات شخصی دیگران بدون مجوز ممنوع است. حقوق نرم‌افزار، نام، نشان و محتوای متعلق به استاتور محفوظ است.</p><h3>۹. حریم خصوصی و امنیت داده‌ها</h3><p>اطلاعات حساب و داده‌های لازم برای ارائه خدمات، پشتیبانی، امنیت، پیشگیری از تقلب و رعایت الزامات قانونی پردازش می‌شوند. دسترسی، نگهداری و اشتراک‌گذاری اطلاعات باید مطابق سیاست حریم خصوصی و قوانین مربوط انجام شود. کاربر باید از ثبت اطلاعات حساس غیرضروری خودداری کند.</p><h3>۱۰. دسترس‌پذیری و محدودیت مسئولیت</h3><p>استاتور برای پایداری و امنیت سامانه تلاش می‌کند، اما دسترسی بدون وقفه یا نبود خطا را تضمین نمی‌کند. اختلال اینترنت، خدمات اشخاص ثالث، تعمیرات و رویدادهای خارج از کنترل متعارف ممکن است بر سرویس اثر بگذارند. هیچ‌یک از مفاد این مقررات، مسئولیت‌هایی را که طبق قانون قابل محدودکردن یا اسقاط نیستند، حذف نمی‌کند.</p><h3>۱۱. تعلیق یا خاتمه دسترسی</h3><p>در صورت نقض مقررات، ظن معقول به تقلب یا سوءاستفاده، تهدید امنیت کاربران یا الزام قانونی، استاتور می‌تواند متناسب با موضوع، دسترسی را محدود یا تعلیق کند و در صورت امکان موضوع را اطلاع دهد. حقوق قانونی کاربر و امکان پیگیری یا اعتراض محفوظ است.</p><h3>۱۲. تغییر مقررات و حل اختلاف</h3><p>ممکن است این مقررات برای انعکاس تغییر خدمات یا الزامات قانونی به‌روزرسانی شوند. نسخه جاری در همین بخش منتشر می‌شود و تاریخ به‌روزرسانی در ابتدای متن درج خواهد شد. تفسیر و اجرای مقررات تابع قوانین لازم‌الاجرای مرجع قضایی صالح است؛ هیچ بندی حقوق آمره مصرف‌کننده را محدود نمی‌کند.</p><h3>۱۳. پشتیبانی و تماس</h3><p>برای پرسش، گزارش تخلف یا درخواست مرتبط با حساب و خدمات، از بخش «تماس با ما» یا مسیرهای پشتیبانی معرفی‌شده در وب‌سایت استاتور استفاده کنید.</p><p className="terms-legal-note">این متن، پیش‌نویس عمومی شرایط استفاده از یک بستر آنلاین است و جایگزین بررسی حقوقی متناسب با شخصیت حقوقی، شیوه پرداخت، فرایند فروش و قوانین محل فعالیت کسب‌وکار نیست.</p></>}</div><footer><button type="button" className="primary" onClick={()=>setShowTerms(false)}>متوجه شدم</button></footer></section></div>}</div></div></Modal>
}
function MessageModal({data,close,setToast}){const [body,setBody]=useState('');const send=async()=>{if(!body.trim())return;try{await api('/messages/send',{method:'POST',body:JSON.stringify({recipient_user_id:data.recipient_user_id,subject:data.subject||'گفتگوی جدید',body})});setToast('پیام ارسال شد و گیرنده اعلان دریافت کرد');close()}catch(e){setToast(e.message)}};return <Modal close={close}><div className="message-modal"><span className="modal-icon"><I.MessageCircle/></span><h2>ارسال پیام</h2><p>پیام داخلی شما برای گیرنده ثبت می‌شود و اعلان فوری ایجاد می‌کند.</p><textarea value={body} onChange={e=>setBody(e.target.value)} placeholder="متن پیام..."/><div className="modal-actions"><button onClick={close}>انصراف</button><button className="primary" onClick={send}><I.Send/> ارسال پیام</button></div></div></Modal>}
function CollectionModal({data,close,openPart}){if(!data)return null;return <Modal close={close}><div className="collection-modal"><span className="eyebrow">RELATED CATALOG</span><h2>{data.title}</h2><h3>قطعات مرتبط ({data.parts.length})</h3>{data.parts.length?<div className="collection-items">{data.parts.map(p=><button key={p.id} onClick={()=>openPart(p)}><b>{p.name}</b><small>{p.oem} · {p.brand}</small></button>)}</div>:<p>قطعهٔ مرتبطی در اطلاعات فعلی ثبت نشده است.</p>}<h3>تأمین‌کنندگان مرتبط ({data.suppliers.length})</h3>{data.suppliers.length?<div className="collection-items">{data.suppliers.map(x=><div key={x.id}><b>{x.name}</b><small>{x.city} · {x.description}</small></div>)}</div>:<p>تأمین‌کنندهٔ مرتبطی در توضیحات ثبت‌شده پیدا نشد.</p>}<div className="modal-actions"><button onClick={close}>بستن</button></div></div></Modal>};function PartModal({part,close,onRfq,addToCart=()=>{},texts={}}){
  const [offers,setOffers]=useState([]),[offersLoading,setOffersLoading]=useState(false),[diagram,setDiagram]=useState(null),[purchaseQty,setPurchaseQty]=useState(1),[watching,setWatching]=useState(false),[watchBusy,setWatchBusy]=useState(false);
  useEffect(()=>{let alive=true;setPurchaseQty(cartMinimumQuantity(part));if(!part?.id){setOffers([]);setDiagram(null);return}setOffersLoading(true);api('/inventory/part/'+part.id).then(rows=>{if(alive)setOffers(Array.isArray(rows)?rows:[])}).catch(()=>{if(alive)setOffers([])}).finally(()=>{if(alive)setOffersLoading(false)});api('/parts/'+part.id+'/diagram').then(x=>{if(alive)setDiagram(x?.available?x:null)}).catch(()=>{if(alive)setDiagram(null)});if(localStorage.getItem('access_token'))api('/marketing/stock-alerts/'+part.id).then(v=>{if(alive)setWatching(!!v.watching)}).catch(()=>{});else setWatching(false);return()=>{alive=false}},[part?.id]);
  if(!part)return null;
  const wholesaleMin=Math.max(1,Number(part.wholesale_min_qty)||1);
  const wholesaleActive=part.wholesale_price!=null&&(part.sales_mode==='WHOLESALE_ONLY'||(part.sales_mode==='BOTH'&&purchaseQty>=wholesaleMin));
  const unitPrice=wholesaleActive?Number(part.wholesale_price):Number(part.price);
  const customAttributes=(()=>{try{const value=JSON.parse(part.custom_attributes||'{}');return value&&typeof value==='object'&&!Array.isArray(value)?Object.entries(value):[]}catch{return[]}})();
  return <Modal close={close}><div className="part-modal">
    <div className="product-image big" role="img" aria-label={part.name} style={{backgroundImage:`url(${part.image_url||partImage(part.category)})`,backgroundSize:"contain",backgroundPosition:"center",backgroundRepeat:"no-repeat"}}/>
    <div><span className="eyebrow">PART DETAIL</span>
      
      <h2>{part.name}</h2><code>{part.oem}</code><p>{part.description}</p>
      <button type="button" className="identity-jump" onClick={()=>document.getElementById('part-identity-card')?.scrollIntoView({behavior:'smooth',block:'start'})}><I.Fingerprint/> مشاهده شناسنامه و اصالت این قطعه <I.ArrowDown/></button>
      <section id="part-identity-card" className="part-identity-card">
        <div className="part-identity-heading"><I.Fingerprint/><div><b>شناسنامه قطعه</b><small>اطلاعات سازنده، مشخصات فنی و اصالت</small></div><span className={part.authenticity_status==='VERIFIED_GENUINE'?'identity-verified':'identity-unverified'}>{part.authenticity_status==='VERIFIED_GENUINE'?'اصالت تأییدشده':part.authenticity_status==='AFTERMARKET'?'تولید متفرقه':part.authenticity_status==='REFURBISHED'?'بازسازی‌شده':part.authenticity_status==='COUNTERFEIT_SUSPECTED'?'مشکوک به تقلب':'نیازمند بررسی'}</span></div>
        <div className="part-identity-grid">
          <span>برند سازنده<b>{part.brand||'ثبت نشده'}</b></span>
          <span>کشور سازنده<b>{part.manufacturer_country||'ثبت نشده'}</b></span>
          <span>کد فنی / OEM<b>{part.oem||'ثبت نشده'}</b></span>
          <span>وضعیت اصالت<b>{part.authenticity_status==='VERIFIED_GENUINE'?'اصل و تأییدشده':part.authenticity_status==='AFTERMARKET'?'افترمارکت':part.authenticity_status==='REFURBISHED'?'بازسازی‌شده':part.authenticity_status==='COUNTERFEIT_SUSPECTED'?'مشکوک به تقلب':'تأیید نشده'}</b></span>
        </div>
        <div className="part-identity-specs"><b>مشخصات فنی</b><p>{part.technical_specs||'مشخصات فنی تکمیلی هنوز ثبت نشده است.'}</p></div>{customAttributes.length>0&&<div className="part-identity-specs"><b>ویژگی‌های محصول</b><div className="part-custom-attributes">{customAttributes.map(([key,value])=><span key={key}>{key}<b>{String(value)}</b></span>)}</div></div>}
        <div className="part-identity-suppliers"><b>اطلاعات تأمین‌کننده</b>{offersLoading?<p>در حال دریافت اطلاعات...</p>:offers.length?offers.map(o=><div key={o.id}><span>{o.supplier_name}<small>{o.city} · {o.verified?'تأمین‌کننده احراز‌شده':'احرازنشده'} · {o.condition==='NEW'?'نو':o.condition==='USED'?'کارکرده':'بازسازی‌شده'}</small></span><span>کد داخلی: {o.sku||'ثبت نشده'}<small>موجودی: {o.stock} · تحویل: {o.delivery_days} روز</small></span></div>):<p>هنوز اطلاعات تأمین‌کننده‌ای برای این قطعه ثبت نشده است.</p>}</div>
        <small className="part-identity-note">وضعیت اصالت فقط در صورت وجود مستندات و تأیید معتبر قابل اتکاست؛ اطلاعات ثبت‌نشده به‌معنای تأیید اصالت نیست.</small>
      </section>
      <div className="detail-grid">
        <span>برند <b>{part.brand}</b></span>
        <span>موجودی <b>{part.stock}</b></span>
        <span>گارانتی <b>{part.warranty}</b></span>
        <span>قیمت <b>{part.price_mode==='CALL'||part.price_on_request?'تماس بگیرید':(part.price_mode==='UNANNOUNCED'&&!hasCartPrice(part))||(!part.price_mode)?(texts['pricing.unannounced_label']||'قیمت اعلام نشده'):part.sales_mode==='WHOLESALE_ONLY'&&part.wholesale_price==null?'قیمت عمده ثبت نشده':(part.sales_mode==='WHOLESALE_ONLY'||Number(part.price)<=0&&part.wholesale_price!=null)?money(part.wholesale_price)+' (عمده)':money(part.price)}</b></span>
      </div>

      {diagram&&<div className="part-exploded-diagram"><h3>{diagram.title}</h3><div className="diagram-stage"><img src={diagram.image_url} alt={diagram.title}/>{diagram.markers?.filter(x=>Number.isFinite(Number(x.x))&&Number.isFinite(Number(x.y))).map((x,i)=><span className="diagram-pin" key={i} style={{left:Number(x.x)+'%',top:Number(x.y)+'%'}} title={x.label||x.name||('جزء '+(i+1))}>{i+1}</span>)}</div>{diagram.instructions&&<p>{diagram.instructions}</p>}{diagram.markers?.length>0&&<ol>{diagram.markers.map((x,i)=><li key={i}>{x.label||x.name||('جزء '+(i+1))}{x.description?' — '+x.description:''}</li>)}</ol>}</div>}{part.price_mode!=='CALL'&&part.price_mode!=='UNANNOUNCED'&&!part.price_on_request&&<div className="part-supplier-offers"><div className="dash-card-head"><h3>موجودی تأمین‌کنندگان</h3><span className="live-pill">{offers.length} پیشنهاد</span></div>{offersLoading?<p>در حال بررسی موجودی فروشندگان...</p>:offers.length?offers.map((offer,index)=><div className="part-offer-row" key={offer.id}><div><b>{offer.supplier_name}</b><small>{offer.city} · {offer.verified?'تأمین‌کننده احراز‌شده':'احرازنشده'} · {offer.condition==='NEW'?'نو':offer.condition==='USED'?'کارکرده':'بازسازی‌شده'}</small><small>موجودی: {offer.stock} · تحویل معمول: {offer.delivery_days} روز</small></div><strong>{money(offer.unit_price)}</strong></div>):<p className="panel-note">هنوز موجودی مستقلی از تأمین‌کنندگان برای این قطعه ثبت نشده است؛ می‌توانید استعلام قیمت بفرستید.</p>}</div>}
      {Number(part.stock)<=0&&<button type="button" className="secondary full" disabled={watchBusy} onClick={async()=>{if(!localStorage.getItem('access_token')){onRfq?.();return}setWatchBusy(true);try{if(watching){await api('/marketing/stock-alerts/'+part.id,{method:'DELETE'});setWatching(false)}else{await api('/marketing/stock-alerts/'+part.id,{method:'POST'});setWatching(true)} }catch(e){window.alert(e.message)}finally{setWatchBusy(false)}}}><I.BellRing/> {watching?'لغو اطلاع‌رسانی موجودی':'وقتی موجود شد به من خبر بده'}</button>}
      {(part.price_mode==='UNANNOUNCED'&&!hasCartPrice(part))?<p className="demo-warning">قیمت این کالا هنوز اعلام نشده است.</p>:((part.price_mode==='CALL'||part.price_on_request)&&!hasCartPrice(part))?
      <section className="part-purchase-panel"><div className="part-purchase-top"><div><small>قیمت</small><strong>تماس بگیرید</strong></div><span className="part-stock-ok">برای دریافت قیمت استعلام بگیرید</span></div><div className="part-purchase-actions"><button className="primary full" onClick={onRfq}><I.FilePlus2/> درخواست استعلام قیمت</button></div></section>:
      <section className="part-purchase-panel"><div className="part-purchase-top"><div><small>قیمت هر واحد {wholesaleActive?'(عمده)':'(خرده)'}</small><strong>{money(unitPrice)}</strong>{part.sales_mode==='BOTH'&&part.wholesale_price!=null&&!wholesaleActive&&<small>قیمت عمده از {wholesaleMin.toLocaleString('fa-IR')} عدد: {money(part.wholesale_price)}</small>}{Number(part.compare_at_price)>Number(part.price)&&<del className="product-old-price">{money(part.compare_at_price)}</del>}</div><span className={Number(part.stock)>0?'part-stock-ok':'part-stock-empty'}><i/> {Number(part.stock)>0?'موجود · '+Number(part.stock).toLocaleString('fa-IR')+' عدد':'ناموجود'}</span></div><div className="part-purchase-bottom"><div className="part-quantity-picker" aria-label="تعداد موردنظر"><button type="button" aria-label="کاهش تعداد" disabled={purchaseQty<=1} onClick={()=>setPurchaseQty(q=>Math.max(1,q-1))}>−</button><output>{purchaseQty.toLocaleString('fa-IR')}</output><button type="button" aria-label="افزایش تعداد" onClick={()=>setPurchaseQty(q=>q+1)}>+</button><small>تعداد</small></div><div className="part-purchase-total"><small>جمع مبلغ</small><strong>{money(unitPrice*purchaseQty)}</strong></div></div><div className="part-purchase-actions">{cartIsDisabled(part)?<span className="cart-disabled-tooltip cart-disabled-detail" title={part.cart_disabled_reason||'خرید آنلاین این محصول فعلاً غیرفعال است'}><button className="primary full cart-disabled-button" type="button" disabled><I.ShoppingCart/> سبد خرید غیرفعال است</button></span>:<button className="primary full" disabled={!hasCartPrice(part)} onClick={()=>addToCart(part,purchaseQty)}><I.ShoppingCart/> افزودن {purchaseQty.toLocaleString('fa-IR')} عدد به سبد خرید</button>}<button className="secondary full" onClick={onRfq}><I.FilePlus2/> درخواست استعلام قیمت</button></div><div className="part-purchase-assurances"><span><I.ShieldCheck/> خرید امن</span><span><I.PackageCheck/> بررسی موجودی</span><span><I.Headset/> پشتیبانی خرید</span></div></section>}
    </div>
  </div></Modal>;
}
function RFQModal({part,close,setToast}){const [qty,setQty]=useState(1),[note,setNote]=useState('');const send=async()=>{try{await api('/rfqs',{method:'POST',body:JSON.stringify({part_id:part.id,quantity:Number(qty),note})});setToast('استعلام با موفقیت ثبت شد');close()}catch(e){setToast(e.message)}};return <Modal close={close}><div className="simple-modal"><span className="modal-icon"><I.FileSearch/></span><h2>درخواست استعلام</h2><p>{part?.name}</p><label>تعداد<input type="number" min="1" value={qty} onChange={e=>setQty(e.target.value)}/></label><label>توضیحات<textarea value={note} onChange={e=>setNote(e.target.value)} placeholder="برند، زمان تحویل یا توضیح تکمیلی..."/></label><button className="primary full" onClick={send}>ثبت درخواست</button></div></Modal>}
function CompareBar({count,clear,onOpen}){return <div className="compare-bar"><span><I.GitCompare/> {count} قطعه برای مقایسه</span><button onClick={onOpen}>مشاهده مقایسه</button><button onClick={clear}><I.X/></button></div>};function CompareModal({parts,ids,close}){const ps=parts.filter(p=>ids.includes(p.id));return <Modal close={close}><div className="compare-modal"><h2>مقایسه قطعات</h2><div className="compare-grid">{ps.map(p=><div key={p.id}><h3>{p.name}</h3><code>{p.oem}</code><span>برند <b>{p.brand}</b></span><span>موجودی <b>{p.stock}</b></span><span>گارانتی <b>{p.warranty}</b></span><strong>{p.price_on_request?'تماس بگیرید':money(p.price)}</strong></div>)}</div></div></Modal>}
function Modal({children,close}){return <div className="modal-backdrop" onMouseDown={e=>e.target===e.currentTarget&&close()}><div className="modal">{children}</div></div>};function SupplierImageRequestCard({row}){
 const [name,setName]=useState(row.suggested_part_name||''),[price,setPrice]=useState(row.unit_price?String(row.unit_price):''),[days,setDays]=useState(row.delivery_days??3),[note,setNote]=useState(row.note||''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[ok,setOk]=useState('');
 const submit=async e=>{e.preventDefault();setBusy(true);setError('');setOk('');try{await api('/parts/image-identify/'+row.request_id+'/supplier-offer',{method:'POST',body:JSON.stringify({suggested_part_name:name,unit_price:Number(price),delivery_days:Number(days),note})});setOk('پیشنهاد شما ثبت شد.')}catch(e){setError(e.message)}finally{setBusy(false)}};
 return <article className="table-card supplier-image-card"><img src={row.image_url} alt="تصویر قطعه درخواستی"/><div><div className="dash-card-head"><h3>درخواست تصویری #{row.request_id}</h3><span className="live-pill">{row.status==='OFFERED'?'پیشنهاد ارسال شده':'جدید'}</span></div><p>{row.description||'بدون توضیح مشتری'}</p><form className="supplier-image-offer" onSubmit={submit}><label>نام قطعه احتمالی<input value={name} onChange={e=>setName(e.target.value)} placeholder="نام قطعه"/></label><label>قیمت پیشنهادی (تومان)<input required type="number" min="1" value={price} onChange={e=>setPrice(e.target.value)}/></label><label>زمان تحویل (روز)<input type="number" min="0" max="365" value={days} onChange={e=>setDays(e.target.value)}/></label><label>توضیحات<input value={note} onChange={e=>setNote(e.target.value)} placeholder="برند، OEM، ضمانت..."/></label><button className="primary" disabled={busy}>{busy?'در حال ارسال...':'ارسال پیشنهاد به مشتری'}</button>{error&&<small className="error-box">{error}</small>}{ok&&<small className="success-note">{ok}</small>}</form></div></article>
}
function SupplierInventoryManager({rows=[],onChanged=()=>{}}){
 const [parts,setParts]=useState([]),[partId,setPartId]=useState(''),[stock,setStock]=useState('0'),[price,setPrice]=useState('0'),[sku,setSku]=useState(''),[condition,setCondition]=useState('NEW'),[note,setNote]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[editing,setEditing]=useState(null);
 useEffect(()=>{api('/parts').then(setParts).catch(e=>setError(e.message||'دریافت کاتالوگ انجام نشد'))},[]);
 const reset=()=>{setEditing(null);setPartId('');setStock('0');setPrice('0');setSku('');setCondition('NEW');setNote('')};
 const edit=row=>{setEditing(row.id);setPartId(String(row.part_id));setStock(String(row.stock));setPrice(String(row.unit_price));setSku(row.sku||'');setCondition(row.condition||'NEW');setNote(row.note||'')};
 const save=async e=>{e.preventDefault();setBusy(true);setError('');try{await api('/inventory',{method:'POST',body:JSON.stringify({part_id:Number(partId),stock:Number(stock),unit_price:Number(price),sku,condition,note})});reset();await onChanged()}catch(e){setError(e.message||'ذخیره موجودی انجام نشد')}finally{setBusy(false)}};
 const remove=async id=>{if(!window.confirm('این ردیف موجودی حذف شود؟'))return;try{await api('/inventory/'+id,{method:'DELETE'});await onChanged()}catch(e){setError(e.message||'حذف موجودی انجام نشد')}};
 return <div className="supplier-inventory-manager"><div className="table-card"><div className="dash-card-head"><h3>{editing?'ویرایش موجودی':'ثبت موجودی و قیمت مستقل'}</h3><span className="live-pill">{rows.length} قلم</span></div><p className="panel-note">قیمت و تعداد موجودی اینجا مستقل از اطلاعات عمومی کاتالوگ ثبت می‌شود و در صفحه همان قطعه به مشتری مشاهده داده خواهد شد.</p><form className="fitment-form" onSubmit={save}><label>قطعه<select required value={partId} onChange={e=>setPartId(e.target.value)}><option value="">انتخاب از کاتالوگ</option>{parts.map(p=><option key={p.id} value={p.id}>{p.name} · {p.oem}</option>)}</select></label><label>موجودی قابل فروش<input type="number" min="0" max="10000000" required value={stock} onChange={e=>setStock(e.target.value)}/></label><label>قیمت هر واحد (تومان)<input type="number" min="0" required value={price} onChange={e=>setPrice(e.target.value)}/></label><label>کد داخلی کالا<input value={sku} maxLength="100" onChange={e=>setSku(e.target.value)}/></label><label>وضعیت کالا<select value={condition} onChange={e=>setCondition(e.target.value)}><option value="NEW">نو</option><option value="USED">کارکرده</option><option value="REFURBISHED">بازسازی‌شده</option></select></label><label>توضیحات<input value={note} maxLength="1000" onChange={e=>setNote(e.target.value)} placeholder="مثلاً ضمانت ۶ ماهه یا شرایط ارسال"/></label><div className="inventory-form-actions"><button className="primary" disabled={busy||!partId}>{busy?'در حال ذخیره...':editing?'ذخیره ویرایش':'ثبت موجودی'}</button>{editing&&<button type="button" onClick={reset}>انصراف از ویرایش</button>}</div></form>{error&&<div className="error-box">{error}</div>}</div><div className="table-card"><div className="dash-card-head"><h3>موجودی‌های ثبت‌شده</h3><span className="live-pill">{rows.length} قلم</span></div>{rows.length?<div className="inventory-list">{rows.map(row=><article key={row.id}><div><b>{row.part_name}</b><small>OEM: {row.oem} · موجودی: {row.stock} · {row.condition==='NEW'?'نو':row.condition==='USED'?'کارکرده':'بازسازی‌شده'}</small><strong>{money(row.unit_price)}</strong></div><div><button className="table-action" onClick={()=>edit(row)}>ویرایش</button><button className="table-action danger" onClick={()=>remove(row.id)}>حذف</button></div></article>)}</div>:<Empty title="هنوز موجودی ثبت نکرده‌اید" text="از فرم بالا قطعاتی را که واقعاً در انبار دارید ثبت کنید."/>}</div></div>
}
function SupplierRFQCard({row,onSaved=()=>{}}){
 const [price,setPrice]=useState(row.my_quote?.unit_price?String(row.my_quote.unit_price):'');
 const [days,setDays]=useState(row.my_quote?.delivery_days??3);
 const [note,setNote]=useState(row.my_quote?.note||'');
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[ok,setOk]=useState('');
 const submit=async()=>{setBusy(true);setError('');setOk('');try{await api('/rfqs/'+row.id+'/quotes',{method:'POST',body:JSON.stringify({unit_price:Number(price),delivery_days:Number(days),note})});setOk('پیشنهاد قیمت ثبت شد.');await onSaved()}catch(e){setError(e.message||'ثبت پیشنهاد انجام نشد')}finally{setBusy(false)}};
 return <article className="table-card supplier-rfq-card"><div className="dash-card-head"><h3>{row.part_name}</h3><span className="live-pill">#{row.id}</span></div><div className="panel-note">کد OEM: {row.oem||'—'} · دسته: {row.category||'—'} · خودرو: {row.vehicle||'تعیین نشده'} · تعداد: {row.quantity}</div>{row.note&&<p>{row.note}</p>}<div className="fitment-form"><label>قیمت هر واحد (تومان)<input type="number" min="1" value={price} onChange={e=>setPrice(e.target.value)} placeholder="مثلاً ۲۵۰۰۰۰۰"/></label><label>زمان تحویل (روز)<input type="number" min="0" max="365" value={days} onChange={e=>setDays(e.target.value)}/></label><label>توضیحات پیشنهاد<input value={note} onChange={e=>setNote(e.target.value)} placeholder="برند، ضمانت، شرایط ارسال..."/></label><button className="primary" onClick={submit} disabled={busy||!price||Number(price)<=0}>{busy?'در حال ثبت...':row.my_quote?'به‌روزرسانی پیشنهاد':'ثبت پیشنهاد قیمت'}</button></div>{row.my_quote&&<small>پیشنهاد فعلی شما: {money(row.my_quote.unit_price)} · تحویل {row.my_quote.delivery_days} روز</small>}{error&&<div className="error-box">{error}</div>}{ok&&<div className="panel-note">{ok}</div>}</article>
}
function MyRFQs({user,onAuth=()=>{}}){
 const [rows,setRows]=useState([]),[loading,setLoading]=useState(true),[error,setError]=useState('');
 useEffect(()=>{if(!user){setLoading(false);return}let alive=true;api('/rfqs/mine').then(x=>{if(alive)setRows(x||[])}).catch(e=>{if(alive)setError(e.message)}).finally(()=>{if(alive)setLoading(false)});return()=>{alive=false}},[user]);
 return <main className="container page"><div className="page-title"><div><span className="eyebrow">PRICE REQUESTS</span><h1>درخواست‌های استعلام من</h1><p>درخواست‌های ثبت‌شده برای قطعات و خودروهای انتخابی شما.</p></div></div>
 {!user?<div className="empty-page"><span><I.LockKeyhole/></span><h2>برای مشاهده استعلام‌ها وارد شوید</h2><button className="primary" onClick={onAuth}>ورود / ثبت‌نام</button></div>:loading?<div className="panel-loading"><I.LoaderCircle className="spin"/> در حال دریافت درخواست‌ها...</div>:error?<div className="error-box">{error}</div>:rows.length?<div className="my-rfq-list">{rows.map(row=><article key={row.id}><div><small>درخواست شماره {row.id}</small><b>{row.part_name}</b><span>تعداد: {row.quantity} · خودرو: {row.vehicle_id?'شناسه '+row.vehicle_id:'بدون انتخاب خودرو'}</span><span>{row.note||'بدون توضیحات'}</span>{row.quotes?.length>0&&<div className="rfq-quotes"><b>پیشنهادهای دریافتی ({row.quotes.length})</b>{row.quotes.map((q,index)=><div key={q.id}><strong>{q.supplier_name}</strong>{index===0&&<em className="offer-tag">کمترین قیمت</em>}{q.delivery_days===Math.min(...row.quotes.map(x=>x.delivery_days))&&<em className="offer-tag fast">سریع‌ترین ارسال</em>}<span>{money(q.unit_price)} برای هر واحد</span><span>تحویل: {q.delivery_days} روز</span><span>{q.verified?'تأمین‌کننده احراز شده':'تأمین‌کننده تأییدنشده'} · امتیاز {q.rating||'—'}</span>{q.note&&<small>{q.note}</small>}</div>)}</div>}</div><div><strong>{row.status}</strong><small>{row.created_at?new Date(row.created_at).toLocaleString('fa-IR'):'—'}</small></div></article>)}</div>:<Empty title="هنوز درخواست استعلامی ثبت نکرده‌اید" text="از جست‌وجوی قطعات سازگار یا صفحه کاتالوگ، درخواست استعلام ثبت کنید."/>}
 </main>
}
function SimplePage({title,icon:Icon,text}){return <main className="container page"><div className="empty-page"><span><Icon/></span><h1>{title}</h1><p>{text}</p></div></main>};function Empty({title,text}){return <div className="empty"><I.SearchX/><h3>{title}</h3><p>{text}</p></div>};
function ContactPage({user,setToast,texts={}}){
 const [form,setForm]=useState({name:'',phone:'',email:'',subject:'',category:'TECHNICAL',message:''});
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[result,setResult]=useState(null);
 useEffect(()=>setForm(v=>({...v,name:v.name||user?.full_name||'',phone:v.phone||user?.phone||'',email:v.email||user?.email||''})),[user]);
 const change=(k,v)=>setForm(x=>({...x,[k]:v}));
 const submit=async e=>{e.preventDefault();setBusy(true);setError('');setResult(null);try{const r=await api('/support/tickets',{method:'POST',body:JSON.stringify(form)});setResult(r.ticket);setForm(v=>({...v,subject:'',message:''}));}catch(e){setError(e.message||'ثبت درخواست انجام نشد')}finally{setBusy(false)}};
 return <main className="contact-page" dir="rtl"><section className="contact-hero"><div className="container contact-hero-inner"><div><span className="eyebrow">STATOUR CUSTOMER CARE</span><h1>کنارتان هستیم؛ از انتخاب قطعه تا حل مشکل</h1><p>برای مشاوره، پیگیری سفارش یا گزارش مشکل فنی با ما در ارتباط باشید. هر درخواست پشتیبانی یک شماره پیگیری اختصاصی دریافت می‌کند.</p><div className="contact-hero-actions">{(texts["site.contact.support_phone"]||texts["site.contact.phone"])&&<a className="contact-call-primary" href={"tel:"+String(texts["site.contact.support_phone"]||texts["site.contact.phone"]).replace(/[^0-9+]/g,"")}><I.PhoneCall/> <span><small>تماس مستقیم با پشتیبانی</small><b><bdi dir="ltr">{texts["site.contact.support_phone"]||texts["site.contact.phone"]}</bdi></b></span></a>}<span className="contact-response-note"><I.Clock3/> ثبت و پیگیری درخواست به‌صورت تیکت</span></div></div><div className="contact-hero-art"><div className="contact-orbit"><I.Headset/></div><span>پشتیبانی استاتور</span><small>SUPPORT • CRM • SERVICE</small></div></div></section>
 <section className="container contact-workspace"><div className="contact-benefits"><article><span><I.TicketCheck/></span><b>شماره پیگیری اختصاصی</b><p>هر درخواست با شناسه یکتا ثبت می‌شود.</p></article><article><span><I.MessagesSquare/></span><b>گفتگوی متمرکز</b><p>تمام پاسخ‌ها و سوابق در یک پرونده می‌ماند.</p></article><article><span><I.Wrench/></span><b>رسیدگی فنی</b><p>درخواست‌های فنی به تیم مربوطه ارجاع می‌شوند.</p></article></div>
 <div className="contact-form-layout"><div className="contact-form-intro"><span className="eyebrow">CREATE A SUPPORT TICKET</span><h2>درخواست خود را ثبت کنید</h2><p>فرم را با اطلاعات تماس صحیح تکمیل کنید. کارشناسان از طریق اطلاعات ثبت‌شده پیگیری خواهند کرد.</p>{(texts["site.contact.phone"]||texts["site.contact.support_phone"])&&<div className="contact-info-line"><I.Phone/> <span>شماره تماس رسمی</span><b dir="ltr">{texts["site.contact.phone"]||texts["site.contact.support_phone"]}</b></div>}{(texts["site.contact.email"]||texts["site.contact.support_email"])&&<div className="contact-info-line"><I.Mail/> <span>ایمیل</span><b dir="ltr">{texts["site.contact.email"]||texts["site.contact.support_email"]}</b></div>}{texts["site.contact.working_hours"]&&<div className="contact-info-line"><I.Clock3/> <span>ساعات پاسخ‌گویی</span><b>{texts["site.contact.working_hours"]}</b></div>}{texts["site.contact.address"]&&<div className="contact-info-line"><I.MapPin/> <span>نشانی</span><b>{texts["site.contact.address"]}</b></div>}<div className="contact-info-line"><I.ShieldCheck/> <span>حریم خصوصی</span><b>اطلاعات فقط برای رسیدگی به درخواست استفاده می‌شود.</b></div></div>
 <form className="contact-form-card" onSubmit={submit}><div className="contact-form-heading"><div><b>فرم تماس و پشتیبانی</b><small>فیلدهای ستاره‌دار الزامی هستند.</small></div><span><I.ClipboardList/> NEW TICKET</span></div>
 <div className="contact-fields"><label>نام و نام خانوادگی *<input required maxLength={120} value={form.name} onChange={e=>change('name',e.target.value)} placeholder="نام شما"/></label><label>شماره تماس *<input required type="tel" dir="ltr" maxLength={24} value={form.phone} onChange={e=>change('phone',e.target.value)} placeholder="09xxxxxxxxx"/></label><label>ایمیل (اختیاری)<input type="email" dir="ltr" value={form.email} onChange={e=>change('email',e.target.value)} placeholder="name@example.com"/></label><label>دسته درخواست *<select value={form.category} onChange={e=>change('category',e.target.value)}><option value="TECHNICAL">پشتیبانی فنی</option><option value="ORDER">سفارش و ارسال</option><option value="ACCOUNT">حساب کاربری</option><option value="SUPPLIER">تأمین‌کنندگان</option><option value="BILLING">مالی و پرداخت</option><option value="GENERAL">سایر موارد</option></select></label><label className="contact-field-wide">موضوع درخواست *<input required minLength={4} maxLength={180} value={form.subject} onChange={e=>change('subject',e.target.value)} placeholder="خلاصه موضوع درخواست"/></label><label className="contact-field-wide">شرح کامل درخواست *<textarea required minLength={10} rows={5} value={form.message} onChange={e=>change('message',e.target.value)} placeholder="مشکل یا درخواست خود را با جزئیات توضیح دهید..."/></label></div>
 {error&&<div className="error-box">{error}</div>}{result&&<div className="ticket-created-success"><I.CheckCircle2/><div><b>درخواست شما با موفقیت ثبت شد.</b><span>شماره پیگیری را یادداشت کنید:</span><strong dir="ltr">{result.ticket_number}</strong><small>کارشناسان با شماره تماس ثبت‌شده پیگیری می‌کنند؛ برای پیگیری تلفنی، شماره تیکت را اعلام کنید.</small></div></div>}
 <button className="contact-submit" disabled={busy}>{busy?<><I.LoaderCircle className="spin"/> در حال ثبت درخواست...</>:<><I.Send/> ثبت درخواست و دریافت شماره پیگیری</>}</button></form></div></section></main>
}
function MySupportTickets({user,onAuth}){
 const [rows,setRows]=useState([]),[loading,setLoading]=useState(true),[active,setActive]=useState(null),[messages,setMessages]=useState([]),[reply,setReply]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const load=()=>api('/support/tickets/mine').then(setRows).catch(e=>setError(e.message)).finally(()=>setLoading(false));
 useEffect(()=>{if(user)load();else setLoading(false)},[user]);
 const open=async row=>{setActive(row);setError('');try{const r=await api('/support/tickets/'+row.id);setMessages(r.messages||[])}catch(e){setError(e.message)}};
 const send=async e=>{e.preventDefault();if(!active||!reply.trim())return;setBusy(true);try{await api('/support/tickets/'+active.id+'/reply',{method:'POST',body:JSON.stringify({message:reply})});setReply('');await open(active);await load()}catch(e){setError(e.message)}finally{setBusy(false)}};
 if(!user)return <main className="container page"><div className="empty-page"><span><I.LockKeyhole/></span><h1>پیگیری تیکت‌های من</h1><p>برای مشاهده سوابق و پاسخ کارشناسان وارد حساب کاربری شوید.</p><button className="primary" onClick={onAuth}>ورود به حساب</button></div></main>;
 return <main className="container page support-customer-page"><div className="page-title"><div><span className="eyebrow">MY SUPPORT CENTER</span><h1>تیکت‌های پشتیبانی من</h1><p>سوابق درخواست‌ها، وضعیت رسیدگی و پاسخ کارشناسان</p></div><a className="primary" href="#/contact"><I.Plus/> ثبت درخواست جدید</a></div>{error&&<div className="error-box">{error}</div>}{loading?<div className="panel-loading"><I.LoaderCircle className="spin"/> در حال بارگذاری...</div>:<div className="support-customer-layout"><div className="support-ticket-list">{rows.map(row=><button key={row.id} className={active?.id===row.id?'selected':''} onClick={()=>open(row)}><span><b>{row.subject}</b><small>{row.ticket_number} · {new Date(row.created_at).toLocaleDateString('fa-IR')}</small></span><em className={'ticket-status '+row.status.toLowerCase()}>{ticketStatusLabel(row.status)}</em></button>)}{!rows.length&&<Empty title="هنوز تیکتی ثبت نکرده‌اید" text="از بخش تماس با ما می‌توانید درخواست پشتیبانی جدید ثبت کنید."/>}</div><div className="support-ticket-detail">{active?<><div className="ticket-detail-head"><div><small>{active.ticket_number}</small><h3>{active.subject}</h3></div><em className={'ticket-status '+active.status.toLowerCase()}>{ticketStatusLabel(active.status)}</em></div><div className="ticket-thread">{messages.map(m=><article key={m.id} className={m.author_user_id===user.id?'customer-message':'agent-message'}><b>{m.author_name}</b><p>{m.body}</p><small>{m.created_at?new Date(m.created_at).toLocaleString('fa-IR'):''}</small></article>)}</div>{!['CLOSED','RESOLVED'].includes(active.status)&&<form className="ticket-reply-form" onSubmit={send}><textarea value={reply} onChange={e=>setReply(e.target.value)} placeholder="پاسخ خود را بنویسید..." rows={3}/><button className="primary" disabled={busy||!reply.trim()}>{busy?'در حال ارسال...':'ارسال پاسخ'}</button></form>}</>:<div className="empty"><I.Ticket/><h3>یک تیکت را انتخاب کنید</h3><p>برای مشاهده جزئیات و ادامه گفتگو، یکی از درخواست‌ها را انتخاب کنید.</p></div>}</div></div>}</main>
}
function ticketStatusLabel(status){return ({NEW:'جدید',OPEN:'باز',IN_PROGRESS:'در حال رسیدگی',WAITING_CUSTOMER:'منتظر پاسخ شما',RESOLVED:'حل‌شده',CLOSED:'بسته‌شده'})[status]||status}
function ticketPriorityLabel(priority){return ({LOW:'کم',NORMAL:'عادی',HIGH:'زیاد',URGENT:'فوری'})[priority]||priority}
function SupportDesk({rows,onChanged}){
 const [active,setActive]=useState(null),[detail,setDetail]=useState(null),[agents,setAgents]=useState([]),[reply,setReply]=useState(''),[internal,setInternal]=useState(false),[busy,setBusy]=useState(false),[filter,setFilter]=useState('ALL'),[error,setError]=useState('');
 useEffect(()=>{api('/admin/ticket-agents').then(setAgents).catch(()=>{})},[]);
 const open=async row=>{setActive(row);setError('');try{setDetail(await api('/admin/tickets/'+row.id))}catch(e){setError(e.message)}};
 const patch=async data=>{if(!active)return;setBusy(true);try{const updated=await api('/admin/tickets/'+active.id,{method:'PATCH',body:JSON.stringify(data)});setActive(updated);setDetail(d=>({...d,ticket:updated}));onChanged()}catch(e){setError(e.message)}finally{setBusy(false)}};
 const send=async e=>{e.preventDefault();if(!reply.trim())return;setBusy(true);setError('');try{await api('/support/tickets/'+active.id+'/reply',{method:'POST',body:JSON.stringify({message:reply,internal})});setReply('');await open(active);onChanged()}catch(e){setError(e.message)}finally{setBusy(false)}};
 const visible=rows.filter(x=>filter==='ALL'||x.status===filter);
 return <div className="support-desk"><div className="support-desk-kpis"><div><small>کل درخواست‌ها</small><b>{rows.length}</b></div><div><small>جدید و باز</small><b>{rows.filter(x=>['NEW','OPEN'].includes(x.status)).length}</b></div><div><small>در حال رسیدگی</small><b>{rows.filter(x=>x.status==='IN_PROGRESS').length}</b></div><div><small>فوری</small><b>{rows.filter(x=>x.priority==='URGENT').length}</b></div></div><div className="support-desk-toolbar"><b>صف درخواست‌ها</b><select value={filter} onChange={e=>setFilter(e.target.value)}><option value="ALL">همه وضعیت‌ها</option>{[['NEW','جدید'],['OPEN','باز'],['IN_PROGRESS','در حال رسیدگی'],['WAITING_CUSTOMER','منتظر مشتری'],['RESOLVED','حل‌شده'],['CLOSED','بسته‌شده']].map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></div><div className="support-desk-layout"><div className="support-desk-list">{visible.map(row=><button key={row.id} className={active?.id===row.id?'selected':''} onClick={()=>open(row)}><span className="support-ticket-number">{row.ticket_number} · {ticketPriorityLabel(row.priority)}</span><b>{row.subject}</b><small>{row.requester_name} · {row.requester_phone}</small><p>{row.last_message}</p><em className={'ticket-status '+row.status.toLowerCase()}>{ticketStatusLabel(row.status)}</em></button>)}{!visible.length&&<Empty title="درخواستی در این فیلتر نیست" text="با ثبت فرم تماس، تیکت‌های جدید در این صف در دسترس قرار می‌گیرند."/>}</div><div className="support-desk-detail">{error&&<div className="error-box">{error}</div>}{detail?<><div className="ticket-detail-head"><div><small>{detail.ticket.ticket_number} · {detail.ticket.requester_name} · {detail.ticket.requester_phone}</small><h3>{detail.ticket.subject}</h3><span>{detail.ticket.requester_email||'بدون ایمیل'} · {detail.ticket.category}</span></div><em className={'ticket-status '+detail.ticket.status.toLowerCase()}>{ticketStatusLabel(detail.ticket.status)}</em></div><div className="ticket-controls"><label>وضعیت<select disabled={busy} value={detail.ticket.status} onChange={e=>patch({status:e.target.value})}>{[['NEW','جدید'],['OPEN','باز'],['IN_PROGRESS','در حال رسیدگی'],['WAITING_CUSTOMER','منتظر پاسخ مشتری'],['RESOLVED','حل‌شده'],['CLOSED','بسته‌شده']].map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label><label>اولویت<select disabled={busy} value={detail.ticket.priority} onChange={e=>patch({priority:e.target.value})}>{[['LOW','کم'],['NORMAL','عادی'],['HIGH','زیاد'],['URGENT','فوری']].map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label><label>کارشناس مسئول<select disabled={busy} value={detail.ticket.assigned_to_id||''} onChange={e=>patch({assigned_to_id:e.target.value||null})}><option value="">تخصیص داده نشده</option>{agents.map(a=><option key={a.id} value={a.id}>{a.full_name}</option>)}</select></label></div><div className="ticket-thread">{(detail.messages||[]).map(m=><article key={m.id} className={m.is_internal?'internal-message':m.author_user_id===detail.ticket.user_id?'customer-message':'agent-message'}><b>{m.author_name}{m.is_internal?' · یادداشت داخلی':''}</b><p>{m.body}</p><small>{m.created_at?new Date(m.created_at).toLocaleString('fa-IR'):''}</small></article>)}</div><form className="ticket-reply-form" onSubmit={send}><label className="ticket-internal-toggle"><input type="checkbox" checked={internal} onChange={e=>setInternal(e.target.checked)}/> یادداشت داخلی (فقط تیم پشتیبانی)</label><textarea rows={3} value={reply} onChange={e=>setReply(e.target.value)} placeholder={internal?'یادداشت داخلی برای همکاران...':'پاسخ قابل مشاهده برای مشتری...'}/><button className="primary" disabled={busy||!reply.trim()}>{busy?'در حال ارسال...':internal?'ثبت یادداشت داخلی':'ارسال پاسخ به مشتری'}</button></form></>:<div className="empty"><I.Ticket/><h3>یک تیکت را انتخاب کنید</h3><p>جزئیات، تاریخچه گفتگو و ابزارهای مدیریت در این قسمت در دسترس قرار می‌گیرد.</p></div>}</div></div></div>
}
function Footer({go,texts={}}){
 const phone=texts['site.contact.support_phone']||texts['site.contact.phone']||texts['footer.contact_phone']||'';
 const email=texts['site.contact.support_email']||texts['site.contact.email']||'';
 const social=[['اینستاگرام',texts['site.social.instagram'],I.Instagram],['تلگرام',texts['site.social.telegram'],I.Send],['واتساپ',texts['site.social.whatsapp'],I.MessageCircle],['لینکدین',texts['site.social.linkedin'],I.Linkedin],['یوتیوب',texts['site.social.youtube'],I.Youtube],['آپارات',texts['site.social.aparat'],I.Video],['ایکس',texts['site.social.x'],I.Twitter]].filter(x=>x[1]);
 const name=texts['site.identity.name']||'استاتور',tagline=texts['site.identity.tagline']||'شبکه تأمین قطعات خودرو';
 return <footer><div className="container footer-grid"><div className="footer-brand-col"><a className="brand" href="#/home"><span className="brand-symbol"><img src={texts['site.identity.logo']||'/images/statour-mark.svg'} alt="" /></span><span className="brand-wording"><strong>{name}</strong><small>{tagline}</small></span></a><p>{texts['footer.about']||texts['site.identity.about']||'پلتفرم حرفه‌ای تأمین قطعات، استعلام، سفارش و ارتباط مستقیم.'}</p>{phone&&<a className="footer-phone-card" href={'tel:'+String(phone).replace(/[^0-9+]/g,'')} dir="rtl"><span className="footer-phone-icon"><I.PhoneCall/></span><span><small>تماس مستقیم با پشتیبانی</small><b dir="ltr">{phone}</b></span><I.ArrowUpLeft/></a>}{email&&<a className="footer-email-link" href={'mailto:'+email}><I.Mail/> {email}</a>}</div><div><h4>پلتفرم</h4><a className="footer-store-link" href="#/catalog">ورود به فروشگاه {name}</a><a href="/api/v1/android-releases/latest/download" download>دانلود اپلیکیشن اندروید</a><a href="#/catalog">کاتالوگ</a><a href="#/marketplace">بازارگاه استاتور</a><a href="#/suppliers">تأمین‌کنندگان</a><a href="#/workshops">تعمیرگاه استاتور</a><a href="#/rfqs">استعلام</a></div><div><h4>ارتباط و پشتیبانی</h4><a href="#/contact">تماس با ما</a><a href="#/contact">ثبت درخواست پشتیبانی</a><a href="#/my-tickets">پیگیری تیکت‌ها</a><a href="#/messages">صندوق پیام</a>{social.length>0&&<div className="footer-social-links">{social.map(([label,url,Icon])=><a key={label} href={url} target="_blank" rel="noopener noreferrer" aria-label={label}><Icon/> <span>{label}</span></a>)}</div>}</div><div><h4>زیرساخت</h4><span><I.ShieldCheck/> امنیت و کنترل دسترسی</span><span><I.Database/> پایگاه داده امن</span><span><I.MessagesSquare/> سامانه ارتباط و پشتیبانی</span></div><div className="footer-enamad"><a href="https://trustseal.enamad.ir/?id=9244955&Code=vGrB2qKNe1CJZ5XAZoOjCa8pfXH4RgRL" target="_blank" referrerPolicy="origin" aria-label="استعلام نماد اعتماد الکترونیکی"><img src="https://trustseal.enamad.ir/logo.aspx?id=9244955&Code=vGrB2qKNe1CJZ5XAZoOjCa8pfXH4RgRL" alt="نماد اعتماد الکترونیکی" referrerPolicy="origin" /></a></div></div><div className="copyright">{texts['site.footer.copyright']||('کلیه حقوق برای '+name+' محفوظ است')} | طراحی <a href="https://mobinatec.ir/?utm_source=chatgpt.com">مبینافناوران</a></div></footer>
}
createRoot(document.getElementById('root')).render(<App/>);
