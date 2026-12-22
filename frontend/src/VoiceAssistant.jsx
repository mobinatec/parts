import React,{useEffect,useRef,useState} from 'react';
import * as I from 'lucide-react';
const API='/api/v1';
async function request(path,options={}){const token=localStorage.getItem('access_token');const headers={...(options.body instanceof FormData?{}:{'Content-Type':'application/json'}),...(token?{Authorization:'Bearer '+token}:{})};const response=await fetch(API+path,{...options,headers});if(!response.ok){let detail='خطای سرور';try{detail=(await response.json()).detail||detail}catch{}throw new Error(detail)}return response.json()}
export function VoicePartAssistant({go}){
 const [recording,setRecording]=useState(false),[busy,setBusy]=useState(false),[transcribing,setTranscribing]=useState(false),[searching,setSearching]=useState(false);
 const [transcript,setTranscript]=useState(''),[notice,setNotice]=useState('برای شروع، میکروفن را لمس کنید.'),[audioUrl,setAudioUrl]=useState(''),[audioBlob,setAudioBlob]=useState(null),[previewRows,setPreviewRows]=useState([]),[previewDone,setPreviewDone]=useState(false);
 const recorder=useRef(null),chunks=useRef([]),recognition=useRef(null),stream=useRef(null),startedAt=useRef(0),transcriptRef=useRef(''),recordingRef=useRef(false),busyRef=useRef(false),finalizingRef=useRef(false),finalizeTimer=useRef(null),durationRef=useRef(0),audioUrlRef=useRef('');
 const clearFinalize=()=>{if(finalizeTimer.current){clearTimeout(finalizeTimer.current);finalizeTimer.current=null}};
 const setSpokenText=value=>{transcriptRef.current=value;setTranscript(value);setPreviewRows([]);setPreviewDone(false)};
 const stopTracks=()=>{stream.current?.getTracks().forEach(track=>track.stop());stream.current=null};
 const finishRecorder=()=>{
  if(finalizingRef.current)return;
  finalizingRef.current=true;clearFinalize();
  try{if(recorder.current?.state==='recording')recorder.current.stop();else{stopTracks();setNotice('ضبط پایان یافت. متن را بررسی و جست‌وجو کنید.')}}catch{stopTracks()}
 };
 const transcribeDraft=async blob=>{
  if(!blob)return;
  setTranscribing(true);setNotice('در حال تبدیل صدای ضبط‌شده به متن…');
  try{
   const data=new FormData();data.append('audio',blob,'voice-request.webm');
   const result=await request('/voice-search/requests/transcribe',{method:'POST',body:data});
   if(result.transcript){setSpokenText(result.transcript);setNotice('متن از فایل صوتی استخراج شد. متن را بازبینی و سپس جست‌وجو کنید.')}
   else setNotice('تبدیل خودکار متن در دسترس نبود؛ صدای ضبط‌شده را پخش کنید و متن درخواست را در کادر وارد یا اصلاح کنید.');
  }catch(e){setNotice(e.message||'تبدیل صدا به متن انجام نشد؛ می‌توانید متن را دستی وارد کنید.')}
  finally{setTranscribing(false)}
 };
 const submitRequest=async()=>{
  if(busyRef.current)return;
  const spoken=transcriptRef.current.trim();
  if(spoken.length<3){setNotice('ابتدا متن درخواست را بررسی و تکمیل کنید؛ سپس آن را ارسال کنید.');return}
  busyRef.current=true;setBusy(true);setNotice('درخواست در حال ثبت و جست‌وجوی نهایی است…');
  try{
   const data=new FormData();data.append('transcript',spoken);data.append('audio_duration_ms',String(durationRef.current||0));
   if(audioBlob)data.append('audio',audioBlob,'voice-request.webm');
   const result=await request('/voice-search/requests',{method:'POST',body:data});
   go('voice-results/'+result.tracking_code);
  }catch(e){setNotice(e.message||'ارسال درخواست انجام نشد؛ لطفاً دوباره تلاش کنید.')}
  finally{busyRef.current=false;setBusy(false)}
 };
 const previewSearch=async()=>{
  const spoken=transcriptRef.current.trim();
  if(spoken.length<2){setNotice('برای جست‌وجو ابتدا متن درخواست را وارد کنید.');return}
  setSearching(true);setPreviewDone(false);setNotice('در حال جست‌وجوی اولیه در کاتالوگ استاتور…');
  try{
   const query=spoken.replace(/می\s*خواهم|می\s*خوام|میخوام|میخواهم|میخواستم|می\s*خواستم|خواستم|لطفاً|لطفا|برای|خودرو|ماشین|نیاز دارم|لازم دارم|بخرم|قطعه/g,' ').replace(/\s+/g,' ').trim()||spoken;
   const rows=await request('/parts?q='+encodeURIComponent(query));
   setPreviewRows(Array.isArray(rows)?rows.slice(0,8):[]);setPreviewDone(true);
   setNotice(Array.isArray(rows)&&rows.length?'نتایج اولیه پیدا شد؛ موارد را بررسی کنید و سپس درخواست را ارسال کنید.':'در کاتالوگ فعلی نتیجه‌ای پیدا نشد؛ درخواست را می‌توانید برای بررسی کارشناسان ارسال کنید.');
  }catch(e){setNotice(e.message||'جست‌وجوی اولیه انجام نشد.')}
  finally{setSearching(false)}
 };
 const stop=()=>{
  if(!recordingRef.current)return;
  recordingRef.current=false;setRecording(false);setNotice('در حال نهایی‌کردن ضبط و دریافت آخرین بخش متن…');
  try{recognition.current?.stop()}catch{}
  clearFinalize();finalizeTimer.current=setTimeout(finishRecorder,900);
 };
 const start=async()=>{
  if(busyRef.current||recordingRef.current)return;
  if(audioUrlRef.current)URL.revokeObjectURL(audioUrlRef.current);
  audioUrlRef.current='';setAudioUrl('');setAudioBlob(null);setPreviewRows([]);setPreviewDone(false);setSpokenText('');
  chunks.current=[];finalizingRef.current=false;durationRef.current=0;
  setNotice('در حال آماده‌سازی میکروفن…');
  if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){setNotice('ضبط صدا در این مرورگر پشتیبانی نمی‌شود.');return}
  try{
   stream.current=await navigator.mediaDevices.getUserMedia({audio:true});
   const mime=['audio/webm;codecs=opus','audio/webm','audio/mp4'].find(x=>MediaRecorder.isTypeSupported?.(x));
   recorder.current=new MediaRecorder(stream.current,mime?{mimeType:mime}:undefined);
   recorder.current.ondataavailable=e=>{if(e.data?.size)chunks.current.push(e.data)};
   recorder.current.onstop=()=>{
    const blob=new Blob(chunks.current,{type:recorder.current?.mimeType||'audio/webm'});
    durationRef.current=Math.max(0,Date.now()-startedAt.current);
    stopTracks();setRecording(false);setAudioBlob(blob);finalizingRef.current=false;
    if(blob.size){const url=URL.createObjectURL(blob);audioUrlRef.current=url;setAudioUrl(url);setNotice('ضبط آماده بازبینی است. صدا را پخش کنید، متن را بررسی کنید و نتایج جست‌وجو را ببینید.');if(transcriptRef.current.trim().length<3)transcribeDraft(blob)}
    else setNotice('صدایی ضبط نشد؛ دوباره تلاش کنید.');
   };
   recorder.current.start(250);startedAt.current=Date.now();recordingRef.current=true;setRecording(true);
   setNotice('در حال شنیدن… پس از پایان صحبت، دکمه توقف را بزنید؛ درخواست خودکار ارسال نمی‌شود.');
   const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
   if(Speech){
    const rec=new Speech();rec.lang='fa-IR';rec.continuous=true;rec.interimResults=true;
    rec.onresult=e=>{
     let finalText='',interim='';
     for(let i=e.resultIndex||0;i<e.results.length;i++){const value=e.results[i][0]?.transcript||'';if(e.results[i].isFinal)finalText+=value+' ';else interim+=value+' '}
     if(finalText.trim()){const next=(transcriptRef.current+' '+finalText).replace(/\s+/g,' ').trim();setSpokenText(next)}
     else if(interim.trim())setTranscript((transcriptRef.current+' '+interim).replace(/\s+/g,' ').trim());
    };
    rec.onerror=()=>{if(recordingRef.current)setNotice('صدای شما همچنان ضبط می‌شود؛ پس از توقف، تبدیل سمت سرور نیز امتحان خواهد شد.')};
    rec.onend=()=>{if(!recordingRef.current)finishRecorder()};
    recognition.current=rec;try{rec.start()}catch{}
   }
  }catch{
   recordingRef.current=false;setRecording(false);stopTracks();
   setNotice('دسترسی به میکروفن ممکن نشد. مجوز میکروفن مرورگر را بررسی کنید.');
  }
 };
 useEffect(()=>()=>{clearFinalize();try{recognition.current?.stop();if(recorder.current?.state==='recording')recorder.current.stop();stopTracks();if(audioUrlRef.current)URL.revokeObjectURL(audioUrlRef.current)}catch{}},[]);
 return <section className="voice-assistant-card voice-assistant-compact" dir="rtl" aria-label="دستیار صوتی قطعه‌یابی">
  <div className="voice-assistant-copy"><span className="voice-assistant-kicker">STATOUR VOICE FINDER</span><b>قطعه را با صدایت پیدا کن</b><small>درخواستت را بگو، متن و نتیجه جست‌وجو را ببین و بعد ارسال کن.</small></div>
  <div className="voice-assistant-controls"><button type="button" className={'voice-record-button'+(recording?' is-recording':'')} onClick={recording?stop:start} disabled={busy||transcribing} aria-label={recording?'پایان ضبط':'شروع ضبط درخواست صوتی'}>{recording?<I.Square/>:<I.Mic/>}</button><span role="status">{recording?'در حال ضبط…':busy?'در حال ثبت درخواست…':transcribing?'در حال تبدیل صدا به متن…':notice}</span></div>
  {audioUrl&&<div className="voice-original-audio voice-draft-audio"><b><I.AudioLines/> بازبینی صدای ضبط‌شده</b><audio controls preload="metadata" src={audioUrl}/><button type="button" onClick={start} disabled={busy||recording}>ضبط دوباره</button></div>}
  <label className="voice-transcript-label">متن درخواست (قبل از ارسال قابل ویرایش است)<textarea rows="3" value={transcript} onChange={e=>setSpokenText(e.target.value)} placeholder="متن تشخیص‌داده‌شده اینجا نمایش داده می‌شود؛ در صورت نیاز اصلاح کنید…"/></label>
  <div className="voice-assistant-footer"><button type="button" className="primary" onClick={previewSearch} disabled={recording||busy||transcribing||searching||transcript.trim().length<2}>{searching?'در حال جست‌وجو…':'نمایش نتایج جست‌وجو'}</button><button type="button" className="primary" onClick={submitRequest} disabled={recording||busy||transcribing||transcript.trim().length<3}>تأیید و ارسال درخواست</button></div>
  {previewDone&&<div className="voice-preview-results"><b>پیش‌نمایش نتایج کاتالوگ ({previewRows.length})</b>{previewRows.length?<div className="voice-preview-list">{previewRows.map(item=><article key={item.id}><span><strong>{item.name}</strong><small>کد OEM: {item.oem||'ثبت نشده'} · برند: {item.brand||'ثبت نشده'}</small></span><small>{item.price>0?Number(item.price).toLocaleString('fa-IR')+' تومان':'قیمت اعلام نشده'} · موجودی: {Number(item.stock||0).toLocaleString('fa-IR')}</small></article>)}</div>:<p>موردی در کاتالوگ فعلی پیدا نشد. می‌توانید درخواست را برای بررسی کارشناسان ارسال کنید.</p>}</div>}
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
 return <section className="table-card voice-admin-archive" dir="rtl"><div className="dash-card-head"><h3>صف بررسی درخواست‌های صوتی</h3><span>{rows.length.toLocaleString('fa-IR')} درخواست</span></div>{audioUrl&&<audio controls autoPlay src={audioUrl} />}{notice&&<p className="panel-note">{notice}</p>}<div className="voice-admin-list">{rows.map(row=><article key={row.id}><div><b>{row.transcript||'پیام صوتی بدون متن تشخیص‌داده‌شده'}</b><small>رهگیری: {row.tracking_code} · {row.created_at?new Date(row.created_at).toLocaleString('fa-IR'):''}</small><small>وضعیت: {row.status} · {row.results?.length||0} نتیجه جست‌وجو</small>{row.results?.length>0&&<small>نتایج: {row.results.slice(0,5).map(x=>x.name).join('، ')}</small>}</div><div className="voice-admin-actions">{row.audio_path&&<button type="button" onClick={()=>play(row)}>شنیدن پیام</button>}<select value={row.status} onChange={e=>status(row,e.target.value)}><option value="SEARCHING">در حال بررسی</option><option value="FOUND">قطعه پیدا شد</option><option value="REFERRED">ارجاع به تأمین</option><option value="REVIEW">نیازمند بررسی</option><option value="RESOLVED">بررسی تکمیل شد</option></select></div></article>)}</div></section>
}

