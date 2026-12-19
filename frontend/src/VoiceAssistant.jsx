import React,{useEffect,useRef,useState} from 'react';
import * as I from 'lucide-react';
const API='/api/v1';
async function request(path,options={}){const token=localStorage.getItem('access_token');const headers={...(options.body instanceof FormData?{}:{'Content-Type':'application/json'}),...(token?{Authorization:'Bearer '+token}:{})};const response=await fetch(API+path,{...options,headers});if(!response.ok){let detail='خطای سرور';try{detail=(await response.json()).detail||detail}catch{}throw new Error(detail)}return response.json()}
export function VoicePartAssistant({go}){
 const [recording,setRecording]=useState(false),[busy,setBusy]=useState(false),[transcript,setTranscript]=useState(''),[notice,setNotice]=useState('برای شروع، میکروفن را لمس کنید.');
 const recorder=useRef(null),chunks=useRef([]),recognition=useRef(null),stream=useRef(null),startedAt=useRef(0),silenceTimer=useRef(null),transcriptRef=useRef(''),recordingRef=useRef(false),busyRef=useRef(false);
 const clearSilence=()=>{if(silenceTimer.current){clearTimeout(silenceTimer.current);silenceTimer.current=null}};
 const submitRequest=async(blob,durationMs)=>{
  if(busyRef.current)return;
  const spoken=transcriptRef.current.trim();
  if(spoken.length<3&&!blob){setNotice('گفتاری تشخیص داده نشد؛ دوباره صحبت کنید و کمی واضح‌تر بگویید.');return}
  busyRef.current=true;setBusy(true);setNotice('درخواست شما ارسال شد؛ در حال جست‌وجوی قطعه هستیم…');
  try{const data=new FormData();data.append('transcript',spoken);data.append('audio_duration_ms',String(durationMs||0));if(blob)data.append('audio',blob,'voice-request.webm');const result=await request('/voice-search/requests',{method:'POST',body:data});setNotice('درخواست ثبت شد؛ نتایج در حال آماده‌سازی است.');go('voice-results/'+result.tracking_code)}
  catch(e){setNotice(e.message||'ارسال درخواست انجام نشد؛ لطفاً دوباره تلاش کنید.')}
  finally{busyRef.current=false;setBusy(false)}
 };
 const stop=()=>{
  if(!recordingRef.current)return;
  recordingRef.current=false;setRecording(false);clearSilence();setNotice('صحبت تمام شد؛ درخواست شما در حال ارسال و جست‌وجو است…');
  try{recognition.current?.stop()}catch{}
  try{if(recorder.current?.state==='recording')recorder.current.stop();else{stream.current?.getTracks().forEach(t=>t.stop());stream.current=null}}catch{}
 };
 const start=async()=>{
  if(busyRef.current||recordingRef.current)return;
  setNotice('در حال آماده‌سازی میکروفن…');setTranscript('');transcriptRef.current='';chunks.current=[];
  if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){setNotice('ضبط صدا در این مرورگر پشتیبانی نمی‌شود. لطفاً از مرورگر دیگری استفاده کنید.');return}
  try{
   stream.current=await navigator.mediaDevices.getUserMedia({audio:true});
   const mime=['audio/webm;codecs=opus','audio/webm','audio/mp4'].find(x=>MediaRecorder.isTypeSupported?.(x));
   recorder.current=new MediaRecorder(stream.current,mime?{mimeType:mime}:undefined);
   recorder.current.ondataavailable=e=>{if(e.data?.size)chunks.current.push(e.data)};
   recorder.current.onstop=()=>{const blob=new Blob(chunks.current,{type:recorder.current?.mimeType||'audio/webm'});const durationMs=Math.max(0,Date.now()-startedAt.current);stream.current?.getTracks().forEach(t=>t.stop());stream.current=null;if(blob.size)submitRequest(blob,durationMs)};
   recorder.current.start(250);startedAt.current=Date.now();recordingRef.current=true;setRecording(true);setNotice('در حال شنیدن… پس از تمام‌شدن صحبت، ارسال خودکار انجام می‌شود.');
   const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
   if(Speech){
    const rec=new Speech();rec.lang='fa-IR';rec.continuous=true;rec.interimResults=true;
    rec.onresult=e=>{
     let finalText='',interim='';
     for(let i=0;i<e.results.length;i++){const value=e.results[i][0]?.transcript||'';if(e.results[i].isFinal)finalText+=value+' ';else interim+=value+' '}
     if(finalText.trim()){transcriptRef.current=(transcriptRef.current+' '+finalText).trim();setTranscript(transcriptRef.current);clearSilence();silenceTimer.current=setTimeout(()=>stop(),1900)}
     else if(interim.trim()){setTranscript((transcriptRef.current+' '+interim).trim());clearSilence();silenceTimer.current=setTimeout(()=>stop(),3500)}
    };
    rec.onerror=()=>{if(recordingRef.current)setNotice('صدای شما در حال ضبط است؛ اگر مکث کنید، درخواست خودکار ارسال می‌شود.')};
    recognition.current=rec;try{rec.start()}catch{}
   }
  }catch{recordingRef.current=false;setRecording(false);stream.current?.getTracks().forEach(t=>t.stop());stream.current=null;setNotice('دسترسی به میکروفن ممکن نشد. مجوز میکروفن مرورگر را بررسی کنید.')}
 };
 useEffect(()=>()=>{clearSilence();try{recognition.current?.stop();if(recorder.current?.state==='recording')recorder.current.stop();stream.current?.getTracks().forEach(t=>t.stop())}catch{}},[]);
 return <section className="voice-assistant-card voice-assistant-compact" dir="rtl" aria-label="دستیار صوتی قطعه‌یابی">
  <div className="voice-assistant-copy"><span className="voice-assistant-kicker">STATOUR VOICE FINDER</span><b>قطعه را با صدایت پیدا کن</b><small>مشکل یا مشخصات خودرو را به زبان ساده بگو.</small></div>
  <div className="voice-assistant-controls"><button type="button" className={'voice-record-button'+(recording?' is-recording':'')} onClick={recording?stop:start} disabled={busy} aria-label={recording?'پایان ضبط و ارسال درخواست':'شروع ضبط درخواست صوتی'}>{recording?<I.Square/>:<I.Mic/>}</button><span role="status">{busy?'در حال ثبت و جست‌وجو…':notice}</span></div>
  {transcript&&<label className="voice-transcript-label">متن تشخیص‌داده‌شده<textarea rows="1" value={transcript} onChange={e=>{transcriptRef.current=e.target.value;setTranscript(e.target.value)}} /></label>}
 </section>
}


