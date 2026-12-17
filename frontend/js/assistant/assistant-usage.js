import {control,svg} from './assistant-shell.js';

export const usagePanel=`<section id="orb-usage-panel" aria-label="我的用量" hidden>
  <div class="au-head">
    <strong>我的用量</strong>
    ${control('au-refresh','refresh','刷新用量')}
    <button type="button" id="au-back" class="ghost">${svg('back')}返回对话</button>
  </div>
  <div class="au-period" role="group" aria-label="统计周期">
    <button type="button" data-days="1">今天</button>
    <button type="button" data-days="7">最近 7 天</button>
    <button type="button" data-days="30">最近 30 天</button>
  </div>
  <div id="au-report" aria-live="polite"></div>
</section>`;

const fmt=n=>n.toLocaleString('zh-CN');
const shortDate=d=>d.slice(5).replace('-','/');
function sum(rows){
  const result={calls:0,failed:0,input:0,output:0,cached:0};
  for(const row of rows){
    result.calls+=row.calls;
    result.failed+=row.failed;
    for(const k of ['input','output','cached'])result[k]+=row[k+'_tokens']??0;
  }
  result.tokens=result.input+result.output;
  for(const k of ['input','output','cached']){
    const known=rows.reduce((n,r)=>n+r[k+'_known'],0);
    result[k+'Missing']=result.calls>known;
    result[k+'Text']=result.calls&&!known?'—':fmt(result[k]);
  }
  result.partial=result.inputMissing||result.outputMissing;
  result.tokenText=result.inputText==='—'&&result.outputText==='—'?'—':fmt(result.tokens);
  return result;
}