export function VoiceArchiveAdmin(){
 const [days,setDays]=useState(30),[rows,setRows]=useState([]),[notice,setNotice]=useState(''),[audioUrl,setAudioUrl]=useState(''),[apiKey,setApiKey]=useState(''),[aiModel,setAiModel]=useState(''),[visionModel,setVisionModel]=useState(''),[aiBase,setAiBase]=useState('https://api.openai.com/v1'),[aiEnabled,setAiEnabled]=useState(false);
 const token=()=>localStorage.getItem('access_token');
 const load=async()=>{const headers={Authorization:'Bearer '+token()};const [config,items]=await Promise.all([fetch(API+'/voice-search/admin/config',{headers}).then(x=>x.json()),fetch(API+'/voice-search/admin/requests',{headers}).then(x=>x.json())]);setDays(config.retention_days||30);setAiModel(config.ai_model||'');setVisionModel(config.ai_vision_model||'');setAiBase(config.ai_base_url||'https://api.openai.com/v1');setAiEnabled(!!config.ai_enabled);setRows(Array.isArray(items)?items:[])};
 useEffect(()=>{load().catch(e=>setNotice('بارگذاری آرشیو انجام نشد'))},[]);
 const save=async e=>{e.preventDefault();try{const r=await request('/voice-search/admin/config',{method:'PUT',body:JSON.stringify({retention_days:Number(days),api_key:apiKey||undefined,model:aiModel,vision_model:visionModel,base_url:aiBase})});setDays(r.retention_days);setApiKey('');setAiEnabled(!!r.ai_enabled);setNotice('تنظیمات آرشیو و موتور هوشمند ذخیره شد.')}catch(e){setNotice(e.message)}};
 const status=async(row,value)=>{try{await request('/voice-search/admin/requests/'+row.id,{method:'PATCH',body:JSON.stringify({status:value})});setRows(x=>x.map(v=>v.id===row.id?{...v,status:value}:v))}catch(e){setNotice(e.message)}};
 const removeRequest=async row=>{if(!window.confirm('این درخواست و فایل صوتی ذخیره‌شده آن برای همیشه از سرور حذف شوند؟'))return;try{await request('/voice-search/admin/requests/'+row.id,{method:'DELETE'});setRows(items=>items.filter(item=>item.id!==row.id));setNotice('درخواست و فایل صوتی آن از سرور حذف شد.')}catch(e){setNotice(e.message)}};
 const play=async row=>{try{const r=await fetch(API+'/voice-search/admin/requests/'+row.id+'/audio',{headers:{Authorization:'Bearer '+token()}});if(!r.ok)throw new Error('فایل صوتی موجود نیست یا منقضی شده است.');if(audioUrl)URL.revokeObjectURL(audioUrl);setAudioUrl(URL.createObjectURL(await r.blob()))}catch(e){setNotice(e.message)}};
 useEffect(()=>()=>{if(audioUrl)URL.revokeObjectURL(audioUrl)},[audioUrl]);
 return <section className="table-card voice-admin-archive" dir="rtl"><div className="dash-card-head"><h3>دستیار صوتی و آرشیو درخواست‌ها</h3><span>{rows.length.toLocaleString('fa-IR')} درخواست</span></div><form className="voice-retention-form" onSubmit={save}><label>مدت نگهداری پیام‌های صوتی (روز)<input type="number" min="1" max="3650" value={days} onChange={e=>setDays(e.target.value)}/></label><label>آدرس API سازگار با OpenAI<input type="url" value={aiBase} onChange={e=>setAiBase(e.target.value)} placeholder="https://api.openai.com/v1"/></label><label>نام مدل هوش مصنوعی متنی / تحلیل درخواست<input value={aiModel} onChange={e=>setAiModel(e.target.value)} placeholder="نام مدل ارائه‌دهنده"/></label><label>نام مدل بینایی / تحلیل تصویر<input value={visionModel} onChange={e=>setVisionModel(e.target.value)} placeholder="مدل سازگار با ورودی تصویر؛ خالی = استفاده از مدل اصلی"/></label><label>کلید API (برای جایگزینی وارد کنید)<input type="password" autoComplete="new-password" value={apiKey} onChange={e=>setApiKey(e.target.value)} placeholder={aiEnabled?'کلید ذخیره شده است؛ خالی بگذارید تا حفظ شود':'برای تبدیل سمت سرور در صورت نبود تشخیص مرورگر، کلید API وارد کنید'}/></label><small>{aiEnabled?'کلید و مدل API ذخیره شده‌اند؛ تبدیل فایل صوتی و تحلیل متن از سرویس تنظیم‌شده استفاده می‌کنند.':'تشخیص گفتار مرورگر در اولویت است؛ برای تبدیل فایل صوتی در سمت سرور، کلید API معتبر وارد کنید. تحلیل هوشمند درخواست نیز به مدل متنی نیاز دارد.'}</small><button className="primary" type="submit">ذخیره تنظیمات</button></form>{audioUrl&&<audio controls autoPlay src={audioUrl} />}{notice&&<p className="panel-note">{notice}</p>}<div className="voice-admin-list">{rows.map(row=><article key={row.id}><div><b>{row.transcript||'درخواست صوتی بدون متن تشخیص‌داده‌شده'}</b><small>کد: {row.tracking_code} · {row.created_at?new Date(row.created_at).toLocaleString('fa-IR'):''}</small><small>وضعیت: {row.status} · فایل صوتی: {row.audio_path?'بایگانی شده':'ندارد/منقضی شده'} · {row.results?.length||0} نتیجه جست‌وجو</small>{row.results?.length>0&&<small>نتایج: {row.results.slice(0,5).map(x=>x.name).join('، ')}</small>}</div><div className="voice-admin-actions">{row.audio_path&&<button type="button" onClick={()=>play(row)}>پخش صدا</button>}<select value={row.status} onChange={e=>status(row,e.target.value)}><option value="SEARCHING">در حال جست‌وجو</option><option value="FOUND">پیدا شد</option><option value="REFERRED">ارجاع به کارشناس</option><option value="REVIEW">نیازمند بررسی</option><option value="RESOLVED">بررسی تکمیل شد</option></select><button type="button" className="danger" onClick={()=>removeRequest(row)}>حذف کامل</button></div></article>)}</div></section>
}

