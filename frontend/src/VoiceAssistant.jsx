import React,{useEffect,useRef,useState} from 'react';
import * as I from 'lucide-react';
const API='/api/v1';
async function request(path,options={}){const token=localStorage.getItem('access_token');const headers={...(options.body instanceof FormData?{}:{'Content-Type':'application/json'}),...(token?{Authorization:'Bearer '+token}:{})};const response=await fetch(API+path,{...options,headers});if(!response.ok){let detail='خطای سرور';try{detail=(await response.json()).detail||detail}catch{}throw new Error(detail)}return response.json()}
function createPersianSpeechRecognition(onUpdate){
 const SpeechRecognition=window.SpeechRecognition||window.webkitSpeechRecognition;
 if(!SpeechRecognition)return null;
 const recognition=new SpeechRecognition();recognition.lang='fa-IR';recognition.continuous=true;recognition.interimResults=true;
 let finalText='';
 recognition.onresult=event=>{let interim='';for(let i=event.resultIndex;i<event.results.length;i++){const value=event.results[i][0]?.transcript||'';if(event.results[i].isFinal)finalText+=' '+value;else interim+=' '+value}onUpdate?.((finalText+' '+interim).trim(),finalText.trim())};
 return {recognition,getText:()=>finalText.trim()};
}
function waitForSpeechEnd(promise){return Promise.race([promise||Promise.resolve(''),new Promise(resolve=>setTimeout(()=>resolve(''),1800))])}

