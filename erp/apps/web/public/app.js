(()=>{
 const titles={home:"نمای کلی سازمان",workflow:"گردش‌کار و وظایف",commerce:"فروش و سفارش‌های استاتور",finance:"مالی و خزانه‌داری",inventory:"انبار و کالا",hr:"منابع انسانی",org:"سازمان و دسترسی‌ها",reports:"گزارش‌ها"};
 function show(id){if(!titles[id])return;document.querySelectorAll(".view").forEach(x=>x.classList.toggle("active",x.id===id));document.querySelectorAll(".nav button").forEach(x=>x.classList.toggle("active",x.dataset.view===id));document.getElementById("pageTitle").textContent=titles[id];}
 document.querySelectorAll("[data-view]").forEach(b=>b.addEventListener("click",()=>show(b.dataset.view)));
 document.querySelectorAll("[data-view-link]").forEach(b=>b.addEventListener("click",()=>show(b.dataset.viewLink)));
 const localStaging=(location.hostname==="127.0.0.1"||location.hostname==="localhost")&&location.port==="18260";
 const api=localStaging?"http://127.0.0.1:18250":"https://api.erp.partstator.ir";
 async function check(){const dot=document.getElementById("healthDot"),label=document.getElementById("healthText"),desc=document.getElementById("connectionText");try{const r=await fetch(api+"/health",{headers:{Accept:"application/json"},cache:"no-store"});if(!r.ok)throw new Error("HTTP "+r.status);dot.classList.add("ok");label.textContent="هسته ERP در دسترس";desc.textContent="Gateway پاسخ‌گو است؛ دریافت داده‌های سازمانی نیازمند ورود امن است.";}catch(e){dot.classList.remove("ok");label.textContent="عدم تایید ارتباط";desc.textContent="وضعیت API از مرورگر تایید نشد. داده‌ها مخفی باقی می‌مانند.";}}
 check();
(()=>{
 const issuer=localStaging?"http://127.0.0.1:18240/realms/statour":"https://identity.partstator.ir/realms/statour",apiBase=api,clientId="erp-web";
 let token=null,refreshToken=null,refreshing=null,tenants=[],activeTenant="";
 const $=id=>document.getElementById(id);
 const b64url=b=>btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g,"-").replace(/\//g,"_").replace(/=+$/,"");
 const random=n=>{const b=new Uint8Array(n);crypto.getRandomValues(b);return b64url(b)};
 const decode=t=>JSON.parse(decodeURIComponent(escape(atob(t.split(".")[1].replace(/-/g,"+").replace(/_/g,"/")))));
 async function sha(s){return crypto.subtle.digest("SHA-256",new TextEncoder().encode(s))}
 async function login(){const verifier=random(48),state=random(24),nonce=random(24);sessionStorage.setItem("erp_pkce",verifier);sessionStorage.setItem("erp_state",state);sessionStorage.setItem("erp_nonce",nonce);const challenge=b64url(await sha(verifier)),u=new URL(issuer+"/protocol/openid-connect/auth");Object.entries({client_id:clientId,response_type:"code",scope:"openid",redirect_uri:location.origin+"/",state,nonce,code_challenge:challenge,code_challenge_method:"S256"}).forEach(([k,v])=>u.searchParams.set(k,v));location.assign(u.toString())}
 async function refreshAccessToken(){if(!refreshToken){token=null;$("loginBtn").style.display="inline-block";$("logoutBtn").style.display="none";throw new Error("نشست ورود پایان یافته است؛ دوباره وارد شوید.")}if(!refreshing)refreshing=(async()=>{const body=new URLSearchParams({grant_type:"refresh_token",client_id:clientId,refresh_token:refreshToken});const response=await fetch(issuer+"/protocol/openid-connect/token",{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},body});if(!response.ok){token=null;refreshToken=null;$("loginBtn").style.display="inline-block";$("logoutBtn").style.display="none";throw new Error("تمدید نشست ممکن نشد؛ دوباره وارد شوید.")}const data=await response.json();token=data.access_token;refreshToken=data.refresh_token||refreshToken})();try{await refreshing}finally{refreshing=null}}
 async function request(path,options={},retried=false){const headers={...(options.headers||{}),Authorization:"Bearer "+token};if(activeTenant)headers["X-Tenant-ID"]=activeTenant;const init={...options,headers,cache:"no-store"};if(Object.prototype.hasOwnProperty.call(options,"json")){headers["Content-Type"]="application/json";init.body=JSON.stringify(options.json);delete init.json;}let r=await fetch(apiBase+path,init);if(r.status===401&&refreshToken&&!retried){await refreshAccessToken();return request(path,options,true)}const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.detail||d.message||("خطای API: "+r.status));return d}
 function setMetric(id,hint,value,desc){$(id).textContent=value;$(hint).textContent=desc}
 function renderRows(id,rows,columns,empty){const host=$(id);if(!Array.isArray(rows)||!rows.length){host.className="empty";host.textContent=empty;return}const wrap=document.createElement("div");wrap.className="tablebox";const t=document.createElement("table"),head=document.createElement("thead"),hr=document.createElement("tr");columns.forEach(c=>{const th=document.createElement("th");th.textContent=c.label;hr.appendChild(th)});head.appendChild(hr);t.appendChild(head);const body=document.createElement("tbody");rows.slice(0,30).forEach(row=>{const tr=document.createElement("tr");columns.forEach(c=>{const td=document.createElement("td");td.textContent=String(c.value(row)??"—");tr.appendChild(td)});body.appendChild(tr)});t.appendChild(body);wrap.appendChild(t);host.className="";host.replaceChildren(wrap)}

 function renderSettlements(rows,accounts){
  const host=$("settlementData");host.replaceChildren();
  if(!Array.isArray(rows)||!rows.length){host.className="empty";host.textContent="درخواست تسویه‌ای ثبت نشده است.";return}
  host.className="tablebox";const table=document.createElement("table"),head=document.createElement("thead"),hr=document.createElement("tr");
  ["شناسه","شریک","مبلغ","ارز","وضعیت","مقصد","تاریخ","اقدام"].forEach(label=>{const th=document.createElement("th");th.textContent=label;hr.appendChild(th)});head.appendChild(hr);table.appendChild(head);
  const body=document.createElement("tbody"),role=tenants.find(t=>t.id===activeTenant)?.role||"viewer",canPay=["owner","admin","finance"].includes(role);
  rows.forEach(row=>{const tr=document.createElement("tr"),values=[row.id,row.partner_id,Number(row.amount_minor||0).toLocaleString("fa-IR"),row.currency,row.status,row.destination_ref,row.created_at?new Date(row.created_at).toLocaleString("fa-IR"):"—"];
   values.forEach(value=>{const td=document.createElement("td");td.textContent=String(value??"—");tr.appendChild(td)});
   const cell=document.createElement("td");
   if(canPay&&row.status==="PENDING"){const button=document.createElement("button");button.type="button";button.className="btn secondary";button.textContent="تأیید تسویه";button.addEventListener("click",async()=>{if(!window.confirm("تسویه "+row.id+" تأیید و مبلغ آن از مانده قابل پرداخت رزرو شود؟"))return;button.disabled=true;try{await request("/api/v1/finance/settlements/"+encodeURIComponent(row.id)+"/approve",{method:"POST"});await loadDashboard()}catch(error){button.textContent=error.message;button.disabled=false}});cell.appendChild(button)}
   if(canPay&&row.status==="APPROVED"){const select=document.createElement("select");select.className="field";select.style.minWidth="150px";select.add(new Option("حساب بانکی/صندوق",""));accounts.filter(a=>a.active&&a.account_type==="ASSET"&&a.currency===row.currency).forEach(a=>select.add(new Option(a.code+" · "+a.name,a.code)));const button=document.createElement("button");button.type="button";button.className="btn";button.textContent="ثبت پرداخت";button.style.marginTop="5px";button.addEventListener("click",async()=>{if(!select.value){window.alert("ابتدا حساب بانکی یا صندوق متناسب با ارز تسویه را انتخاب کنید.");return}if(!window.confirm("ثبت پرداخت تسویه "+row.id+" از حساب "+select.value+"؟ با این کار سند مالی پرداخت ثبت می‌شود."))return;button.disabled=true;try{await request("/api/v1/finance/settlements/"+encodeURIComponent(row.id)+"/paid?bank_account_code="+encodeURIComponent(select.value),{method:"POST"});await loadDashboard()}catch(error){button.textContent=error.message;button.disabled=false}});cell.append(select,button)}
   tr.appendChild(cell);body.appendChild(tr);
  });
  table.appendChild(body);host.appendChild(table);
 }
 function renderJournals(rows){
  const host=$("financeData");host.replaceChildren();
  if(!Array.isArray(rows)||!rows.length){host.className="empty";host.textContent="سند مالی ثبت‌شده‌ای وجود ندارد.";return}
  host.className="tablebox";const table=document.createElement("table"),head=document.createElement("thead"),hr=document.createElement("tr");
  ["شماره سند","شرح","وضعیت","تاریخ","اقدام"].forEach(label=>{const th=document.createElement("th");th.textContent=label;hr.appendChild(th)});head.appendChild(hr);table.appendChild(head);
  const body=document.createElement("tbody"),role=tenants.find(t=>t.id===activeTenant)?.role||"viewer";
  rows.forEach(entry=>{const tr=document.createElement("tr"),values=[entry.reference||entry.id,entry.description,entry.status,entry.created_at?new Date(entry.created_at).toLocaleString("fa-IR"):"—"];
   values.forEach(value=>{const td=document.createElement("td");td.textContent=String(value??"—");tr.appendChild(td)});
   const cell=document.createElement("td");
   if(entry.status==="POSTED"&&!entry.reversal_of_id&&["owner","admin","finance"].includes(role)){const button=document.createElement("button");button.type="button";button.className="btn secondary";button.textContent="معکوس‌سازی سند";button.addEventListener("click",async()=>{if(!window.confirm("سند "+(entry.reference||entry.id)+" با یک سند معکوس جدید اصلاح شود؟ سند اصلی حذف یا ویرایش نخواهد شد."))return;button.disabled=true;try{await request("/api/v1/finance/journal-entries/"+encodeURIComponent(entry.id)+"/reverse",{method:"POST"});await loadDashboard()}catch(error){button.textContent=error.message;button.disabled=false}});cell.appendChild(button)}
   tr.appendChild(cell);body.appendChild(tr);
  });
  table.appendChild(body);host.appendChild(table);
 }
 function renderTasks(rows){
  const host=$("workflowData");host.replaceChildren();
  if(!Array.isArray(rows)||!rows.length){host.className="empty";host.textContent="وظیفه‌ای ثبت نشده است.";return}
  host.className="tablebox";const table=document.createElement("table"),head=document.createElement("thead"),trh=document.createElement("tr");
  ["وظیفه","وضعیت","اولویت","مسئول","ثبت","اقدام"].forEach(label=>{const th=document.createElement("th");th.textContent=label;trh.appendChild(th)});head.appendChild(trh);table.appendChild(head);
  const body=document.createElement("tbody"),role=tenants.find(t=>t.id===activeTenant)?.role||"viewer",subject=decode(token).sub;
  rows.forEach(task=>{const tr=document.createElement("tr"),values=[task.title,task.status,task.priority,task.assignee_subject||"—",task.created_at?new Date(task.created_at).toLocaleString("fa-IR"):"—"];
   values.forEach(value=>{const td=document.createElement("td");td.textContent=String(value);tr.appendChild(td)});
   const cell=document.createElement("td"),canEdit=["owner","admin"].includes(role)||task.assignee_subject===subject;
   const next=task.status==="open"?[["شروع","in_progress"],["اتمام","completed"]]:task.status==="in_progress"?[["مسدود","blocked"],["اتمام","completed"]]:task.status==="blocked"?[["ادامه","in_progress"]]:[];
   if(canEdit)next.forEach(([label,status])=>{const button=document.createElement("button");button.type="button";button.className="btn secondary";button.style.marginLeft="5px";button.textContent=label;button.addEventListener("click",async()=>{button.disabled=true;try{await request("/api/v1/workflow/tasks/"+encodeURIComponent(task.id),{method:"PATCH",json:{status}});await loadDashboard()}catch(error){button.textContent=error.message;button.disabled=false}});cell.appendChild(button)});
   tr.appendChild(cell);body.appendChild(tr);
  });
  table.appendChild(body);host.appendChild(table);
 }
 function renderActionQueue(id,rows,kind){
  const host=$(id);host.replaceChildren();
  if(!Array.isArray(rows)||!rows.length){host.className="empty";host.textContent="رکوردی در انتظار بررسی نیست.";return}
  host.className="tablebox";const table=document.createElement("table"),thead=document.createElement("thead"),head=document.createElement("tr");
  const labels=kind==="product"?["SKU","نام کالا","واحد","عملیات"]:kind==="order"?["شناسه سفارش","مبلغ منبع","وضعیت سفارش","پرداخت","عملیات"]:["نوع","نام","شهر","عملیات"];
  labels.forEach(label=>{const th=document.createElement("th");th.textContent=label;head.appendChild(th)});thead.appendChild(head);table.appendChild(thead);
  const body=document.createElement("tbody");
  rows.forEach(row=>{const data=row.payload||{},tr=document.createElement("tr");
   const values=kind==="product"?[data.sku||"—",data.name||"—",data.unit||"piece"]:kind==="order"?[row.external_id,data.total||"—",data.status||"—",data.payment_status||"—"]:[row.entity_type==="customer"?"مشتری":"تأمین‌کننده",data.name||"—",data.city||"—"];
   values.forEach(value=>{const td=document.createElement("td");td.textContent=String(value);tr.appendChild(td)});
   const actionCell=document.createElement("td"),button=document.createElement("button"),note=document.createElement("span");button.type="button";button.className="btn";button.textContent=kind==="product"?"ثبت قلم در ERP":kind==="order"?"ایجاد پیش‌نویس فاکتور":"ثبت شریک مالی";note.className="hint";note.style.marginRight="8px";
   button.addEventListener("click",async()=>{const question=kind==="product"?"قلم کالا در ERP ثبت و به شناسه استاتور متصل شود؟ موجودی اولیه ایجاد نخواهد شد.":kind==="order"?"برای این سفارش یک پیش‌نویس فاکتور در ERP ساخته شود؟ این کار وجه دریافتی یا تسویه فروشنده ثبت نمی‌کند.":"شریک تجاری در دفتر اشخاص مالی ثبت شود؟ هیچ سند یا مانده مالی ایجاد نخواهد شد.";if(!window.confirm(question))return;button.disabled=true;button.textContent="در حال ثبت…";try{const action=kind==="product"?"apply-product":kind==="order"?"apply-order":"apply-partner";const result=await request("/api/v1/platform/integrations/parts/records/"+encodeURIComponent(row.id)+"/"+action,{method:"POST"});note.textContent=kind==="order"?"پیش‌نویس فاکتور "+(result.internal_id||""):"ثبت شد";await loadDashboard()}catch(error){note.textContent=error.message;button.disabled=false;button.textContent="تلاش دوباره"}});
   actionCell.append(button,note);tr.appendChild(actionCell);body.appendChild(tr);
  });
  table.appendChild(body);host.appendChild(table);
 }
 async function loadIntegrationQueues(){
  const query="&tenant_id="+encodeURIComponent(activeTenant)+"&status=staged&limit=100";
  const [products,customers,suppliers,sellers,payments,orders]=await Promise.all([
   request("/api/v1/platform/integrations/parts/records?entity_type=product"+query),
   request("/api/v1/platform/integrations/parts/records?entity_type=customer"+query),
   request("/api/v1/platform/integrations/parts/records?entity_type=supplier"+query),
   request("/api/v1/platform/integrations/parts/records?entity_type=seller"+query),
   request("/api/v1/platform/integrations/parts/records?entity_type=payment"+query),
   request("/api/v1/platform/integrations/parts/records?entity_type=order"+query)
  ]);
  renderActionQueue("stagedProducts",products,"product");
  renderActionQueue("stagedPartners",[...customers,...suppliers],"partner");
  renderActionQueue("stagedOrders",orders,"order");
  renderRows("stagedStores",sellers,[{label:"شناسه",value:x=>x.external_id},{label:"نام فروشگاه",value:x=>x.payload?.name},{label:"شهر",value:x=>x.payload?.city},{label:"وضعیت",value:x=>x.payload?.status},{label:"کمیسیون",value:x=>x.payload?.commission_rate}],"فروشگاه در انتظار بررسی وجود ندارد.");
  renderRows("stagedPayments",payments,[{label:"شناسه پرداخت",value:x=>x.external_id},{label:"سفارش",value:x=>x.payload?.order_external_id},{label:"مبلغ",value:x=>x.payload?.amount},{label:"وضعیت",value:x=>x.payload?.status},{label:"درگاه",value:x=>x.payload?.gateway},{label:"تاریخ",value:x=>x.payload?.created_at?new Date(x.payload.created_at).toLocaleString("fa-IR"):"—"}],"پرداختی در انتظار بررسی وجود ندارد.");
 }
 function renderPayslips(run,slips,employees){
  const host=$("payrollDetails");host.replaceChildren();
  if(!Array.isArray(slips)||!slips.length){host.className="empty";host.textContent="برای این دوره فیشی محاسبه نشده است.";return}
  host.className="tablewrap";const table=document.createElement("table"),head=document.createElement("thead"),hr=document.createElement("tr");
  ["کارمند","حقوق پایه","پورسانت","اضافات","کسورات","خالص پرداختی","ارز","اقدام"].forEach(label=>{const th=document.createElement("th");th.textContent=label;hr.appendChild(th)});head.appendChild(hr);table.appendChild(head);
  const body=document.createElement("tbody"),names=new Map(employees.map(x=>[x.id,(x.first_name||"")+" "+(x.last_name||"")])),role=tenants.find(t=>t.id===activeTenant)?.role||"viewer",canAdjust=run.status==="draft"&&["owner","admin","hr"].includes(role);
  slips.forEach(slip=>{const tr=document.createElement("tr"),values=[names.get(slip.employee_id)||slip.employee_id,Number(slip.base_salary||0).toLocaleString("fa-IR"),Number(slip.commission_total||0).toLocaleString("fa-IR")];
   values.forEach(value=>{const td=document.createElement("td");td.textContent=String(value);tr.appendChild(td)});
   const additions=document.createElement("input"),deductions=document.createElement("input");[additions,deductions].forEach(input=>{input.type="number";input.min="0";input.step="1";input.className="field";input.style.minWidth="100px"});
   additions.value=slip.additions||"0";deductions.value=slip.deductions||"0";
   const addCell=document.createElement("td"),deductCell=document.createElement("td");if(canAdjust){addCell.appendChild(additions);deductCell.appendChild(deductions)}else{addCell.textContent=Number(slip.additions||0).toLocaleString("fa-IR");deductCell.textContent=Number(slip.deductions||0).toLocaleString("fa-IR")}
   tr.append(addCell,deductCell);
   [Number(slip.net_pay||0).toLocaleString("fa-IR"),slip.currency].forEach(value=>{const td=document.createElement("td");td.textContent=String(value);tr.appendChild(td)});
   const action=document.createElement("td");if(canAdjust){const save=document.createElement("button");save.type="button";save.className="btn secondary";save.textContent="ذخیره اصلاح";save.addEventListener("click",async()=>{save.disabled=true;try{await request("/api/v1/hr/payroll/payslips/"+encodeURIComponent(slip.id)+"/adjustments",{method:"PATCH",json:{additions:additions.value||"0",deductions:deductions.value||"0"}});const refreshed=await request("/api/v1/hr/payroll/runs/"+encodeURIComponent(run.id)+"/payslips");renderPayslips(run,refreshed,employees)}catch(error){save.textContent=error.message;save.disabled=false}});action.appendChild(save)}
   tr.appendChild(action);body.appendChild(tr);
  });
  table.appendChild(body);host.appendChild(table);
 }
 function renderPayrollRuns(rows,employees){
  const host=$("payrollData");host.replaceChildren();
  if(!Array.isArray(rows)||!rows.length){host.className="empty";host.textContent="دوره حقوقی ثبت نشده است.";return}
  host.className="tablewrap";const table=document.createElement("table"),head=document.createElement("thead"),hr=document.createElement("tr");
  ["دوره","تقویم","شروع","پایان","وضعیت","اقدام"].forEach(label=>{const th=document.createElement("th");th.textContent=label;hr.appendChild(th)});head.appendChild(hr);table.appendChild(head);
  const body=document.createElement("tbody"),role=tenants.find(t=>t.id===activeTenant)?.role||"viewer",canFinalize=["owner","admin","hr"].includes(role),names=new Map(employees.map(x=>[x.id,(x.first_name||"")+" "+(x.last_name||"")]));
  rows.forEach(run=>{const tr=document.createElement("tr"),values=[run.period_key,run.calendar_system==="jalali"?"شمسی":"میلادی",new Date(run.period_start+"T00:00:00Z").toLocaleDateString("fa-IR"),new Date(run.period_end+"T00:00:00Z").toLocaleDateString("fa-IR"),run.status];
   values.forEach(value=>{const td=document.createElement("td");td.textContent=String(value);tr.appendChild(td)});
   const cell=document.createElement("td"),slipsButton=document.createElement("button");slipsButton.type="button";slipsButton.className="btn secondary";slipsButton.textContent="مشاهده فیش‌ها";slipsButton.addEventListener("click",async()=>{slipsButton.disabled=true;try{const slips=await request("/api/v1/hr/payroll/runs/"+encodeURIComponent(run.id)+"/payslips");renderPayslips(run,slips,employees)}catch(error){$("payrollDetails").textContent="دریافت فیش‌ها ناموفق: "+error.message}finally{slipsButton.disabled=false}});cell.appendChild(slipsButton);
   if(canFinalize&&run.status==="draft"){const finalize=document.createElement("button");finalize.type="button";finalize.className="btn";finalize.style.marginRight="5px";finalize.textContent="نهایی‌سازی";finalize.addEventListener("click",async()=>{try{const slips=await request("/api/v1/hr/payroll/runs/"+encodeURIComponent(run.id)+"/payslips");if(!slips.length){window.alert("این دوره فیشی ندارد و قابل نهایی‌سازی نیست.");return}if(!window.confirm("دوره "+run.period_key+" با "+slips.length+" فیش نهایی شود؟ پورسانت‌های تأییدشده در این دوره به وضعیت پرداخت حقوق منتقل می‌شوند."))return;finalize.disabled=true;await request("/api/v1/hr/payroll/runs/"+encodeURIComponent(run.id)+"/finalize",{method:"POST"});await loadDashboard()}catch(error){finalize.textContent=error.message;finalize.disabled=false}});cell.appendChild(finalize)}
   tr.appendChild(cell);body.appendChild(tr);
  });
  table.appendChild(body);host.appendChild(table);
 }
 function renderHRApprovals(id,rows,kind,employees){
  const host=$(id);host.replaceChildren();
  if(!Array.isArray(rows)||!rows.length){host.className="empty";host.textContent=kind==="leave"?"درخواست مرخصی در انتظار بررسی وجود ندارد.":"پورسانت در انتظار بررسی وجود ندارد.";return}
  host.className="tablewrap";const table=document.createElement("table"),head=document.createElement("thead"),hr=document.createElement("tr");
  const labels=kind==="leave"?["کارمند","نوع مرخصی","از","تا","شرح","اقدام"]:["کارمند","تاریخ","مبلغ","ارز","منبع","مرجع","اقدام"];
  labels.forEach(label=>{const th=document.createElement("th");th.textContent=label;hr.appendChild(th)});head.appendChild(hr);table.appendChild(head);
  const body=document.createElement("tbody"),names=new Map(employees.map(x=>[x.id,(x.first_name||"")+" "+(x.last_name||"")])),role=tenants.find(t=>t.id===activeTenant)?.role||"viewer",canReview=["owner","admin","hr"].includes(role);
  rows.forEach(row=>{const tr=document.createElement("tr"),values=kind==="leave"?[names.get(row.employee_id)||row.employee_id,row.leave_type,new Date(row.starts_on+"T00:00:00Z").toLocaleDateString("fa-IR"),new Date(row.ends_on+"T00:00:00Z").toLocaleDateString("fa-IR"),row.note||"—"]:[names.get(row.employee_id)||row.employee_id,new Date(row.earned_on+"T00:00:00Z").toLocaleDateString("fa-IR"),Number(row.amount||0).toLocaleString("fa-IR"),row.currency,row.source_type,row.source_reference||"—"];
   values.forEach(value=>{const td=document.createElement("td");td.textContent=String(value);tr.appendChild(td)});
   const cell=document.createElement("td");
   if(canReview){[["تأیید",true],["رد",false]].forEach(([label,approved])=>{const button=document.createElement("button");button.type="button";button.className="btn secondary";button.style.marginLeft="5px";button.textContent=label;button.addEventListener("click",async()=>{if(!window.confirm((kind==="leave"?"درخواست مرخصی":"پورسانت")+" "+(approved?"تأیید":"رد")+" شود؟"))return;button.disabled=true;try{const route=kind==="leave"?"leave-requests":"commissions";await request("/api/v1/hr/"+route+"/"+encodeURIComponent(row.id)+"/decision?approved="+approved,{method:"POST"});await loadDashboard()}catch(error){button.textContent=error.message;button.disabled=false}});cell.appendChild(button)})}
   tr.appendChild(cell);body.appendChild(tr);
  });
  table.appendChild(body);host.appendChild(table);
 }
 async function loadHRRecords(employees){
  const now=new Date(),pad=n=>String(n).padStart(2,"0"),start=now.getFullYear()+"-"+pad(now.getMonth()+1)+"-01",end=now.getFullYear()+"-"+pad(now.getMonth()+1)+"-"+pad(now.getDate());
  const [attendance,leaves,commissions,payrollRuns]=await Promise.allSettled([
   request("/api/v1/hr/attendance?start="+start+"&end="+end),
   request("/api/v1/hr/leave-requests?status=pending"),
   request("/api/v1/hr/commissions?status=pending"),
   request("/api/v1/hr/payroll/runs")
  ]);
  const names=new Map(employees.map(x=>[x.id,(x.first_name||"")+" "+(x.last_name||"")]));
  if(attendance.status==="fulfilled")renderRows("attendanceData",attendance.value,[{label:"کارمند",value:x=>names.get(x.employee_id)||x.employee_id},{label:"تاریخ",value:x=>new Date(x.work_date+"T00:00:00Z").toLocaleDateString("fa-IR")},{label:"وضعیت",value:x=>x.status},{label:"دقایق کار",value:x=>Number(x.minutes_worked||0).toLocaleString("fa-IR")},{label:"یادداشت",value:x=>x.note||"—"}],"حضور و غیابی برای این ماه ثبت نشده است.");else $("attendanceData").textContent="دریافت حضور و غیاب ناموفق: "+attendance.reason.message;
  if(leaves.status==="fulfilled")renderHRApprovals("leaveRequestsData",leaves.value,"leave",employees);else $("leaveRequestsData").textContent="دریافت درخواست‌های مرخصی ناموفق: "+leaves.reason.message;
  if(commissions.status==="fulfilled")renderHRApprovals("commissionData",commissions.value,"commission",employees);else $("commissionData").textContent="دریافت پورسانت‌ها ناموفق: "+commissions.reason.message;
  if(payrollRuns.status==="fulfilled")renderPayrollRuns(payrollRuns.value,employees);else $("payrollData").textContent="دریافت دوره‌های حقوق ناموفق: "+payrollRuns.reason.message;
 }
 async function loadOrgData(){
  const all=await request("/api/v1/platform/tenants");
  renderRows("tenantListData",all,[{label:"نام شرکت",value:x=>x.name},{label:"شناسه",value:x=>x.slug},{label:"وضعیت",value:x=>x.status}],"شرکتی ثبت نشده است.");
  const members=await request("/api/v1/platform/tenants/"+encodeURIComponent(activeTenant)+"/members");
  renderRows("memberListData",members,[{label:"شناسه کاربر",value:x=>x.subject},{label:"نقش",value:x=>x.role},{label:"وضعیت",value:x=>x.active?"فعال":"غیرفعال"},{label:"تاریخ عضویت",value:x=>x.created_at?new Date(x.created_at).toLocaleString("fa-IR"):"—"}],"عضوی برای این شرکت ثبت نشده است.");
 }
 async function callback(){const q=new URLSearchParams(location.search),code=q.get("code");if(q.get("error"))throw Error(q.get("error_description")||q.get("error"));if(!code)return;if(q.get("state")!==sessionStorage.getItem("erp_state"))throw Error("اعتبارسنجی state ورود ناموفق بود.");const body=new URLSearchParams({grant_type:"authorization_code",client_id:clientId,code,redirect_uri:location.origin+"/",code_verifier:sessionStorage.getItem("erp_pkce")||""});const r=await fetch(issuer+"/protocol/openid-connect/token",{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},body});if(!r.ok)throw Error("تبادل کد ورود ناموفق بود ("+r.status+")");const data=await r.json(),claims=decode(data.id_token||""),now=await fetch(apiBase+"/api/v1/server-time",{cache:"no-store"}).then(x=>x.json());const aud=Array.isArray(claims.aud)?claims.aud.includes(clientId):claims.aud===clientId;if(claims.iss!==issuer||claims.nonce!==sessionStorage.getItem("erp_nonce")||!aud||claims.exp*1000<=now.unix_time*1000)throw Error("اعتبارسنجی توکن ورود ناموفق بود.");token=data.access_token;refreshToken=data.refresh_token||null;history.replaceState({},document.title,"/");["erp_pkce","erp_state","erp_nonce"].forEach(k=>sessionStorage.removeItem(k))}
 async function loadTenants(){tenants=await request("/api/v1/me/tenants");const sel=$("tenantSelect");sel.replaceChildren();tenants.forEach(t=>{const o=document.createElement("option");o.value=t.id;o.textContent=t.name+" · "+t.role;sel.appendChild(o)});activeTenant=tenants[0]?.id||"";sel.value=activeTenant;if(!activeTenant){const platformAdmin=(decode(token).realm_access?.roles||[]).includes("platform-admin");$("connectionText").textContent=platformAdmin?"حساب مدیر پلتفرم فعال است؛ برای شروع نخستین شرکت را ایجاد کنید.":"ورود انجام شد؛ هنوز عضویت سازمانی برای این حساب ثبت نشده است.";if(platformAdmin){$("tenantForm").style.display="";$("memberForm").style.display="none";const all=await request("/api/v1/platform/tenants");renderRows("tenantListData",all,[{label:"نام شرکت",value:x=>x.name},{label:"شناسه",value:x=>x.slug},{label:"وضعیت",value:x=>x.status}],"هنوز شرکتی ایجاد نشده است.")}return}await loadDashboard()}
 async function loadDashboard(){if(!token||!activeTenant)return;const role=tenants.find(t=>t.id===activeTenant)?.role||"viewer";const realmRoles=decode(token).realm_access?.roles||[];const isPlatformAdmin=realmRoles.includes("platform-admin");$("journalForm").style.display=["owner","admin","finance"].includes(role)?"":"none";$("employeeForm").style.display=["owner","admin","hr"].includes(role)?"":"none";$("contractForm").style.display=["owner","admin","hr"].includes(role)?"":"none";$("commissionForm").style.display=["owner","admin","hr"].includes(role)?"":"none";$("leaveForm").style.display=["owner","admin","hr"].includes(role)?"":"none";$("attendanceForm").style.display=["owner","admin","hr"].includes(role)?"":"none";$("payrollForm").style.display=["owner","admin","hr"].includes(role)?"":"none";$("workflowForm").style.display=["owner","admin","finance","inventory","hr"].includes(role)?"":"none";$("tenantForm").style.display=isPlatformAdmin?"":"none";$("memberForm").style.display=isPlatformAdmin?"":"none";$("connectionText").textContent="دریافت داده‌های واقعی شرکت انتخاب‌شده…";const jobs=await Promise.allSettled([request("/api/v1/inventory/items"),request("/api/v1/inventory/stock"),request("/api/v1/inventory/warehouses"),request("/api/v1/finance/journal-entries?limit=100"),request("/api/v1/finance/accounts"),request("/api/v1/hr/employees")]);const get=i=>jobs[i].status==="fulfilled"?jobs[i].value:null;const items=get(0),stock=get(1),warehouses=get(2),journals=get(3),accounts=get(4),employees=get(5);
 if(items&&stock&&warehouses){setMetric("stockMetric","stockHint",String(stock.length),"اقلام: "+items.length+" · انبارها: "+warehouses.length+" · فقط‌خواندنی");renderRows("inventoryData",stock,[{label:"شناسه کالا",value:x=>x.sku},{label:"نام کالا",value:x=>x.item_name},{label:"انبار",value:x=>x.warehouse},{label:"موجودی",value:x=>x.quantity+" "+x.unit}],"هنوز موجودی ثبت نشده است.");try{const movements=await request("/api/v1/inventory/movements?limit=100");renderRows("movementData",movements,[{label:"نوع حرکت",value:x=>x.type},{label:"کالا",value:x=>items.find(i=>i.id===x.item_id)?.sku||x.item_id},{label:"مقدار",value:x=>x.quantity},{label:"انبار مبدأ",value:x=>warehouses.find(w=>w.id===x.source_warehouse_id)?.name||"—"},{label:"انبار مقصد",value:x=>warehouses.find(w=>w.id===x.destination_warehouse_id)?.name||"—"},{label:"مرجع",value:x=>x.reference||"—"},{label:"تاریخ",value:x=>x.created_at?new Date(x.created_at).toLocaleString("fa-IR"):"—"}],"حرکت موجودی ثبت نشده است.")}catch(error){$("movementData").textContent="دریافت دفتر گردش موجودی ناموفق: "+error.message}}else $("inventoryData").textContent="دریافت موجودی ناموفق: "+(jobs[0].reason||jobs[1].reason||jobs[2].reason).message;
 if(journals&&accounts){setMetric("financeMetric","financeHint",String(journals.length),"آخرین "+journals.length+" سند · حساب‌های دفترکل: "+accounts.length);renderJournals(journals);renderRows("financeAccountsData",accounts,[{label:"کد",value:x=>x.code},{label:"عنوان حساب",value:x=>x.name},{label:"نوع",value:x=>x.account_type},{label:"مانده",value:x=>Number(x.balance_minor||0).toLocaleString("fa-IR")},{label:"ارز",value:x=>x.currency}],"حسابی تعریف نشده است.");try{const trial=await request("/api/v1/finance/reports/trial-balance");renderRows("trialBalanceData",trial.accounts,[{label:"کد",value:x=>x.code},{label:"حساب",value:x=>x.name},{label:"بدهکار",value:x=>Number(x.debit_total||0).toLocaleString("fa-IR")},{label:"بستانکار",value:x=>Number(x.credit_total||0).toLocaleString("fa-IR")},{label:"مانده عادی",value:x=>Number(x.normal_balance_minor||0).toLocaleString("fa-IR")},{label:"ارز",value:x=>x.currency}],"تراز حسابی برای نمایش وجود ندارد.");const note=document.createElement("p");note.className="hint";note.textContent=(trial.totals_by_currency||[]).map(x=>x.currency+": "+(x.balanced?"تراز است":"عدم توازن")).join(" · ");$("trialBalanceData").append(note);const settlements=await request("/api/v1/finance/settlements");renderSettlements(settlements,accounts);const invoices=await request("/api/v1/finance/customer-invoices");renderRows("customerInvoicesData",invoices,[{label:"شماره فاکتور",value:x=>x.invoice_number},{label:"مشتری",value:x=>x.customer_id},{label:"مبلغ",value:x=>Number(x.amount_minor||0).toLocaleString("fa-IR")},{label:"ارز",value:x=>x.currency},{label:"دریافتی",value:x=>Number(x.received_minor||0).toLocaleString("fa-IR")},{label:"مانده",value:x=>Number(x.outstanding_minor||0).toLocaleString("fa-IR")},{label:"وضعیت",value:x=>x.status},{label:"سررسید",value:x=>x.due_date?new Date(x.due_date+"T00:00:00Z").toLocaleDateString("fa-IR"):"—"}],"فاکتور فروشی ثبت نشده است.");const bills=await request("/api/v1/finance/vendor-bills");renderRows("vendorBillsData",bills,[{label:"شماره فاکتور",value:x=>x.invoice_number},{label:"تأمین‌کننده",value:x=>x.supplier_id},{label:"مبلغ",value:x=>Number(x.amount_minor||0).toLocaleString("fa-IR")},{label:"ارز",value:x=>x.currency},{label:"پرداختی",value:x=>Number(x.paid_minor||0).toLocaleString("fa-IR")},{label:"مانده",value:x=>Number(x.outstanding_minor||0).toLocaleString("fa-IR")},{label:"وضعیت",value:x=>x.status},{label:"سررسید",value:x=>x.due_date?new Date(x.due_date+"T00:00:00Z").toLocaleDateString("fa-IR"):"—"}],"فاکتور خریدی ثبت نشده است.");}catch(error){$("trialBalanceData").textContent="دریافت گزارش مالی ناموفق: "+error.message}const eligible=accounts.filter(a=>a.active&&a.currency==="IRR");["journalDebitAccount","journalCreditAccount"].forEach(id=>{const select=$(id);select.replaceChildren(new Option("انتخاب حساب",""));eligible.forEach(a=>select.add(new Option(a.code+" · "+a.name,a.id)));});$("journalForm").querySelector("button[type=submit]").disabled=eligible.length<2;}else{$("financeData").textContent="دریافت اطلاعات مالی ناموفق: "+(jobs[3].reason||jobs[4].reason).message;$("journalForm").querySelector("button[type=submit]").disabled=true;}
 if(employees){setMetric("hrMetric","hrHint",String(employees.length),"کارکنان ثبت‌شده در شرکت");renderRows("hrData",employees,[{label:"کد پرسنلی",value:x=>x.employee_code},{label:"نام",value:x=>(x.first_name||"")+" "+(x.last_name||"")},{label:"وضعیت",value:x=>x.is_active?"فعال":"غیرفعال"},{label:"نوع همکاری",value:x=>x.employment_type}],"کارمندی ثبت نشده است.");const contractSelect=$("contractEmployee");contractSelect.replaceChildren(new Option("انتخاب پرسنل",""));employees.forEach(person=>contractSelect.add(new Option(person.employee_code+" · "+person.first_name+" "+person.last_name,person.id)));const commissionSelect=$("commissionEmployee");commissionSelect.replaceChildren(new Option("انتخاب بازاریاب",""));const marketers=employees.filter(person=>person.employment_type==="marketer");marketers.forEach(person=>commissionSelect.add(new Option(person.employee_code+" · "+person.first_name+" "+person.last_name,person.id)));const leaveSelect=$("leaveEmployee");leaveSelect.replaceChildren(new Option("انتخاب پرسنل",""));employees.forEach(person=>leaveSelect.add(new Option(person.employee_code+" · "+person.first_name+" "+person.last_name,person.id)));$("leaveForm").querySelector("button[type=submit]").disabled=employees.length===0;const attendanceSelect=$("attendanceEmployee");attendanceSelect.replaceChildren(new Option("انتخاب پرسنل",""));employees.forEach(person=>attendanceSelect.add(new Option(person.employee_code+" · "+person.first_name+" "+person.last_name,person.id)));$("attendanceForm").querySelector("button[type=submit]").disabled=employees.length===0;$("commissionForm").querySelector("button[type=submit]").disabled=marketers.length===0;$("employeeForm").querySelector("button[type=submit]").disabled=false;$("contractForm").querySelector("button[type=submit]").disabled=employees.length===0;await loadHRRecords(employees)}else{$("hrData").textContent="دریافت اطلاعات منابع انسانی ناموفق: "+jobs[5].reason.message;$("employeeForm").querySelector("button[type=submit]").disabled=true;$("contractForm").querySelector("button[type=submit]").disabled=true;$("commissionForm").querySelector("button[type=submit]").disabled=true;$("leaveForm").querySelector("button[type=submit]").disabled=true;$("attendanceForm").querySelector("button[type=submit]").disabled=true;$("attendanceData").textContent="دریافت اطلاعات منابع انسانی ناموفق.";$("leaveRequestsData").textContent="دریافت اطلاعات منابع انسانی ناموفق.";$("commissionData").textContent="دریافت اطلاعات منابع انسانی ناموفق."}
 try{const tasks=await request("/api/v1/workflow/tasks?limit=100");renderTasks(tasks)}catch(error){$("workflowData").textContent="دریافت وظایف ناموفق: "+error.message}
 const roles=realmRoles;$("partsSyncActions").style.display=roles.includes("platform-admin")?"flex":"none";
 try{
  const orders=await request("/api/v1/me/parts/orders?tenant_id="+encodeURIComponent(activeTenant));
  setMetric("ordersMetric","ordersHint",String(orders.length),"سفارش‌های همگام‌شده استاتور · آخرین ۱۰۰ رکورد");
  renderRows("ordersData",orders,[{label:"شناسه سفارش",value:x=>x.external_id},{label:"وضعیت سفارش",value:x=>x.status||"—"},{label:"وضعیت پرداخت",value:x=>x.payment_status||"—"},{label:"مبلغ ثبت‌شده",value:x=>x.total??"—"},{label:"اقلام سفارش",value:x=>(x.items||[]).map(i=>(i.sku||"—")+" × "+(i.quantity||0)+" "+(i.name||"")).join(" | ")||String(x.items_count||0)},{label:"تاریخ سفارش",value:x=>x.created_at?new Date(x.created_at).toLocaleString("fa-IR"):"—"}],"هنوز سفارش همگام‌سازی‌شده‌ای وجود ندارد.");
 }catch(e){$("ordersData").textContent="دسترسی یا دریافت سفارش‌های استاتور ناموفق: "+e.message;setMetric("ordersMetric","ordersHint","—","مجوز گزارش سفارش برای این نقش لازم است")}
 if(roles.includes("platform-admin")){
  try{
   const sync=await request("/api/v1/platform/integrations/parts/status?tenant_id="+encodeURIComponent(activeTenant));
   const flags=[["کلید اتصال",sync.secret_configured],["شرکت متصل",sync.selected_tenant_matches],["منبع Snapshot",sync.snapshot_source_configured],["پروژکشن موجودی",sync.stock_projection_enabled]];
   $("partsSyncFlags").textContent=flags.map(x=>x[0]+": "+(x[1]?"آماده":"غیرفعال/تنظیم‌نشده")).join(" · ")+" | رکوردهای در انتظار بررسی: "+sync.staged_records;
   await loadIntegrationQueues();
   const states=sync.sync_states||[];
   if(states.length)renderRows("partsSyncData",states,[{label:"منبع",value:x=>x.resource},{label:"وضعیت",value:x=>x.status},{label:"آخرین موفقیت",value:x=>x.last_succeeded_at?new Date(x.last_succeeded_at).toLocaleString("fa-IR"):"—"},{label:"خطای اخیر",value:x=>x.last_error||"—"}],"هنوز همگام‌سازی انجام نشده است.");
   const runs=sync.recent_runs||[];renderRows("partsSyncRuns",runs,[{label:"منبع",value:x=>x.resource},{label:"وضعیت",value:x=>x.status},{label:"دریافت",value:x=>x.fetched_count},{label:"ثبت موقت",value:x=>x.applied_count},{label:"خطا",value:x=>x.failed_count},{label:"زمان شروع",value:x=>x.started_at?new Date(x.started_at).toLocaleString("fa-IR"):"—"},{label:"شرح خطا",value:x=>x.error_summary||"—"}],"اجرای ثبت‌شده‌ای وجود ندارد.");
  }catch(e){$("partsSyncFlags").textContent="دریافت وضعیت اتصال استاتور ناموفق: "+e.message;}
  try{await loadOrgData()}catch(error){$("tenantListData").textContent="دریافت ساختار سازمانی ناموفق: "+error.message}
  try{const audits=await request("/api/v1/platform/audit-events?tenant_id="+encodeURIComponent(activeTenant)+"&limit=100");renderRows("auditData",audits,[{label:"عملیات",value:x=>x.action},{label:"نوع منبع",value:x=>x.resource_type},{label:"شناسه منبع",value:x=>x.resource_id},{label:"عامل",value:x=>x.actor_subject},{label:"زمان",value:x=>x.created_at?new Date(x.created_at).toLocaleString("fa-IR"):"—"}],"رویداد حسابرسی ثبت نشده است.")}catch(error){$("auditData").textContent="دریافت سوابق حسابرسی ناموفق: "+error.message}
 }else{$("partsSyncFlags").textContent="جزئیات عملیاتی اتصال فقط برای مدیر پلتفرم قابل مشاهده است.";$("partsSyncData").textContent="دسترسی مدیر پلتفرم لازم است.";$("auditData").textContent="دسترسی مدیر پلتفرم لازم است."}
 $("connectionText").textContent="شرکت فعال: "+(tenants.find(t=>t.id===activeTenant)?.name||"")+". داده‌های مجاز از API دریافت شد."}
 $("loginBtn").addEventListener("click",()=>login().catch(e=>$("connectionText").textContent=e.message));
 $("logoutBtn").addEventListener("click",()=>{token=null;refreshToken=null;location.assign(issuer+"/protocol/openid-connect/logout?client_id="+encodeURIComponent(clientId)+"&post_logout_redirect_uri="+encodeURIComponent(location.origin+"/"))});
 $("tenantSelect").addEventListener("change",e=>{activeTenant=e.target.value;loadDashboard().catch(err=>$("connectionText").textContent=err.message)});
 $("refreshBtn").addEventListener("click",()=>loadDashboard().catch(err=>$("connectionText").textContent=err.message));

 document.querySelectorAll("[data-sync-resource]").forEach(button=>button.addEventListener("click",async()=>{
  const resource=button.dataset.syncResource,status=$("partsSyncActionStatus");button.disabled=true;status.textContent="در حال دریافت Snapshot "+resource+" از استاتور…";
  try{const result=await request("/api/v1/platform/integrations/parts/sync/"+encodeURIComponent(resource),{method:"POST",json:{tenant_id:activeTenant,limit:100,reset_cursor:false}});status.textContent="همگام‌سازی "+resource+" انجام شد؛ دریافت: "+result.fetched_count+"، ثبت موقت: "+result.applied_count+"، نیازمند بررسی: "+result.failed_count;await loadDashboard()}catch(error){status.textContent="همگام‌سازی ناموفق: "+error.message}finally{button.disabled=false}
 }));


 $("workflowForm").addEventListener("submit",async e=>{
  e.preventDefault();const message=$("taskMessage"),button=e.currentTarget.querySelector("button[type=submit]");button.disabled=true;message.textContent="در حال ایجاد وظیفه…";
  try{await request("/api/v1/workflow/tasks",{method:"POST",json:{title:$("taskTitle").value.trim(),description:$("taskDescription").value.trim(),priority:$("taskPriority").value,assignee_subject:decode(token).sub}});message.textContent="وظیفه ایجاد و به شما ارجاع شد.";e.currentTarget.reset();await loadDashboard()}catch(error){message.textContent=error.message}finally{button.disabled=false}
 });
 $("tenantForm").addEventListener("submit",async e=>{
  e.preventDefault();const message=$("tenantMessage"),button=e.currentTarget.querySelector("button[type=submit]");button.disabled=true;message.textContent="در حال ایجاد شرکت…";
  try{const created=await request("/api/v1/platform/tenants",{method:"POST",json:{slug:$("tenantSlug").value.trim(),name:$("tenantName").value.trim()}});message.textContent="شرکت ایجاد شد.";e.currentTarget.reset();await loadTenants();activeTenant=created.id;$("tenantSelect").value=activeTenant;await loadDashboard()}catch(error){message.textContent=error.message}finally{button.disabled=false}
 });
 $("memberForm").addEventListener("submit",async e=>{
  e.preventDefault();const message=$("memberMessage"),button=e.currentTarget.querySelector("button[type=submit]");button.disabled=true;message.textContent="در حال ثبت عضویت…";
  try{await request("/api/v1/platform/tenants/"+encodeURIComponent(activeTenant)+"/members",{method:"POST",json:{subject:$("memberSubject").value.trim(),role:$("memberRole").value}});message.textContent="عضویت ثبت شد.";e.currentTarget.reset();await loadOrgData()}catch(error){message.textContent=error.message}finally{button.disabled=false}
 });
 $("journalForm").addEventListener("submit",async e=>{
  e.preventDefault();const message=$("journalMessage"),button=e.currentTarget.querySelector("button[type=submit]"),amount=Number($("journalAmount").value),debit=Number($("journalDebitAccount").value),credit=Number($("journalCreditAccount").value);
  if(!activeTenant||!debit||!credit||debit===credit||!Number.isSafeInteger(amount)||amount<=0){message.textContent="دو حساب متفاوت و مبلغ صحیح به ریال انتخاب کنید.";return}
  if(!$("journalConfirm").checked){message.textContent="تأیید ثبت قطعی سند الزامی است.";return}
  button.disabled=true;message.textContent="در حال ثبت سند…";
  try{const reference=$("journalReference").value.trim(),description=$("journalDescription").value.trim();if(!reference||!description)throw new Error("شماره مرجع و شرح سند الزامی است.");await request("/api/v1/finance/journal-entries",{method:"POST",json:{reference,source:"manual",source_id:reference,description,currency:"IRR",lines:[{account_id:debit,debit:amount,credit:0,memo:description},{account_id:credit,debit:0,credit:amount,memo:description}]}});message.textContent="سند با موفقیت ثبت شد.";e.currentTarget.reset();await loadDashboard()}catch(error){message.textContent=error.message}finally{button.disabled=$("journalDebitAccount").options.length<3}
 });
 $("attendanceForm").addEventListener("submit",async e=>{
  e.preventDefault();const message=$("attendanceMessage"),button=e.currentTarget.querySelector("button[type=submit]");button.disabled=true;message.textContent="در حال ثبت کارکرد…";
  try{const employeeId=$("attendanceEmployee").value;await request("/api/v1/hr/employees/"+encodeURIComponent(employeeId)+"/attendance",{method:"POST",json:{work_date:$("attendanceDate").value,minutes_worked:Number($("attendanceMinutes").value),status:$("attendanceStatus").value,note:$("attendanceNote").value.trim()||null}});message.textContent="کارکرد روزانه ثبت شد.";e.currentTarget.reset();await loadDashboard()}catch(error){message.textContent=error.message}finally{button.disabled=$("attendanceEmployee").options.length<2}
 });
 $("leaveForm").addEventListener("submit",async e=>{
  e.preventDefault();const message=$("leaveMessage"),button=e.currentTarget.querySelector("button[type=submit]");button.disabled=true;message.textContent="در حال ثبت درخواست مرخصی…";
  try{const employeeId=$("leaveEmployee").value;await request("/api/v1/hr/employees/"+encodeURIComponent(employeeId)+"/leave-requests",{method:"POST",json:{starts_on:$("leaveStart").value,ends_on:$("leaveEnd").value,leave_type:$("leaveType").value,note:$("leaveNote").value.trim()||null}});message.textContent="درخواست ثبت شد و در انتظار بررسی است.";e.currentTarget.reset();await loadDashboard()}catch(error){message.textContent=error.message}finally{button.disabled=$("leaveEmployee").options.length<2}
 });
 $("commissionForm").addEventListener("submit",async e=>{
  e.preventDefault();const message=$("commissionFormMessage"),button=e.currentTarget.querySelector("button[type=submit]");button.disabled=true;message.textContent="در حال ثبت پورسانت…";
  try{const employeeId=$("commissionEmployee").value;await request("/api/v1/hr/employees/"+encodeURIComponent(employeeId)+"/commissions",{method:"POST",json:{earned_on:$("commissionDate").value,amount:$("commissionAmount").value,currency:"IRR",source_type:$("commissionSource").value,source_reference:$("commissionReference").value.trim()||null}});message.textContent="پورسانت ثبت شد و در انتظار تأیید است.";e.currentTarget.reset();await loadDashboard()}catch(error){message.textContent=error.message}finally{button.disabled=$("commissionEmployee").options.length<2}
 });
 $("payrollForm").addEventListener("submit",async e=>{
  e.preventDefault();const message=$("payrollMessage"),button=e.currentTarget.querySelector("button[type=submit]");button.disabled=true;message.textContent="در حال محاسبه پیش‌نویس حقوق…";
  try{const raw=$("payrollPeriod").value.trim().replace(/[۰-۹٠-٩]/g,d=>String("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩".indexOf(d)%10)).replace("/","-");if(!/^\d{4}-(0[1-9]|1[0-2])$/.test(raw))throw new Error("دوره را به شکل ۱۴۰۵-۱۰ وارد کنید.");const calendar=$("payrollCalendar").value;const run=await request("/api/v1/hr/payroll/runs?period_key="+encodeURIComponent(raw)+"&calendar_system="+encodeURIComponent(calendar),{method:"POST"});message.textContent="پیش‌نویس ایجاد شد؛ تعداد فیش‌های محاسبه‌شده: "+run.payslips_created;e.currentTarget.reset();await loadDashboard()}catch(error){message.textContent=error.message}finally{button.disabled=false}
 });
 $("contractEmployee").addEventListener("change",async e=>{
  const employeeId=e.target.value;if(!employeeId){$("contractsData").textContent="ابتدا پرسنل را انتخاب کنید.";return}
  try{const contracts=await request("/api/v1/hr/employees/"+encodeURIComponent(employeeId)+"/contracts");renderRows("contractsData",contracts,[{label:"شروع",value:x=>new Date(x.starts_on+"T00:00:00Z").toLocaleDateString("fa-IR")},{label:"پایان",value:x=>x.ends_on?new Date(x.ends_on+"T00:00:00Z").toLocaleDateString("fa-IR"):"بدون پایان"},{label:"حقوق پایه",value:x=>Number(x.base_salary||0).toLocaleString("fa-IR")},{label:"ارز",value:x=>x.currency},{label:"دوره",value:x=>x.pay_frequency},{label:"پورسانت",value:x=>x.commission_rate+"%"},{label:"وضعیت",value:x=>x.is_active?"فعال":"غیرفعال"}],"قراردادی برای این پرسنل ثبت نشده است.")}catch(error){$("contractsData").textContent="دریافت قراردادها ناموفق: "+error.message}
 });
 $("contractForm").addEventListener("submit",async e=>{
  e.preventDefault();const message=$("contractMessage"),button=e.currentTarget.querySelector("button[type=submit]");button.disabled=true;message.textContent="در حال ثبت قرارداد…";
  try{const employeeId=$("contractEmployee").value;await request("/api/v1/hr/employees/"+encodeURIComponent(employeeId)+"/contracts",{method:"POST",json:{starts_on:$("contractStart").value,ends_on:$("contractEnd").value||null,base_salary:$("contractSalary").value,currency:"IRR",pay_frequency:$("contractFrequency").value,commission_rate:$("contractCommission").value||"0"}});message.textContent="قرارداد ثبت شد.";e.currentTarget.reset();await loadDashboard()}catch(error){message.textContent=error.message}finally{button.disabled=false}
 });
 $("employeeForm").addEventListener("submit",async e=>{
  e.preventDefault();const message=$("employeeMessage"),button=e.currentTarget.querySelector("button[type=submit]");button.disabled=true;message.textContent="در حال ثبت پرونده…";
  try{await request("/api/v1/hr/employees",{method:"POST",json:{employee_code:$("employeeCode").value.trim(),first_name:$("employeeFirst").value.trim(),last_name:$("employeeLast").value.trim(),phone:$("employeePhone").value.trim()||null,email:$("employeeEmail").value.trim()||null,employment_type:$("employeeType").value}});message.textContent="پرونده پرسنلی ثبت شد.";e.currentTarget.reset();await loadDashboard()}catch(error){message.textContent=error.message}finally{button.disabled=false}
 });

 callback().then(async()=>{if(token){$("loginBtn").style.display="none";$("logoutBtn").style.display="inline-block";$("healthText").textContent="ورود مرکزی موفق";$("healthDot").classList.add("ok");await loadTenants()}}).catch(e=>{$("connectionText").textContent=e.message;$("healthText").textContent="ورود ناموفق"});
})();
})();
