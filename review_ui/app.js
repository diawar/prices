"use strict";
const $ = id => document.getElementById(id);
const esc = v => String(v ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const labels = {outlier:"Разница > 2×",pending:"На проверке",manual:"Вручную",auto:"Автоматически",absent:"Нет в каталоге",error:"Ошибки",all:"Все товары"};
const shopName = {directshop:"Directshop",greenprice:"GreenPrice",forcecom:"Forcecom",arondite:"Arondite",starlinecomp:"StarlineComp",whitewind:"Белый Ветер"};
const whitewindCities = [["Алматы","stock_almaty"],["Астана","stock_astana"],["Павлодар","stock_pavlodar"]];
const icons = {
 upload:'<path d="M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5"/>',
 download:'<path d="M12 3v13m-5-5 5 5 5-5M4 16v4h16v-4"/>',
 search:'<circle cx="10" cy="10" r="6"/><path d="m15 15 5 5"/>',
 store:'<path d="m3 10 2-6h14l2 6M4 11v9h16v-9M3 10q2 4 5 0 3 4 5 0 3 4 5 0 2 3 3 0"/>',
 box:'<path d="m3 7 9-5 9 5v10l-9 5-9-5Zm0 0 9 5 9-5m-9 5v10M7 5l9 5"/>',
 link:'<path d="m10 13 4-4m-4 6-2 2a4 4 0 0 1-6-6l4-4a4 4 0 0 1 5 0m2 1 2-2a4 4 0 0 1 6 6l-4 4a4 4 0 0 1-5 0"/>',
 minus:'<circle cx="12" cy="12" r="8"/><path d="M8 12h8"/>',
};
function icon(name){return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">'+icons[name]+'</svg>';}
document.querySelectorAll("[data-ic]").forEach(n=>n.innerHTML=icon(n.dataset.ic));
const fmt = n => Number(n).toLocaleString("ru-RU");
const st = {status:"pending",page:0,id:"",queue:null,detail:null,selected:null,results:[],listSeq:0,itemSeq:0,searchSeq:0,busy:false};
let toastTimer,queueTimer,searchTimer;
function notify(msg,error=false){
 clearTimeout(toastTimer);const t=$("toast");t.textContent=msg;t.hidden=false;t.classList.toggle("error",error);
 toastTimer=setTimeout(()=>t.hidden=true,error?7500:3000);
}
async function api(path,params={},opts={}){
 const res=await fetch(path+"?"+new URLSearchParams(params),opts);
 const data=await res.json();if(!res.ok)throw Error(data.error||"Ошибка запроса");return data;
}
function safe(fn){return (...args)=>Promise.resolve(fn(...args)).catch(e=>notify(e.message,true));}
function link(url,label){return /^https?:\/\//i.test(url||"")?'<a class="link" target="_blank" rel="noopener noreferrer" href="'+esc(url)+'">'+label+' ↗</a>':"";}
function facts(pairs){return '<dl class="facts">'+pairs.filter(p=>p[1]!==""&&p[1]!=null).map(([k,v,code])=>'<dt>'+esc(k)+'</dt><dd class="'+(code?"code":"")+'">'+esc(v)+'</dd>').join("")+'</dl>';}
function empty(text){return '<div class="empty">'+esc(text)+'</div>';}
function paintWhitewindStock(row, checking=false){
 const block=$("whitewindStock");if(!block)return;
 const stock=whitewindCities.map(([city,key])=>[city,checking&&row[key]==="Не проверено"?"Проверяем…":row[key]]);
 block.innerHTML=facts(stock);
}
async function refreshWhitewindStock(id,seq,start=true){
 try {
  const d=await api("/api/whitewind-stock",{id,start:start?"1":"0"});
  if(seq!==st.itemSeq||id!==st.id)return;
  Object.assign(st.detail.row,d.stock);
  paintWhitewindStock(d.stock,d.checking);
  if(d.checking)setTimeout(()=>{if(seq===st.itemSeq&&id===st.id)void refreshWhitewindStock(id,seq,false);},1500);
 } catch (e) {
  if(seq===st.itemSeq&&id===st.id)paintWhitewindStock(st.detail.row);
 }
}
function clearDetail(){
 st.itemSeq++;st.searchSeq++;st.detail=null;st.selected=null;st.results=[];$("detail").hidden=true;$("welcome").hidden=false;$("statepill").textContent="";
}
async function loadQueue(preferred=st.id,position=0,refresh=false){
 const seq=++st.listSeq;
 const shop=$("shop").value,category=$("category").value;
 $("hideRow").hidden=st.status!=="all";
 const data=await api("/api/queue",{shop,category,q:$("queueSearch").value.trim(),status:st.status,page:st.page,hide_reviewed:$("hideReviewed").checked?"1":"0"});
 if(seq!==st.listSeq)return;
 const prev=st.queue;
 st.queue=data;st.page=data.page;
 if(!refresh || JSON.stringify(prev?.groups)!==JSON.stringify(data.groups)){
  $("category").innerHTML='<option value="">Все категории</option>'+data.groups.map(v=>'<option>'+esc(v)+'</option>').join("");$("category").value=category;
 }
 $("dataset").textContent=data.live?"Каталоги магазинов":data.filename;$("catalogSize").textContent=fmt(data.catalog_size)+" SKU";
 let total=Object.values(data.counts).reduce((a,b)=>a+b,0);
 const progress=data.progress||{};
 const linked=(data.counts.auto||0)+(data.counts.manual||0);
 $("matchPhase").textContent=!data.live?"Файл CSV":progress.loading?"Идёт сопоставление":"Автосопоставление включено";
 $("matchPhase").dataset.state=!data.live?"file":progress.loading?"running":"ready";
 $("matchTotals").textContent="В наличии с ценой "+fmt(total)+" · Связано с OVER "+fmt(linked)+" · На проверке "+fmt(data.counts.pending||0)+" · Проверить цену "+fmt(data.counts.outlier||0);
 $("matchTime").textContent=data.live?[progress.matched?"Последняя обработка "+progress.matched:"",progress.checked?"Проверка новых карточек "+progress.checked:""].filter(Boolean).join(" · "):"";
 $("statuses").innerHTML=Object.keys(labels).filter(k=>k!=="error"||data.counts.error||st.status==="error").map(k=>'<button data-status="'+k+'" aria-pressed="'+(k===st.status)+'" class="'+(k===st.status?"active":"")+'">'+labels[k]+'<span class="badge">'+fmt(k==="all"?total:data.counts[k]||0)+'</span></button>').join("");
 $("total").textContent=fmt(data.total);$("pages").textContent=data.total?(data.page*data.size+1)+"–"+Math.min(data.total,(data.page+1)*data.size)+" из "+fmt(data.total):"0 товаров";
 $("prev").disabled=data.page===0;$("next").disabled=(data.page+1)*data.size>=data.total;
 if(refresh && JSON.stringify(prev?.rows)===JSON.stringify(data.rows))return;
 const scroll=$("queue").scrollTop;
 $("queue").innerHTML=data.rows.length?data.rows.map(r=>'<button data-id="'+r.id+'"><span class="qlabel"><span class="dot '+r.shop+'"></span>'+esc(shopName[r.shop])+' · '+esc(r.group)+'</span><div class="qname">'+esc(r.name)+'</div><span class="qcode">'+esc(r.article||"Артикул не указан")+'</span></button>').join(""):empty("По этим фильтрам товаров нет.");
 if(refresh && st.id && data.rows.some(r=>r.id===st.id)){
  for(const b of $("queue").querySelectorAll("button")){b.classList.toggle("active",b.dataset.id===st.id);b.setAttribute("aria-pressed",String(b.dataset.id===st.id));}
  $("queue").scrollTop=scroll;
  return;
 }
 const first=data.rows.find(r=>r.id===preferred)||data.rows[Math.min(position,data.rows.length-1)];
 if(first)await openItem(first.id);else{st.id="";clearDetail();$("welcome").textContent="Нет товаров для сверки по выбранным фильтрам.";}
}
async function openItem(id){
 clearDetail();st.id=id;const seq=st.itemSeq;$("welcome").textContent="Загрузка карточки…";
 for(const b of $("queue").querySelectorAll("button")){b.classList.toggle("active",b.dataset.id===id);b.setAttribute("aria-pressed",String(b.dataset.id===id));}
 $("overSearch").value="";
 const d=await api("/api/detail",{id});if(seq!==st.itemSeq)return;
 st.detail=d;st.selected=d.linked;$("detail").hidden=false;$("welcome").hidden=true;
 const r=d.row;
 const whitewind=r.shop==="whitewind";
 $("source").innerHTML='<div class="itemname">'+esc(r.name||"Ошибка карточки")+'</div><div class="sub">'+esc(shopName[r.shop])+' · '+esc(r.group)+'</div>'+facts([["Артикул", (r.manufacturer_article??r.article)||"Не указан",true],["Код магазина",r.shop_sku,true],["Бренд",r.brand],[whitewind?"Онлайн-цена":"Цена",Number(r.price_kzt)>0?fmt(r.price_kzt)+" ₸":"Не указана"],["Наличие",whitewind?"":r.availability],["Клубная P1",r.bonus?fmt(r.bonus)+" ₸":""],["Уверенность",r.confidence],["Результат парсера",r.error||r.match]])+(whitewind?'<div id="whitewindStock" aria-label="Наличие по городам" aria-live="polite"></div>':"")+link(r.url,"Карточка продавца");
 if(whitewind){
  paintWhitewindStock(r);
  if(!r.error&&whitewindCities.some(([,key])=>r[key]==="Не проверено"))void refreshWhitewindStock(id,seq);
 }
 $("statepill").innerHTML='<span class="pill '+(["manual","auto"].includes(d.status)?"ok":"")+'">'+labels[d.status]+'</span>';
 $("reset").hidden=!["manual","absent"].includes(d.status);
 $("picker").hidden=["auto","manual"].includes(d.status);
 $("editPair").hidden=!$("picker").hidden;
 renderSelection();if(!$("picker").hidden)await search();
}
function renderSelection(){
 const x=st.selected,d=st.detail;if(!d)return;
 $("target").innerHTML=x?'<div class="itemname">'+esc(x.name)+'</div><div class="sub">OVER · '+esc(x.category)+'</div>'+facts([["Артикул",x.article||"Не указан",true],["SKU OVER",x.sku,true],["Бренд",x.brand]])+link(x.url,"Карточка OVER"):'<div class="placeholder">'+icon("link")+'<span>Выберите товар OVER<br>из списка ниже</span></div>';
 const unchanged=x?.sku===d.linked?.sku;
 const automatic=d.status==="auto";
 const confirmed=d.status==="manual"&&unchanged;
 $("save").hidden=automatic&&($("picker").hidden||unchanged);
 $("save").disabled=st.busy||!x||d.status==="error"||confirmed||(automatic&&unchanged);
 $("saveLabel").textContent=automatic?"Сохранить новую пару":confirmed?"Пара подтверждена":"Подтвердить пару";
 $("absent").hidden=automatic&&$("picker").hidden;
 $("absent").disabled=st.busy||d.status==="absent"||d.status==="error";$("reset").disabled=st.busy;
 for(const b of $("results").querySelectorAll("button")){b.classList.toggle("picked",b.dataset.sku===x?.sku);b.setAttribute("aria-pressed",String(b.dataset.sku===x?.sku));}
}
async function search(){
 const seq=++st.searchSeq,id=st.id,q=$("overSearch").value.trim();if(!st.detail)return;
 const data=await api("/api/search",{id,q});if(seq!==st.searchSeq||id!==st.id)return;
 st.results=data;$("resultsLabel").textContent=q?"Результаты поиска":"Похожие товары";
 $("results").innerHTML=data.length?data.map(x=>'<button data-sku="'+esc(x.sku)+'"><span class="radio"></span><div><div class="rname">'+esc(x.name)+'</div><div class="rmeta">'+esc(x.category)+'</div></div><div class="right"><div class="code">'+esc(x.article||"—")+'</div><div class="rmeta">SKU '+esc(x.sku)+'</div></div></button>').join(""):empty(q?"Совпадений нет. Попробуйте другую часть артикула или модели.":"Подходящих вариантов нет. Введите запрос для поиска по всему каталогу.");
 $("results").scrollTop=0;renderSelection();
}
async function decide(action){
 if(st.busy||!st.detail)return;const d=st.detail;
 const index=st.queue.rows.findIndex(r=>r.id===d.row.id);
 const next=st.queue.rows[index+1]?.id;
 const sku=st.selected?.sku||"";st.busy=true;renderSelection();
 try{
  await api("/api/decision",{}, {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:d.row.id,version:d.version,action,sku})});
  notify(action==="manual"?"Пара сохранена":action==="reset"?"Решение отменено":"Отмечено: нет в каталоге");
  const advance=action!=="reset"&&["pending","auto","all","outlier"].includes(st.status);
  await loadQueue(advance?(next||""):st.id,advance?Math.max(index,0):0);
 }finally{st.busy=false;renderSelection();}
}
$("statuses").onclick=safe(async e=>{const b=e.target.closest("button");if(b){st.status=b.dataset.status;st.page=0;await loadQueue();}});
$("queue").onclick=safe(async e=>{const b=e.target.closest("button");if(b)await openItem(b.dataset.id);});
$("results").onclick=e=>{const b=e.target.closest("button");if(b){st.selected=st.results.find(x=>x.sku===b.dataset.sku);renderSelection();}};
$("shop").onchange=safe(async()=>{$("category").value="";st.page=0;await loadQueue();});
$("category").onchange=safe(async()=>{st.page=0;await loadQueue();});
$("hideReviewed").onchange=safe(async()=>{st.page=0;await loadQueue();});
$("editPair").onclick=safe(async()=>{$("picker").hidden=false;$("editPair").hidden=true;renderSelection();$("overSearch").focus();await search();});
$("queueSearch").oninput=()=>{clearTimeout(queueTimer);st.listSeq++;queueTimer=setTimeout(safe(async()=>{st.page=0;await loadQueue();}),180);};
$("overSearch").oninput=()=>{clearTimeout(searchTimer);st.searchSeq++;searchTimer=setTimeout(safe(search),160);};
$("prev").onclick=safe(async()=>{st.page--;await loadQueue("");});
$("next").onclick=safe(async()=>{st.page++;await loadQueue("");});
$("save").onclick=safe(()=>decide("manual"));$("absent").onclick=safe(()=>decide("absent"));$("reset").onclick=safe(()=>decide("reset"));
$("import").onclick=()=>$("file").click();
$("file").onchange=safe(async()=>{
 const f=$("file").files[0];if(!f)return;$("import").disabled=true;
 try{
  await api("/api/import",{}, {method:"POST",headers:{"Content-Type":"text/csv","X-Filename":encodeURIComponent(f.name)},body:f});
  st.status="pending";st.page=0;$("shop").value="";$("category").value="";$("queueSearch").value="";
  await loadQueue("");notify("Выгрузка открыта");
 }finally{$("file").value="";$("import").disabled=false;}
});
safe(loadQueue)();
let polling=false;
setInterval(async()=>{
 if(document.hidden||polling||st.busy||!st.queue?.live||$("import").disabled)return;
 polling=true;
 try{await loadQueue(st.id,0,true);}
 catch(e){$("matchPhase").textContent="Нет связи с сервером";$("matchPhase").dataset.state="offline";}
 finally{polling=false;}
},5000);