export function VoicePartAssistant({go}){
 const [recording,setRecording]=useState(false),[busy,setBusy]=useState(false),[notice,setNotice]=useState('برای شروع، میکروفن را لمس کنید.');
 const recorder=useRef(null),stream=useRef(null),startedAt=useRef(0),recordingRef=useRef(false),busyRef=useRef(false),shouldSubmitRef=useRef(false),speechRef=useRef(null),speechEndRef=useRef(null);
 const stopTracks=()=>{stream.current?.getTracks().forEach(track=>track.stop());stream.current=null};
 const submitRequest=async(blob,durationMs,transcript='')=>{
  if(busyRef.current)return;
  busyRef.current=true;setBusy(true);setNotice(transcript?'متن زنده آماده شد؛ در حال ثبت درخواست…':'صدا دریافت شد؛ در حال تبدیل گفتار به متن…');
  try{
   const data=new FormData();
   data.append('audio_duration_ms',String(durationMs||0));
   data.append('audio',blob,'voice-request.webm');
   if(transcript.trim().length>=3)data.append('transcript',transcript.trim());
   const result=await request('/voice-search/requests',{method:'POST',body:data});
   go('voice-results/'+result.tracking_code);
  }catch(e){setNotice(e.message||'ارسال یا پردازش صدا انجام نشد؛ لطفاً دوباره تلاش کنید.');busyRef.current=false;setBusy(false)}
 };
 const stop=()=>{
  if(!recordingRef.current)return;
  recordingRef.current=false;shouldSubmitRef.current=true;setRecording(false);
  setNotice('ضبط پایان یافت؛ در حال تکمیل متن گفتار…');
  try{speechRef.current?.recognition.stop();if(recorder.current?.state==='recording')recorder.current.stop();else{stopTracks();shouldSubmitRef.current=false;setNotice('ضبط صدا کامل نشد؛ دوباره تلاش کنید.')}}
  catch{stopTracks();shouldSubmitRef.current=false;setNotice('پایان ضبط با خطا روبه‌رو شد.')}
 };
 const start=async()=>{
  if(busyRef.current||recordingRef.current)return;
  shouldSubmitRef.current=false;setNotice('در حال آماده‌سازی میکروفن…');
  if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){setNotice('ضبط صدا در این مرورگر پشتیبانی نمی‌شود.');return}
  try{
   stream.current=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:{ideal:true},noiseSuppression:{ideal:true},autoGainControl:{ideal:true},channelCount:{ideal:1}}});
   const mime=['audio/webm;codecs=opus','audio/webm','audio/mp4'].find(x=>MediaRecorder.isTypeSupported?.(x));
   recorder.current=new MediaRecorder(stream.current,mime?{mimeType:mime}:undefined);
   const chunks=[];
   recorder.current.ondataavailable=e=>{if(e.data?.size)chunks.push(e.data)};
   recorder.current.onerror=()=>{shouldSubmitRef.current=false;recordingRef.current=false;setRecording(false);stopTracks();setNotice('مرورگر هنگام ضبط صدا خطا داد؛ دوباره تلاش کنید.')};
   recorder.current.onstop=async()=>{
    const blob=new Blob(chunks,{type:recorder.current?.mimeType||'audio/webm'}),duration=Math.max(0,Date.now()-startedAt.current);
    const transcript=speechRef.current?await waitForSpeechEnd(speechEndRef.current):'';
    stopTracks();setRecording(false);const submit=shouldSubmitRef.current;shouldSubmitRef.current=false;
    if(submit&&blob.size>0)submitRequest(blob,duration,transcript);else if(submit)setNotice('فایل صوتی خالی است؛ لطفاً دوباره ضبط کنید.');
   };
   recorder.current.start(250);startedAt.current=Date.now();recordingRef.current=true;setRecording(true);
   speechRef.current=createPersianSpeechRecognition((live,final)=>setNotice(final?'متن زنده: '+final:'در حال تشخیص گفتار فارسی… '+live));
   if(speechRef.current){speechEndRef.current=new Promise(resolve=>{speechRef.current.recognition.onend=()=>resolve(speechRef.current?.getText()||'')});try{speechRef.current.recognition.start()}catch{speechRef.current=null;speechEndRef.current=null}}
   setNotice(speechRef.current?'تشخیص زنده فارسی فعال است؛ صحبت کنید و توقف را بزنید.':'در حال ضبط… پس از پایان، فایل برای تبدیل به متن ارسال می‌شود.');
  }catch(e){recordingRef.current=false;setRecording(false);stopTracks();setNotice(e?.name==='NotAllowedError'?'دسترسی میکروفن داده نشد؛ مجوز میکروفن مرورگر را فعال کنید.':'میکروفن در دسترس نیست؛ اتصال و مجوز آن را بررسی کنید.')}
 };
 useEffect(()=>()=>{shouldSubmitRef.current=false;recordingRef.current=false;try{speechRef.current?.recognition.stop();if(recorder.current?.state==='recording')recorder.current.stop()}catch{}stopTracks()},[]);
 return <section className="voice-assistant-card voice-assistant-compact" dir="rtl" aria-label="دستیار صوتی قطعه‌یابی">
  <div className="voice-assistant-copy"><span className="voice-assistant-kicker">STATOUR VOICE FINDER</span><b>قطعه را با صدایت پیدا کن</b><small>ابتدا درخواستت را ضبط کن؛ متن را بازبینی و تأیید می‌کنی و بعد جست‌وجو انجام می‌شود.</small></div>
  <div className="voice-assistant-controls">
   <button type="button" className={'voice-record-button'+(recording?' is-recording':'')} onClick={recording?stop:start} disabled={busy} aria-label={recording?'پایان ضبط':'شروع ضبط درخواست صوتی'}>{recording?<I.Square/>:<I.Mic/>}</button>
   <span role="status">{busy?'در حال تبدیل صدا به متن…':notice}</span>
  </div>
 </section>
}