export function VoiceSearchResultPage({trackingCode}){
 const [result,setResult]=useState(null),[error,setError]=useState('');
 useEffect(()=>{let alive=true;request('/voice-search/requests/'+encodeURIComponent(trackingCode)).then(x=>{if(alive){setResult(x);const message=x.status==='FOUND'?'نتایج مرتبط پیدا شد. مشخصات و موجودی هر پیشنهاد را بررسی کنید.':x.status==='REVIEW'?'متن درخواست از صدای شما تشخیص داده نشد؛ درخواست برای پیگیری ثبت شده است.':'نتیجه قطعی در جست‌وجوی فعلی پیدا نشد. درخواست شما برای بررسی کارشناسان ثبت شد.';if('speechSynthesis' in window){const utterance=new SpeechSynthesisUtterance(message);utterance.lang='fa-IR';window.speechSynthesis.cancel();window.speechSynthesis.speak(utterance)}}}).catch(e=>{if(alive)setError(e.message)});return()=>{alive=false;window.speechSynthesis?.cancel?.()}},[trackingCode]);
 if(error)return <main className="container page" dir="rtl"><h1>نمایش درخواست ممکن نیست</h1><p>{error}</p></main>;if(!result)return <main className="container page" dir="rtl"><p>در حال دریافت نتیجه درخواست...</p></main>;
 return <main className="container page voice-result-page" dir="rtl"><div className="page-hero"><span className="eyebrow">VOICE SEARCH RESULT</span><h1>{result.status==='FOUND'?'نتایج جست‌وجوی قطعه':result.status==='REVIEW'?'نیازمند تکمیل یا بررسی درخواست':'درخواست شما برای بررسی ثبت شد'}</h1><p>کد رهگیری: <b dir="ltr">{result.tracking_code}</b></p></div>{result.audio_saved&&<div className="voice-original-audio"><b><I.AudioLines/> پیام صوتی ثبت‌شده</b><audio controls preload="none" src={API+'/voice-search/requests/'+encodeURIComponent(trackingCode)+'/audio'}/><small>فایل صوتی طبق مدت بایگانی تعیین‌شده توسط مدیر نگهداری می‌شود.</small></div>}{result.transcript&&<div className="table-card voice-transcript-result"><b>متن درخواست</b><p>{result.transcript}</p></div>}{result.status==='FOUND'&&result.results.length>0?<section className="voice-found-results"><h2>قطعات مرتبط در کاتالوگ استاتور</h2><p>این موارد بر اساس نام، کد و مشخصات ثبت‌شده تطبیق داده شده‌اند.</p><div className="voice-result-grid">{result.results.map(item=><article className="table-card voice-result-card" key={item.part_id}><span className="voice-result-source">{item.source==='marketplace_product'?'فروشگاه همکار': 'کاتالوگ استاتور'}</span><h3>{item.name}</h3>{item.source==='marketplace_product'&&item.offers?.[0]?.store_slug&&<a className="voice-open-store" href={'/marketplace-shop/'+encodeURIComponent(item.offers[0].store_slug)}>مشاهده و ورود به فروشگاه {item.offers[0].store_name} <I.ArrowLeft/></a>}{item.source!=='marketplace_product'&&<a className="voice-open-store" href={'/product/'+item.part_id}>مشاهده جزئیات قطعه <I.ArrowLeft/></a>}<p>کد OEM: {item.oem||'ثبت نشده'} · برند: {item.brand||'ثبت نشده'}</p><b>{item.price?Number(item.price).toLocaleString('fa-IR')+' تومان':'قیمت اعلام نشده'}</b><small>{item.source==='marketplace_product'?'موجودی ثبت‌شده فروشگاه:':'موجودی کاتالوگ:'} {Number(item.stock).toLocaleString('fa-IR')}</small>{item.offers?.length>0&&<div className="voice-store-offers"><b>پیشنهاد مغازه‌ها</b>{item.offers.map(offer=><div key={offer.offer_id}><span>{offer.store_name} · {offer.city}</span>{offer.store_slug&&<a href={'/marketplace-shop/'+encodeURIComponent(offer.store_slug)}>ورود به فروشگاه</a>}<strong>{offer.price!==null?Number(offer.price).toLocaleString('fa-IR')+' تومان':'قیمت اعلام نشده'}</strong><small>موجودی: {offer.stock} · ضمانت: {offer.warranty||'اعلام نشده'}</small></div>)}</div>}{item.supplier_sources?.length>0&&<div className="voice-store-offers"><b>منابع تأمین‌کننده و فروشگاه‌ها</b>{item.supplier_sources.map((source,index)=><div key={source.url||index}><span>{source.store_name}</span><strong>{source.price!==null?Number(source.price).toLocaleString("fa-IR")+" "+(source.currency||""):"قیمت اعلام نشده"}</strong><small>{source.verified?"قیمت تأییدشده":"اطلاعات تأییدنشده"} · {source.availability||"وضعیت موجودی اعلام نشده"}</small>{source.url&&<a href={source.url} target="_blank" rel="noreferrer">مشاهده منبع</a>}</div>)}</div>}</article>)}</div></section>:<div className="table-card voice-referral-card"><I.Headset/><h2>ارجاع به کارشناسان تأمین</h2><p>{result.status==='REVIEW'?'متن درخواست از صدای ارسالی استخراج نشد یا جست‌وجو نیازمند بررسی است. درخواست شما ثبت شده است.':'درخواست شما با کد رهگیری بالا ثبت شده است و در صف بررسی قرار گرفت.'}</p><span>وضعیت: {result.status==='REVIEW'?'نیازمند بررسی':'ارجاع‌شده به کارشناسان'}</span></div>}<p className="voice-result-footnote">قیمت یا موجودی تأییدنشده به‌عنوان پیشنهاد قطعی نمایش داده نمی‌شود.</p></main>
}
