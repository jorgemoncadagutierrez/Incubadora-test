(()=>{
const card=document.querySelector("#v-conn .row .card");card.classList.add("hide");
card.insertAdjacentHTML("beforebegin",'<div class="card"><h2>1 · Sincronización en la nube</h2><div class="note" id="lst"></div><button class="s" id="lout" style="margin-top:10px">Cerrar sesión en este dispositivo</button></div>');
$("v-sum").insertAdjacentHTML("afterbegin",'<div id="live"></div>');
document.querySelector(".wrap header").insertAdjacentHTML("afterend",'<div class="card" id="lock"><h2>Introduce la clave del panel</h2><input id="key" type="password" autocomplete="current-password"><label style="display:flex;gap:8px;align-items:center"><input id="keep" type="checkbox" style="width:auto" checked> Recordar en este dispositivo</label><button class="p" id="open">Entrar</button><div class="note dn" id="lerr"></div></div>');
const locked=on=>{$("lock").classList.toggle("hide",!on);$("tabs").classList.toggle("hide",on);for(const k of ["conn","map","sum","det"])$("v-"+k).classList.add("hide");if(!on)go(trades.length?"sum":"conn")};
let pass=localStorage.getItem("fw_key")||"",last="";
async function read(){
  const r=await fetch("data.enc?t="+Date.now(),{cache:"no-store"});if(!r.ok)throw new Error("Todavía no hay datos: ejecuta el workflow «sync».");
  const txt=(await r.text()).trim();if(txt===last)return null;
  const raw=Uint8Array.from(atob(txt),c=>c.charCodeAt(0));
  const base=await crypto.subtle.importKey("raw",new TextEncoder().encode(pass),"PBKDF2",false,["deriveKey"]);
  const k=await crypto.subtle.deriveKey({name:"PBKDF2",hash:"SHA-256",salt:raw.slice(0,16),iterations:310000},base,{name:"AES-GCM",length:256},false,["decrypt"]);
  let plain;try{plain=await crypto.subtle.decrypt({name:"AES-GCM",iv:raw.slice(16,28)},k,raw.slice(28))}catch(e){throw new Error("Clave incorrecta.")}
  last=txt;return JSON.parse(new TextDecoder().decode(plain));
}
function live(d){
  const a=d.account;if(!a){$("live").innerHTML="";return}
  const pc=v=>v==null?"–":f2(+v)+"%",money=v=>v==null?"–":eur(+v);
  const K=[["Gain",pc(a.gain)],["Abs. Gain",pc(a.absGain)],["Daily",pc(a.daily)],["Monthly",pc(a.monthly)],["Drawdown",pc(a.drawdown)],["Balance",money(a.balance)],["Equity",money(a.equity)],["Profit",money(a.profit)],["Interest",money(a.interest)],["Commissions",money(a.commission)],["Deposits",money(a.deposits)],["Withdrawals",money(a.withdrawals)],["Profit Factor",a.profitFactor==null?"–":f2(+a.profitFactor)],["Pips",a.pips==null?"–":f2(+a.pips)]];
  const days=(d.daily||[]).filter(x=>x.balance!=null),ds=x=>String(x.date);
  const open=d.open||[];
  $("live").innerHTML=(d.gaps||[]).map(g=>`<div class="card dn">Posible hueco en el historial entre ${esc(g.from)} y ${esc(g.to)}: pega la tabla de Myfxbook en «Conexión» para completarlo.</div>`).join("")+
  `<div class="card"><h2>Cifras oficiales de Myfxbook</h2><div class="grid">${K.map(([k,v])=>`<div class="kpi"><span>${k}</span><b>${v}</b></div>`).join("")}</div></div>`+
  (days.length?`<div class="card"><h2>Balance diario (Myfxbook)</h2>${lineChart([{y:days.map(x=>+x.balance)}],{h:220,xl:[ds(days[0]),ds(days[days.length-1])]})}</div>`:"")+
  `<div class="card"><h2>Operaciones abiertas (${open.length})</h2><div class="tw"><table><thead><tr><th>Estrategia</th><th>Magic</th><th>Open Date</th><th>Symbol</th><th>Action</th><th>Lots</th><th>Open</th><th>Pips</th><th>Profit</th><th>Swap</th></tr></thead><tbody>${open.map(t=>`<tr><td>${esc(clean(t.comment)||"Magic "+(t.magic??"–"))}</td><td>${esc(t.magic??"–")}</td><td>${esc(t.openTime)}</td><td>${esc(t.symbol)}</td><td>${esc(t.action)}</td><td>${esc(t.sizing?.value??"–")}</td><td>${esc(t.openPrice)}</td><td class="${cs(+t.pips)}">${f2(+t.pips)}</td><td class="${cs(+t.profit)}">${f2(+t.profit)}</td><td>${f2(+(t.swap||0))}</td></tr>`).join("")}</tbody></table></div></div>`;
}
function apply(p){
  const d=p.store;
  cfg.mname=cfg.mname||{};for(const [g,c] of Object.entries(d.magic||{}))if(clean(c))cfg.mname[g]=clean(c);
  if(d.account)cfg.ref={deposit:d.account.deposits,profit:d.account.profit,trades:(cfg.ref||{}).trades||""};
  const t=tab;
  if(p.backfill&&p.backfill.trim())ingest(p.backfill);
  if(d.history.length)ingest(JSON.stringify({history:d.history}));
  $("paste").value="";recalc();applyCfg();go(t==="conn"&&trades.length?"sum":t);live(d);queueSave();
  $("lst").textContent=`Última sincronización: ${d.last_sync} (hora UTC). Operaciones guardadas: ${trades.length}. Se actualiza sola.`;
}
async function enter(){
  try{const p=await read();locked(false);if(p)apply(p)}
  catch(e){locked(true);$("lerr").textContent=e.message}
}
$("open").onclick=async()=>{pass=$("key").value;last="";$("lerr").textContent="";await enter();if(last&&$("keep").checked)localStorage.setItem("fw_key",pass)};
$("key").onkeydown=e=>{if(e.key==="Enter")$("open").click()};
$("lout").onclick=()=>{localStorage.removeItem("fw_key");localStorage.removeItem("fw_all");location.reload()};
locked(true);if(pass)enter();
setInterval(async()=>{if(!last)return;try{const p=await read();if(p)apply(p)}catch(e){}},300000);
})();