export function VoiceSymptomAssistant({onTranscript}){
 const [recording,setRecording]=useState(false),[busy,setBusy]=useState(false),[notice,setNotice]=useState('برای شرح مشکل خودرو، میکروفن را لمس کنید.');
 const recorder=useRef(null),stream=useRef(null),startedAt=useRef(0),recordingRef=useRef(false),busyRef=useRef(false),shouldSubmitRef=useRef(false),speechRef=useRef(null),speechEndRef=useRef(null);
 const stopTracks=()=>{stream.current?.getTracks().forEach(track=>track.stop());stream.current=null};
 const submitAudio=async(blob,durationMs)=>{
  if(busyRef.current)return;
  busyRef.current=true;setBusy(true);setNotice('صدا دریافت شد؛ در حال تبدیل گفتار به متن…');
  try{
   const data=new FormData();data.append('audio_duration_ms',String(durationMs||0));data.append('audio',blob,'vehicle-symptom.webm');
   const result=await request('/voice-search/requests/transcribe',{method:'POST',body:data});
   const transcript=String(result.transcript||'').trim();
   if(!transcript)throw new Error('متنی از صدا تشخیص داده نشد؛ لطفاً واضح‌تر ضبط کنید.');
   onTranscript?.(transcript);
  }catch(e){setNotice(e.message||'تبدیل صدا انجام نشد؛ دوباره تلاش کنید.');busyRef.current=false;setBusy(false)}
 };
 const stop=()=>{
  if(!recordingRef.current)return;
  recordingRef.current=false;shouldSubmitRef.current=true;setRecording(false);
  setNotice('ضبط پایان یافت؛ در حال تکمیل متن گفتار…');
  try{speechRef.current?.recognition.stop();if(recorder.current?.state==='recording')recorder.current.stop();else{stopTracks();shouldSubmitRef.current=false;setNotice('ضبط صدا کامل نشد؛ دوباره تلاش کنید.')}}
  catch{stopTracks();shouldSubmitRef.current=false;setNotice('پایان ضبط با خطا روبه‌رو شد.')}
 };
 const start=async()=>{
  if(busyRef.current||recordingRef.current)return;
  shouldSubmitRef.current=false;setNotice('در حال آماده‌سازی میکروفن…');
  if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){setNotice('ضبط صدا در این مرورگر پشتیبانی نمی‌شود.');return}
  try{
   stream.current=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:{ideal:true},noiseSuppression:{ideal:true},autoGainControl:{ideal:true},channelCount:{ideal:1}}});
   const mime=['audio/webm;codecs=opus','audio/webm','audio/mp4'].find(x=>MediaRecorder.isTypeSupported?.(x));
   recorder.current=new MediaRecorder(stream.current,mime?{mimeType:mime}:undefined);
   const chunks=[];
   recorder.current.ondataavailable=e=>{if(e.data?.size)chunks.push(e.data)};
   recorder.current.onerror=()=>{shouldSubmitRef.current=false;recordingRef.current=false;setRecording(false);stopTracks();setNotice('مرورگر هنگام ضبط صدا خطا داد؛ دوباره تلاش کنید.')};
   recorder.current.onstop=async()=>{
    const blob=new Blob(chunks,{type:recorder.current?.mimeType||'audio/webm'}),duration=Math.max(0,Date.now()-startedAt.current);
    const transcript=speechRef.current?await waitForSpeechEnd(speechEndRef.current):'';
    stopTracks();setRecording(false);const submit=shouldSubmitRef.current;shouldSubmitRef.current=false;
    if(submit&&transcript.trim().length>=3){onTranscript?.(transcript.trim());setNotice('متن زنده آماده شد.');}
    else if(submit&&blob.size>0)submitAudio(blob,duration);
    else if(submit)setNotice('فایل صوتی خالی است؛ لطفاً دوباره ضبط کنید.');
   };
   recorder.current.start(250);startedAt.current=Date.now();recordingRef.current=true;setRecording(true);
   speechRef.current=createPersianSpeechRecognition((live,final)=>setNotice(final?'متن زنده: '+final:'در حال تشخیص گفتار فارسی… '+live));
   if(speechRef.current){speechEndRef.current=new Promise(resolve=>{speechRef.current.recognition.onend=()=>resolve(speechRef.current?.getText()||'')});try{speechRef.current.recognition.start()}catch{speechRef.current=null;speechEndRef.current=null}}
   setNotice(speechRef.current?'تشخیص زنده فارسی فعال است؛ مشکل خودرو را توضیح دهید.':'در حال ضبط… پس از پایان، صدا برای تبدیل به متن ارسال می‌شود.');
  }catch(e){recordingRef.current=false;setRecording(false);stopTracks();setNotice(e?.name==='NotAllowedError'?'دسترسی میکروفن داده نشد؛ مجوز میکروفن مرورگر را فعال کنید.':'میکروفن در دسترس نیست؛ اتصال و مجوز آن را بررسی کنید.')}
 };
 useEffect(()=>()=>{shouldSubmitRef.current=false;recordingRef.current=false;try{speechRef.current?.recognition.stop();if(recorder.current?.state==='recording')recorder.current.stop()}catch{}stopTracks()},[]);
 return <section className="symptom-voice-float" dir="rtl" aria-label="عیب‌یابی صوتی خودرو">
  <span className="symptom-voice-icon"><I.Stethoscope/></span>
  <span className="symptom-voice-copy"><b>مشکل خودرو را صوتی توضیح بده</b><small role="status">{busy?'در حال تبدیل صدا به متن…':notice}</small></span>
  <button type="button" className={'symptom-voice-record'+(recording?' is-recording':'')} onClick={recording?stop:start} disabled={busy} aria-label={recording?'پایان ضبط شرح مشکل':'شروع ضبط شرح مشکل'}>{recording?<I.Square/>:<I.Mic/>}</button>
 </section>;
}

