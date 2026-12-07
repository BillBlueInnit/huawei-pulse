"use strict";
const el = id => document.getElementById(id);
let paused = false, displayZone = "Asia/Shanghai", version = "", dirty = false;
const errors = {busy:"另一项采集或会话操作正在执行。",cooldown:"上游请求处于冷却期。",authorization_required:"请先导入有效的本人会话。",invalid_session:"会话文件格式无效。",account_mismatch:"文件属于另一个账号。"};
async function api(path, method="GET", body) {
  const response = await fetch("/api/"+path,{method,cache:"no-store",headers:{"X-Pulse-Action":"1","Content-Type":"application/json"},body});
  const result = await response.json();
  if (!response.ok) throw Error(errors[result.detail] || "请求失败（HTTP "+response.status+"）");
  return result;
}
function time(seconds) {
  if (seconds == null) return "—";
  return new Intl.DateTimeFormat("zh-CN",{timeZone:displayZone,dateStyle:"short",timeStyle:"medium",hour12:false}).format(seconds*1000);
}
function rows(target, values, placeholder, columns) {
  const body = el(target); body.replaceChildren();
  if (!values.length) {
    const cell=body.insertRow().insertCell(); cell.colSpan=columns; cell.textContent=placeholder; return;
  }
  for (const valuesRow of values) {
    const row=body.insertRow();
    for (const value of valuesRow) row.insertCell().textContent=value;
  }
}
async function load() {
  const s=await api("status"); displayZone=s.timezone; paused=s.paused;
  el("reason").textContent=s.reason;
  el("connection").textContent=s.session_saved?"本地已保存账号会话":"尚未连接账号";
  el("verification").textContent="上次上游身份确认："+time(s.verified_at);
  el("attempt").textContent=time(s.attempted_at); el("success").textContent=time(s.succeeded_at);
  el("latest").textContent=s.samples.length?time(s.samples[0].measured_ms/1000):"—";
  el("next").textContent=time(s.next_attempt_at); el("zone").textContent=displayZone;
  el("configured").textContent="当前间隔 "+s.poll_interval_seconds+" 秒";
  el("paused").textContent=paused?"已暂停，仍可手动同步":"已启用"; el("pause").textContent=paused?"恢复自动采集":"暂停自动采集";
  if (!dirty) el("interval").value=s.poll_interval_seconds;
  for (const b of document.querySelectorAll("[data-seconds]")) b.setAttribute("aria-pressed",Number(b.dataset.seconds)===s.poll_interval_seconds);
  rows("samples",s.samples.map(v=>[time(v.measured_ms/1000),v.bpm+" bpm",
    [Object.entries(JSON.parse(v.source)).map(([k,n])=>k+" "+n).join(" · "),v.device && "设备 "+v.device].filter(Boolean).join(" / ") || "华为运动健康云 · 设备未知"]),"尚无有效心率测量",3);
  rows("runs",s.runs.map(r=>[time(r.started),r.status+(r.issues.length?" · "+r.issues.join(", "):""),r.duration_ms==null?"—":r.duration_ms+" ms",r.requests+" / "+r.refreshes,r.rows_seen+" / "+r.valid,r.inserted+" / "+r.updated]),"尚无采集记录",6);
  const key=[s.samples[0]?.measured_ms,s.samples[0]?.bpm,s.status,paused].join("-");
  if (key!==version) {version=key;el("heart").src="/heart.svg?v="+Date.now();}
}
function action(button, fn) {
  return async event=>{event.preventDefault();button.disabled=true;el("notice").textContent="";
    try {await fn();await load();} catch(err){el("notice").textContent=err.message;} finally{button.disabled=false;}};
}
el("interval").oninput=()=>{dirty=true;};
for(const b of document.querySelectorAll("[data-seconds]")) b.onclick=()=>{el("interval").value=b.dataset.seconds;dirty=true;};
el("intervalForm").onsubmit=action(el("intervalForm").querySelector("button[type=submit]"),async()=>{
  await api("settings","PATCH",JSON.stringify({poll_interval_seconds:Number(el("interval").value)}));dirty=false;el("notice").textContent="查询间隔已保存。";});
el("pause").onclick=action(el("pause"),()=>api("settings","PATCH",JSON.stringify({paused:!paused})));
el("sync").onclick=action(el("sync"),async()=>{el("notice").textContent="正在查询云端…";await api("sync","POST");el("notice").textContent="本轮查询已结束，请查看采集状态。";});
el("import").onclick=action(el("import"),async()=>{const f=el("session").files[0];if(!f||f.size>65536)throw Error("请选择小于 64 KiB 的会话 JSON。");
  await api("session","POST",await f.text());el("session").value="";el("notice").textContent="本人会话已保存。";});
async function refresh(){try{await load();}catch(err){el("notice").textContent=err.message;}finally{setTimeout(refresh,15000);}}refresh();