export function VoiceExpertInbox(){
 const [rows,setRows]=useState([]),[notice,setNotice]=useState(''),[audioUrl,setAudioUrl]=useState('');
 const token=()=>localStorage.getItem('access_token');
 const load=async()=>{const r=await fetch(API+'/voice-search/expert/requests',{headers:{Authorization:'Bearer '+token()}});if(!r.ok)throw new Error('دریافت صف درخواست‌ها ممکن نشد.');setRows(await r.json())};
 useEffect(()=>{load().catch(e=>setNotice(e.message))},[]);
 const status=async(row,value)=>{try{const r=await request('/voice-search/expert/requests/'+row.id,{method:'PATCH',body:JSON.stringify({status:value})});setRows(x=>x.map(v=>v.id===row.id?{...v,status:r.status}:v))}catch(e){setNotice(e.message)}};
 const play=async row=>{try{const r=await fetch(API+'/voice-search/expert/requests/'+row.id+'/audio',{headers:{Authorization:'Bearer '+token()}});if(!r.ok)throw new Error('فایل صوتی موجود نیست یا منقضی شده است.');setAudioUrl(URL.createObjectURL(await r.blob()))}catch(e){setNotice(e.message)}};
 useEffect(()=>()=>{if(audioUrl)URL.revokeObjectURL(audioUrl)},[audioUrl]);
 return <section className="table-card voice-admin-archive" dir="rtl"><div className="dash-card-head"><h3>صف بررسی درخواست‌های صوتی</h3><span>{rows.length.toLocaleString('fa-IR')} درخواست</span></div>{audioUrl&&<audio controls autoPlay src={audioUrl} />}{notice&&<p className="panel-note">{notice}</p>}<div className="voice-admin-list">{rows.map(row=><article key={row.id}><div><b>{row.transcript||'پیام صوتی بدون متن تشخیص‌داده‌شده'}</b><small>رهگیری: {row.tracking_code} · {row.created_at?new Date(row.created_at).toLocaleString('fa-IR'):''}</small><small>وضعیت: {row.status}</small></div><div className="voice-admin-actions">{row.audio_path&&<button type="button" onClick={()=>play(row)}>شنیدن پیام</button>}<select value={row.status} onChange={e=>status(row,e.target.value)}><option value="SEARCHING">در حال بررسی</option><option value="FOUND">قطعه پیدا شد</option><option value="REFERRED">ارجاع به تأمین</option><option value="REVIEW">نیازمند بررسی</option><option value="RESOLVED">بررسی تکمیل شد</option></select></div></article>)}</div></section>
}