export function VoiceExpertInbox(){
 const [rows,setRows]=useState([]),[notice,setNotice]=useState(''),[audioUrl,setAudioUrl]=useState('');
 const token=()=>localStorage.getItem('access_token');
 const load=async()=>{const r=await fetch(API+'/voice-search/expert/requests',{headers:{Authorization:'Bearer '+token()}});if(!r.ok)throw new Error('دریافت صف درخواست‌ها ممکن نشد.');setRows(await r.json())};
 useEffect(()=>{load().catch(e=>setNotice(e.message))},[]);
 const status=async(row,value)=>{try{const r=await request('/voice-search/expert/requests/'+row.id,{method:'PATCH',body:JSON.stringify({status:value})});setRows(x=>x.map(v=>v.id===row.id?{...v,status:r.status}:v))}catch(e){setNotice(e.message)}};
 const play=async row=>{try{const r=await fetch(API+'/voice-search/expert/requests/'+row.id+'/audio',{headers:{Authorization:'Bearer '+token()}});if(!r.ok)throw new Error('فایل صوتی موجود نیست یا منقضی شده است.');setAudioUrl(URL.createObjectURL(await r.blob()))}catch(e){setNotice(e.message)}};
 useEffect(()=>()=>{if(audioUrl)URL.revokeObjectURL(audioUrl)},[audioUrl]);
 return <section className="table-card voice-admin-archive" dir="rtl"><div className="dash-card-head"><h3>صف بررسی درخواست‌های صوتی</h3><span>{rows.length.toLocaleString('fa-IR')} درخواست</span></div>{audioUrl&&<audio controls autoPlay src={audioUrl} />}{notice&&<p className="panel-note">{notice}</p>}<div className="voice-admin-list">{rows.map(row=><article key={row.id}><div><b>{row.transcript||'پیام صوتی بدون متن تشخیص‌داده‌شده'}</b><small>رهگیری: {row.tracking_code} · {row.created_at?new Date(row.created_at).toLocaleString('fa-IR'):''}</small><small>وضعیت: {row.status} · {row.results?.length||0} نتیجه جست‌وجو</small>{row.transcription_error&&<small>خطای تبدیل صدا: {row.transcription_error}</small>}{row.results?.length>0&&<small>نتایج: {row.results.slice(0,5).map(x=>x.name).join('، ')}</small>}</div><div className="voice-admin-actions">{row.audio_path&&<button type="button" onClick={()=>play(row)}>شنیدن پیام</button>}<select value={row.status} onChange={e=>status(row,e.target.value)}><option value="SEARCHING">در حال بررسی</option><option value="FOUND">قطعه پیدا شد</option><option value="REFERRED">ارجاع به تأمین</option><option value="NO_RESULTS">بدون نتیجه جست‌وجو</option><option value="REVIEW">نیازمند بررسی</option><option value="RESOLVED">بررسی تکمیل شد</option></select></div></article>)}</div></section>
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
 return <section className="table-card voice-admin-archive" dir="rtl"><div className="dash-card-head"><h3>دستیار صوتی و آرشیو درخواست‌ها</h3><span>{rows.length.toLocaleString('fa-IR')} درخواست</span></div><form className="voice-retention-form" onSubmit={save}><label>مدت نگهداری پیام‌های صوتی (روز)<input type="number" min="1" max="3650" value={days} onChange={e=>setDays(e.target.value)}/></label><label>آدرس API سازگار با OpenAI<input type="url" value={aiBase} onChange={e=>setAiBase(e.target.value)} placeholder="https://api.openai.com/v1"/></label><label>نام مدل هوش مصنوعی متنی / تحلیل درخواست<input value={aiModel} onChange={e=>setAiModel(e.target.value)} placeholder="نام مدل ارائه‌دهنده"/></label><label>نام مدل بینایی / تحلیل تصویر<input value={visionModel} onChange={e=>setVisionModel(e.target.value)} placeholder="مدل سازگار با ورودی تصویر؛ خالی = استفاده از مدل اصلی"/></label><label>کلید API (برای جایگزینی وارد کنید)<input type="password" autoComplete="new-password" value={apiKey} onChange={e=>setApiKey(e.target.value)} placeholder={aiEnabled?'کلید ذخیره شده است؛ خالی بگذارید تا حفظ شود':'برای تبدیل سمت سرور در صورت نبود تشخیص مرورگر، کلید API وارد کنید'}/></label><small>{aiEnabled?'کلید و مدل API ذخیره شده‌اند؛ تبدیل فایل صوتی و تحلیل متن از سرویس تنظیم‌شده استفاده می‌کنند.':'تشخیص گفتار مرورگر در اولویت است؛ برای تبدیل فایل صوتی در سمت سرور، کلید API معتبر وارد کنید. تحلیل هوشمند درخواست نیز به مدل متنی نیاز دارد.'}</small><button className="primary" type="submit">ذخیره تنظیمات</button></form>{audioUrl&&<audio controls autoPlay src={audioUrl} />}{notice&&<p className="panel-note">{notice}</p>}<div className="voice-admin-list">{rows.map(row=><article key={row.id}><div><b>{row.transcript||'درخواست صوتی بدون متن تشخیص‌داده‌شده'}</b><small>کد: {row.tracking_code} · {row.created_at?new Date(row.created_at).toLocaleString('fa-IR'):''}</small><small>وضعیت: {row.status} · فایل صوتی: {row.audio_path?'بایگانی شده':'ندارد/منقضی شده'} · {row.results?.length||0} نتیجه جست‌وجو</small>{row.transcription_error&&<small>گزارش تبدیل صدا: {row.transcription_error}</small>}{row.results?.length>0&&<small>نتایج: {row.results.slice(0,5).map(x=>x.name).join('، ')}</small>}</div><div className="voice-admin-actions">{row.audio_path&&<button type="button" onClick={()=>play(row)}>پخش صدا</button>}<select value={row.status} onChange={e=>status(row,e.target.value)}><option value="SEARCHING">در حال جست‌وجو</option><option value="FOUND">پیدا شد</option><option value="REFERRED">ارجاع به کارشناس</option><option value="NO_RESULTS">بدون نتیجه جست‌وجو</option><option value="REVIEW">نیازمند بررسی</option><option value="RESOLVED">بررسی تکمیل شد</option></select><button type="button" className="danger" onClick={()=>removeRequest(row)}>حذف کامل</button></div></article>)}</div></section>
}