export function bindUsage({$,signal},api,esc){
  const panel=$('#orb-usage-panel'),trigger=$('#orb-usage'),workspace=$('.orb-workspace');
  const report=$('#au-report'),back=$('#au-back'),refresh=$('#au-refresh');
  let days=7,selected='',metric='tokens',version=0,data;
  trigger.setAttribute('aria-controls',panel.id);
  trigger.setAttribute('aria-expanded','false');
  function close(restore=true){
    if(panel.hidden)return;
    version++;
    panel.hidden=true;
    workspace.hidden=false;
    trigger.setAttribute('aria-expanded','false');
    back.removeAttribute('data-escape');
    if(restore)trigger.focus({preventScroll:true});
  }
  function summary(rows,caption){
    const t=sum(rows);
    return `<div class="au-caption">${caption}</div>
      <div class="au-numbers">
        <div><small>已记录 Token</small><b>${t.tokenText}</b></div>
        <div><small>调用次数</small><b>${fmt(t.calls)}</b></div>
        <div><small>失败次数</small><b>${fmt(t.failed)}</b></div>
      </div>
      <div class="au-parts"><span>输入 ${t.inputText}</span><span>输出 ${t.outputText}</span><span>缓存命中 ${t.cachedText}</span></div>
      ${t.partial?'<p class="au-note">部分调用未返回 Token 数，以上仅统计已上报部分。</p>':''}`;
  }
  function chart(){
    const daily=data.dates.map(date=>({date,...sum(data.items.filter(r=>r.day===date))}));
    const peak=Math.max(1,...daily.map(d=>d[metric]));
    const bars=daily.map(d=>{
      const unavailable=d.date<data.since&&!d.calls;
      const label=unavailable?'尚未开始统计':`${fmt(d.calls)} 次调用 · ${d.tokenText} Token`;
      const height=d[metric]?Math.max(4,100*d[metric]/peak):0;
      return `<button type="button" data-date="${d.date}" aria-pressed="${selected===d.date}" data-hint="${shortDate(d.date)} · ${label}"
        aria-label="${d.date} · ${label}" ${unavailable?'disabled':''}>
        <i style="height:${height}%"></i></button>`;
    }).join('');
    return `<div class="au-trend"><strong>每日趋势</strong>
      <button type="button" data-metric="tokens" aria-pressed="${metric==='tokens'}">Token</button>
      <button type="button" data-metric="calls" aria-pressed="${metric==='calls'}">调用次数</button></div>
      <div class="au-bars" role="group" aria-label="按日期查看用量">${bars}</div>
      <div class="au-dates">${daily.filter((_,i)=>days===7||[0,7,14,21,29].includes(i)).map(d=>`<span>${shortDate(d.date)}</span>`).join('')}</div>
      <div class="au-hint">点击柱形查看当天明细</div>`;
  }
  function details(rows){
    const groups=new Map();
    for(const row of rows){
      const key=JSON.stringify([row.model,row.source,row.purpose]);
      if(!groups.has(key))groups.set(key,[]);
      groups.get(key).push(row);
    }
    const items=[...groups.values()].map(group=>({...group[0],...sum(group)}))
      .sort((a,b)=>b[metric]-a[metric]||b.calls-a.calls);
    return `<div class="au-breakdown"><strong>模型与用途</strong><span>调用</span><span>Token</span></div>
      ${items.map(r=>`<div class="au-breakdown">
        <div><b>${esc(r.model)}</b><small>${r.source==='game'?'游戏内':'启动器'} · ${esc(r.purpose)}</small></div>
        <span>${fmt(r.calls)}</span><span>${r.tokenText}</span></div>`).join('')||'<p class="au-empty">这段时间没有调用记录</p>'}`;
  }
  function render(){
    const rows=data.items.filter(r=>!selected||r.day===selected);
    const range=selected|| (days===1?data.dates[0]:shortDate(data.dates[0])+' – '+shortDate(data.dates.at(-1)));
    const caption=`${range} · 北京时间 ${selected?'<button type="button" data-date="">查看整个周期</button>':''}`;
    report.innerHTML=summary(rows,caption)+(days===1?'':chart())+details(rows)+
      `<p class="au-note">每次模型请求计一次，识图、工具调用后的回答和会话标题可能分别计数。缓存命中不重复计入总量。— 表示未上报。</p>
       <p class="au-note">自 ${data.since} 起统计本账号，保留最近 30 天。</p>`;
  }
  async function load(){
    const id=++version;
    panel.querySelectorAll('[data-days]').forEach(b=>b.setAttribute('aria-pressed',String(+b.dataset.days===days)));
    refresh.disabled=true;
    report.textContent='正在读取用量…';
    try{
      const result=await api('/me/ai/usage?days='+days);
      if(signal.aborted||id!==version)return;
      data=result;
      if(!data.dates.includes(selected))selected='';
      render();
    }catch{
      if(id===version)report.innerHTML='<p role="alert">用量读取失败，请点击上方刷新按钮重试。</p>';
    }finally{if(id===version)refresh.disabled=false}
  }
  trigger.onclick=()=>{
    if(!panel.hidden)return close();
    workspace.hidden=true;
    panel.hidden=false;
    selected='';
    panel.scrollTop=0;
    trigger.setAttribute('aria-expanded','true');
    back.setAttribute('data-escape','');
    back.focus({preventScroll:true});
    load();
  };
  back.onclick=()=>close();
  refresh.onclick=load;
  function hint(e){
    const label=report.querySelector('.au-hint');
    if(label)label.textContent=e.target.closest('[data-hint]')?.dataset.hint||'点击柱形查看当天明细';
  }
  report.addEventListener('pointerover',hint);
  report.addEventListener('focusin',hint);
  report.addEventListener('pointerleave',hint);
  panel.addEventListener('click',e=>{
    const button=e.target.closest('button');
    if(!button||button.disabled)return;
    const d=button.dataset;
    if(d.days){days=+d.days;selected='';load();return}
    if('date' in d)selected=d.date===selected?'':d.date;
    else if(d.metric)metric=d.metric;
    else return;
    render();
    const target=d.metric?'[data-metric="'+metric+'"]':d.date?'[data-date="'+d.date+'"]':'[data-days="'+days+'"]';
    panel.querySelector(target)?.focus({preventScroll:true});
  });
  return {close,open:()=>!panel.hidden};
}