export function VoiceArchiveAdmin(){
 const [days,setDays]=useState(30),[rows,setRows]=useState([]),[notice,setNotice]=useState(''),[audioUrl,setAudioUrl]=useState(''),[apiKey,setApiKey]=useState(''),[aiModel,setAiModel]=useState(''),[visionModel,setVisionModel]=useState(''),[aiBase,setAiBase]=useState('https://api.openai.com/v1'),[aiEnabled,setAiEnabled]=useState(false);
 const token=()=>localStorage.getItem('access_token');
 const load=async()=>{const headers={Authorization:'Bearer '+token()};const [config,items]=await Promise.all([fetch(API+'/voice-search/admin/config',{headers}).then(x=>x.json()),fetch(API+'/voice-search/admin/requests',{headers}).then(x=>x.json())]);setDays(config.retention_days||30);setAiModel(config.ai_model||'');setVisionModel(config.ai_vision_model||'');setAiBase(config.ai_base_url||'https://api.openai.com/v1');setAiEnabled(!!config.ai_enabled);setRows(Array.isArray(items)?items:[])};
 useEffect(()=>{load().catch(e=>setNotice('بارگذاری آرشیو انجام نشد'))},[]);
 const save=async e=>{e.preventDefault();try{const r=await request('/voice-search/admin/config',{method:'PUT',body:JSON.stringify({retention_days:Number(days),api_key:apiKey||undefined,model:aiModel,vision_model:visionModel,base_url:aiBase})});setDays(r.retention_days);setApiKey('');setAiEnabled(!!r.ai_enabled);setNotice('تنظیمات آرشیو و موتور هوشمند ذخیره شد.')}catch(e){setNotice(e.message)}};
 const status=async(row,value)=>{try{await request('/voice-search/admin/requests/'+row.id,{method:'PATCH',body:JSON.stringify({status:value})});setRows(x=>x.map(v=>v.id===row.id?{...v,status:value}:v))}catch(e){setNotice(e.message)}};
 const play=async row=>{try{const r=await fetch(API+'/voice-search/admin/requests/'+row.id+'/audio',{headers:{Authorization:'Bearer '+token()}});if(!r.ok)throw new Error('فایل صوتی موجود نیست یا منقضی شده است.');if(audioUrl)URL.revokeObjectURL(audioUrl);setAudioUrl(URL.createObjectURL(await r.blob()))}catch(e){setNotice(e.message)}};
 useEffect(()=>()=>{if(audioUrl)URL.revokeObjectURL(audioUrl)},[audioUrl]);
 return <section className="table-card voice-admin-archive" dir="rtl"><div className="dash-card-head"><h3>دستیار صوتی و آرشیو درخواست‌ها</h3><span>{rows.length.toLocaleString('fa-IR')} درخواست</span></div><form className="voice-retention-form" onSubmit={save}><label>مدت نگهداری پیام‌های صوتی (روز)<input type="number" min="1" max="3650" value={days} onChange={e=>setDays(e.target.value)}/></label><label>آدرس API سازگار با OpenAI<input type="url" value={aiBase} onChange={e=>setAiBase(e.target.value)} placeholder="https://api.openai.com/v1"/></label><label>نام مدل هوش مصنوعی متنی / تحلیل درخواست<input value={aiModel} onChange={e=>setAiModel(e.target.value)} placeholder="نام مدل ارائه‌دهنده"/></label><label>نام مدل بینایی / تحلیل تصویر<input value={visionModel} onChange={e=>setVisionModel(e.target.value)} placeholder="مدل سازگار با ورودی تصویر؛ خالی = استفاده از مدل اصلی"/></label><label>کلید API (برای جایگزینی وارد کنید)<input type="password" autoComplete="new-password" value={apiKey} onChange={e=>setApiKey(e.target.value)} placeholder={aiEnabled?'کلید ذخیره شده است؛ خالی بگذارید تا حفظ شود':'بدون کلید، موتور مستقل سایت فعال است'}/></label><small>{aiEnabled?'موتور API فعال است؛ در صورت قطع آن، موتور داخلی جایگزین می‌شود.':'موتور داخلی مستقل فعال است؛ با وارد کردن کلید و مدل متنی، تحلیل صوت و متن فعال می‌شود. برای تحلیل عکس، مدل بینایی سازگار را نیز مشخص کنید.'}</small><button className="primary" type="submit">ذخیره تنظیمات</button></form>{audioUrl&&<audio controls autoPlay src={audioUrl} />}{notice&&<p className="panel-note">{notice}</p>}<div className="voice-admin-list">{rows.map(row=><article key={row.id}><div><b>{row.transcript||'درخواست صوتی بدون متن تشخیص‌داده‌شده'}</b><small>کد: {row.tracking_code} · {row.created_at?new Date(row.created_at).toLocaleString('fa-IR'):''}</small><small>وضعیت: {row.status} · فایل صوتی: {row.audio_path?'بایگانی شده':'ندارد/منقضی شده'}</small></div><div className="voice-admin-actions">{row.audio_path&&<button type="button" onClick={()=>play(row)}>پخش صدا</button>}<select value={row.status} onChange={e=>status(row,e.target.value)}><option value="SEARCHING">در حال جست‌وجو</option><option value="FOUND">پیدا شد</option><option value="REFERRED">ارجاع به کارشناس</option><option value="REVIEW">نیازمند بررسی</option><option value="RESOLVED">بررسی تکمیل شد</option></select></div></article>)}</div></section>
}