export function VoiceSearchResultPage({trackingCode}){
 const [result,setResult]=useState(null),[error,setError]=useState(''),[transcript,setTranscript]=useState(''),[busy,setBusy]=useState(false),[notice,setNotice]=useState(''),[recording,setRecording]=useState(false);
 const recorder=useRef(null),stream=useRef(null),recordingRef=useRef(false);
 const token=()=>localStorage.getItem('access_token');
 const stopTracks=()=>{stream.current?.getTracks().forEach(track=>track.stop());stream.current=null};
 const load=async()=>{const value=await request('/voice-search/requests/'+encodeURIComponent(trackingCode));setResult(value);setTranscript(value.transcript||'')};
 useEffect(()=>{let alive=true;request('/voice-search/requests/'+encodeURIComponent(trackingCode)).then(x=>{if(alive){setResult(x);setTranscript(x.transcript||'')}}).catch(e=>{if(alive)setError(e.message)});return()=>{alive=false;recordingRef.current=false;try{if(recorder.current?.state==='recording')recorder.current.stop()}catch{}stopTracks()}},[trackingCode]);
 const saveText=async value=>{const r=await request('/voice-search/requests/'+encodeURIComponent(trackingCode),{method:'PATCH',body:JSON.stringify({transcript:value})});setResult(r);setTranscript(r.transcript||'');return r};
 const confirm=async()=>{if(transcript.trim().length<3){setNotice('لطفاً متن درخواست را کامل کنید.');return}setBusy(true);setNotice('متن تأیید شد؛ در حال جست‌وجو در کاتالوگ و فروشگاه‌ها…');try{const r=await request('/voice-search/requests/'+encodeURIComponent(trackingCode)+'/confirm',{method:'POST',body:JSON.stringify({transcript:transcript.trim()})});setResult(r);setTranscript(r.transcript||'');setNotice(r.status==='FOUND'?'جست‌وجو کامل شد.':r.status==='NO_RESULTS'?'جست‌وجو انجام شد؛ موردی مطابق درخواست پیدا نشد.':'جست‌وجو با خطا روبه‌رو شد؛ می‌توانید متن را اصلاح کنید و دوباره تلاش کنید.')}catch(e){setNotice(e.message)}finally{setBusy(false)}};
 const startRetake=async()=>{
  if(recordingRef.current||busy)return;
  if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){setNotice('ضبط صدا در این مرورگر پشتیبانی نمی‌شود.');return}
  try{
   stream.current=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:{ideal:true},noiseSuppression:{ideal:true},autoGainControl:{ideal:true},channelCount:{ideal:1}}});
   const mime=['audio/webm;codecs=opus','audio/webm','audio/mp4'].find(x=>MediaRecorder.isTypeSupported?.(x));
   recorder.current=new MediaRecorder(stream.current,mime?{mimeType:mime}:undefined);const chunks=[];
   recorder.current.ondataavailable=e=>{if(e.data?.size)chunks.push(e.data)};
   recorder.current.onstop=async()=>{
    const blob=new Blob(chunks,{type:recorder.current?.mimeType||'audio/webm'});stopTracks();recordingRef.current=false;setRecording(false);
    if(!blob.size){setNotice('فایل صوتی خالی است؛ دوباره ضبط کنید.');return}
    setBusy(true);setNotice('صدای جدید در حال تبدیل به متن است…');
    try{const data=new FormData();data.append('audio',blob,'voice-retry.webm');const r=await request('/voice-search/requests/transcribe',{method:'POST',body:data});if(r.transcript){await saveText(r.transcript);setNotice('متن جدید آماده بازبینی است. صدای اصلی درخواست نیز در آرشیو حفظ شده است.')}else setNotice(r.message||'گفتار قابل تشخیصی پیدا نشد؛ دوباره ضبط کنید.')}catch(e){setNotice(e.message)}finally{setBusy(false)}
   };
   recorder.current.start(250);recordingRef.current=true;setRecording(true);setNotice('در حال ضبط دوباره… پس از پایان، توقف را بزنید.');
  }catch(e){stopTracks();recordingRef.current=false;setRecording(false);setNotice(e?.name==='NotAllowedError'?'دسترسی میکروفن داده نشد.':'میکروفن در دسترس نیست.')}
 };
 const stopRetake=()=>{if(recordingRef.current&&recorder.current?.state==='recording')recorder.current.stop()};
 const refer=async()=>{setBusy(true);try{const r=await request('/voice-search/requests/'+encodeURIComponent(trackingCode)+'/refer',{method:'POST'});setResult(r);setNotice('درخواست برای بررسی کارشناس ثبت شد.')}catch(e){setNotice(e.message)}finally{setBusy(false)}};
 if(error)return <main className="container page" dir="rtl"><h1>نمایش درخواست ممکن نیست</h1><p>{error}</p></main>;
 if(!result)return <main className="container page" dir="rtl"><p>در حال دریافت درخواست...</p></main>;
 const pending=result.status==='REVIEW';
 const noResults=result.status==='NO_RESULTS';
 return <main className="container page voice-result-page" dir="rtl">
  <div className="page-hero"><span className="eyebrow">VOICE SEARCH REVIEW</span><h1>{pending?'بازبینی درخواست صوتی':result.status==='FOUND'?'نتایج جست‌وجوی قطعه':noResults?'نتیجه جست‌وجوی قطعه':'درخواست برای بررسی کارشناس ثبت شد'}</h1><p>کد رهگیری: <b dir="ltr">{result.tracking_code}</b></p></div>
  {result.audio_saved&&<div className="voice-original-audio"><b><I.AudioLines/> صدای اصلی درخواست</b><audio controls preload="none" src={API+'/voice-search/requests/'+encodeURIComponent(trackingCode)+'/audio'}/><small>فایل صوتی اصلی طبق مدت بایگانی تعیین‌شده نگهداری می‌شود.</small></div>}
  {pending&&<section className="table-card voice-review-card">
   <h2>متن تشخیص‌داده‌شده</h2><p>لطفاً بررسی کنید آیا متن زیر همان قطعه‌ای است که درخواست کرده‌اید؟ جست‌وجو فقط پس از تأیید شما انجام می‌شود.</p>
   <label className="voice-review-label">متن درخواست را در صورت نیاز اصلاح کنید<textarea value={transcript} onChange={e=>setTranscript(e.target.value)} rows={3} maxLength={4000} placeholder="مثلاً: روغن ترمز ال نود می‌خواهم"/></label>
   {result.transcription_error&&<p className="voice-review-error">{result.transcription_error}</p>}
   <div className="voice-review-actions"><button type="button" onClick={recording?stopRetake:startRetake} disabled={busy}>{recording?<><I.Square/> توقف ضبط</>:<><I.Mic/> ضبط دوباره صدا</>}</button><button type="button" className="primary" onClick={confirm} disabled={busy||transcript.trim().length<3}><I.Search/> تأیید متن و جست‌وجو</button></div>
   {notice&&<p className="voice-assistant-notice" role="status">{notice}</p>}
  </section>}
  {result.status==='SEARCHING'&&<div className="table-card voice-referral-card"><p>درخواست در حال جست‌وجو است؛ چند لحظه دیگر صفحه را تازه‌سازی کنید.</p><button type="button" onClick={()=>load().catch(e=>setNotice(e.message))}>تازه‌سازی وضعیت</button></div>}
  {result.transcript&&!pending&&<div className="table-card voice-transcript-result"><b>متن تأییدشده درخواست</b><p>{result.transcript}</p></div>}
  {result.status==='FOUND'&&result.results?.length>0?<section className="voice-found-results"><h2>قطعات مرتبط در کاتالوگ استاتور</h2><p>این موارد بر اساس نام، کد و مشخصات ثبت‌شده تطبیق داده شده‌اند.</p><div className="voice-result-grid">{result.results.map(item=><article className="table-card voice-result-card" key={item.part_id}><span className="voice-result-source">{item.source==='marketplace_product'?'فروشگاه همکار':'کاتالوگ استاتور'}</span><h3>{item.name}</h3>{item.source==='marketplace_product'&&item.offers?.[0]?.store_slug&&<a className="voice-open-store" href={'/marketplace-shop/'+encodeURIComponent(item.offers[0].store_slug)}>مشاهده و ورود به فروشگاه {item.offers[0].store_name} <I.ArrowLeft/></a>}{item.source!=='marketplace_product'&&<a className="voice-open-store" href={'/product/'+item.part_id}>مشاهده جزئیات قطعه <I.ArrowLeft/></a>}<p>کد OEM: {item.oem||'ثبت نشده'} · برند: {item.brand||'ثبت نشده'}</p><b>{item.price?Number(item.price).toLocaleString('fa-IR')+' تومان':'قیمت اعلام نشده'}</b><small>{item.source==='marketplace_product'?'موجودی ثبت‌شده فروشگاه:':'موجودی کاتالوگ:'} {Number(item.stock).toLocaleString('fa-IR')}</small>{item.offers?.length>0&&<div className="voice-store-offers"><b>پیشنهاد مغازه‌ها</b>{item.offers.map(offer=><div key={offer.offer_id}><span>{offer.store_name} · {offer.city}</span>{offer.store_slug&&<a href={'/marketplace-shop/'+encodeURIComponent(offer.store_slug)}>ورود به فروشگاه</a>}<strong>{offer.price!==null?Number(offer.price).toLocaleString('fa-IR')+' تومان':'قیمت اعلام نشده'}</strong><small>موجودی: {offer.stock} · ضمانت: {offer.warranty||'اعلام نشده'}</small></div>)}</div>}{item.supplier_sources?.length>0&&<div className="voice-store-offers"><b>منابع تأمین‌کننده و فروشگاه‌ها</b>{item.supplier_sources.map((source,index)=><div key={source.url||index}><span>{source.store_name}</span><strong>{source.price!==null?Number(source.price).toLocaleString('fa-IR')+' '+(source.currency||''):'قیمت اعلام نشده'}</strong><small>{source.verified?'قیمت تأییدشده':'اطلاعات تأییدنشده'} · {source.availability||'وضعیت موجودی اعلام نشده'}</small>{source.url&&<a href={source.url} target="_blank" rel="noreferrer">مشاهده منبع</a>}</div>)}</div>}</article>)}</div></section>:null}
  {noResults&&<section className="table-card voice-referral-card"><I.SearchX/><h2>مورد مطابق درخواست پیدا نشد</h2><p>در جست‌وجوی کاتالوگ و فروشگاه‌های فعال، نتیجه‌ای مطابق متن تأییدشده پیدا نشد. می‌توانید درخواست را برای بررسی کارشناس بفرستید؛ این کار اختیاری است.</p><button type="button" className="primary" onClick={refer} disabled={busy}><I.Headset/> درخواست بررسی کارشناس</button></section>}
  {result.status==='REFERRED'&&<section className="table-card voice-referral-card"><I.Headset/><h2>درخواست برای بررسی کارشناس ثبت شد</h2><p>کارشناسان تأمین درخواست شما را بررسی می‌کنند.</p></section>}
  {notice&&!pending&&<p className="voice-result-footnote" role="status">{notice}</p>}
  <p className="voice-result-footnote">قیمت یا موجودی تأییدنشده به‌عنوان پیشنهاد قطعی نمایش داده نمی‌شود.</p>
 </main>
}