export function VoiceSearchResultPage({trackingCode}){
 const [result,setResult]=useState(null),[error,setError]=useState('');
 useEffect(()=>{let alive=true;request('/voice-search/requests/'+encodeURIComponent(trackingCode)).then(x=>{if(alive){setResult(x);const message=x.status==='FOUND'?'نتایج مرتبط پیدا شد. مشخصات و موجودی هر پیشنهاد را بررسی کنید.':x.status==='REVIEW'?'متن درخواست از صدای شما تشخیص داده نشد؛ درخواست برای پیگیری ثبت شده است.':'نتیجه قطعی در جست‌وجوی فعلی پیدا نشد. درخواست شما برای بررسی کارشناسان ثبت شد.';if('speechSynthesis' in window){const utterance=new SpeechSynthesisUtterance(message);utterance.lang='fa-IR';window.speechSynthesis.cancel();window.speechSynthesis.speak(utterance)}}}).catch(e=>{if(alive)setError(e.message)});return()=>{alive=false;window.speechSynthesis?.cancel?.()}},[trackingCode]);
 if(error)return <main className="container page" dir="rtl"><h1>نمایش درخواست ممکن نیست</h1><p>{error}</p></main>;if(!result)return <main className="container page" dir="rtl"><p>در حال دریافت نتیجه درخواست...</p></main>;
 return <main className="container page voice-result-page" dir="rtl"><div className="page-hero"><span className="eyebrow">VOICE SEARCH RESULT</span><h1>{result.status==='FOUND'?'نتایج جست‌وجوی قطعه':result.status==='REVIEW'?'نیازمند تکمیل یا بررسی درخواست':'درخواست شما برای بررسی ثبت شد'}</h1><p>کد رهگیری: <b dir="ltr">{result.tracking_code}</b></p></div>{result.audio_saved&&<div className="voice-original-audio"><b><I.AudioLines/> پیام صوتی ثبت‌شده</b><audio controls preload="none" src={API+'/voice-search/requests/'+encodeURIComponent(trackingCode)+'/audio'}/><small>فایل صوتی طبق مدت بایگانی تعیین‌شده توسط مدیر نگهداری می‌شود.</small></div>}{result.transcript&&<div className="table-card voice-transcript-result"><b>متن درخواست</b><p>{result.transcript}</p></div>}{result.status==='FOUND'&&result.results.length>0?<section className="voice-found-results"><h2>قطعات مرتبط در کاتالوگ استاتور</h2><p>این موارد بر اساس نام، کد و مشخصات ثبت‌شده تطبیق داده شده‌اند.</p><div className="voice-result-grid">{result.results.map(item=><article className="table-card voice-result-card" key={item.part_id}><span className="voice-result-source">{item.source==='marketplace_product'?'فروشگاه همکار': 'کاتالوگ استاتور'}</span><h3>{item.name}</h3>{item.source==='marketplace_product'&&item.offers?.[0]?.store_slug&&<a className="voice-open-store" href={'/marketplace-shop/'+encodeURIComponent(item.offers[0].store_slug)}>مشاهده و ورود به فروشگاه {item.offers[0].store_name} <I.ArrowLeft/></a>}{item.source!=='marketplace_product'&&<a className="voice-open-store" href={'/product/'+item.part_id}>مشاهده جزئیات قطعه <I.ArrowLeft/></a>}<p>کد OEM: {item.oem||'ثبت نشده'} · برند: {item.brand||'ثبت نشده'}</p><b>{item.price?Number(item.price).toLocaleString('fa-IR')+' تومان':'قیمت اعلام نشده'}</b><small>{item.source==='marketplace_product'?'موجودی ثبت‌شده فروشگاه:':'موجودی کاتالوگ:'} {Number(item.stock).toLocaleString('fa-IR')}</small>{item.offers?.length>0&&<div className="voice-store-offers"><b>پیشنهاد مغازه‌ها</b>{item.offers.map(offer=><div key={offer.offer_id}><span>{offer.store_name} · {offer.city}</span>{offer.store_slug&&<a href={'/marketplace-shop/'+encodeURIComponent(offer.store_slug)}>ورود به فروشگاه</a>}<strong>{offer.price!==null?Number(offer.price).toLocaleString('fa-IR')+' تومان':'قیمت اعلام نشده'}</strong><small>موجودی: {offer.stock} · ضمانت: {offer.warranty||'اعلام نشده'}</small></div>)}</div>}{item.supplier_sources?.length>0&&<div className="voice-store-offers"><b>منابع تأمین‌کننده و فروشگاه‌ها</b>{item.supplier_sources.map((source,index)=><div key={source.url||index}><span>{source.store_name}</span><strong>{source.price!==null?Number(source.price).toLocaleString("fa-IR")+" "+(source.currency||""):"قیمت اعلام نشده"}</strong><small>{source.verified?"قیمت تأییدشده":"اطلاعات تأییدنشده"} · {source.availability||"وضعیت موجودی اعلام نشده"}</small>{source.url&&<a href={source.url} target="_blank" rel="noreferrer">مشاهده منبع</a>}</div>)}</div>}</article>)}</div></section>:<div className="table-card voice-referral-card"><I.Headset/><h2>ارجاع به کارشناسان تأمین</h2><p>{result.status==='REVIEW'?'متن درخواست از صدای ارسالی استخراج نشد یا جست‌وجو نیازمند بررسی است. درخواست شما ثبت شده است.':'درخواست شما با کد رهگیری بالا ثبت شده است و در صف بررسی قرار گرفت.'}</p><span>وضعیت: {result.status==='REVIEW'?'نیازمند بررسی':'ارجاع‌شده به کارشناسان'}</span></div>}<p className="voice-result-footnote">قیمت یا موجودی تأییدنشده به‌عنوان پیشنهاد قطعی نمایش داده نمی‌شود.</p></main>
}
