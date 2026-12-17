import {item} from '../shared/items.js';

export const pages = {
  server:['console','运行监控'], tasks:['mod','后台任务'],
  api:['signal','API 统计'], usage:['ai','AI 用量'],
};
const periods = [[1,'近 1 小时'],[24,'近 24 小时'],[168,'近 7 天']];
const statuses = {running:'运行中',paused:'已暂停',queued:'排队中',cancelling:'正在取消',
  cancelled:'已取消',interrupted:'已中断',success:'已完成',failed:'失败'};
const number = n => n == null ? '—' : n.toLocaleString('zh-CN');
const percent = n => n == null ? '—' : number(n)+'%';
const ratio = (part,total) => part == null || !total ? null : Math.round(1000*part/total)/10;
const bytes = n => {
  if(n == null) return '—';
  const i = Math.min(4,Math.floor(Math.log(Math.max(1,n))/Math.log(1024)));
  return number(+(n/1024**i).toFixed(1))+' '+['B','KB','MB','GB','TB'][i];
};
const stamp = s => s ? new Date(s).toLocaleString('zh-CN',{hour12:false}) : '—';
const duration = s => {
  const clock = [Math.floor(s/3600)%24,Math.floor(s/60)%60,s%60].map(x=>String(x).padStart(2,'0'));
  return (s>=86400?Math.floor(s/86400)+' 天 ':'')+clock.join(':');
};
const cards = rows => `<div class="ops-cards">${rows.map(([icon,label,value,hint])=>
  `<div class="panel"><div>${item(icon,22)}${label}</div><strong>${value}</strong><small>${hint}</small></div>`
).join('')}</div>`;
const bar = n => `<span class="ops-track"><i style="width:${Math.min(100,n??0)}%"></i></span>`;
const panel = (label,body) => `<section class="panel"><h2>${label}</h2>${body}</section>`;
const facts = rows => `<dl class="ops-facts">${rows.map(([label,value])=>
  `<div><dt>${label}</dt><dd>${value}</dd></div>`).join('')}</dl>`;
const grid = (headers,rows,empty) => rows.length
  ? `<div class="ops-grid">${[headers,...rows].map(cells=>`<div class="ops-row" style="--count:${headers.length}">
    ${cells.map((cell,j)=>`<div><small>${headers[j]}</small>${cell}</div>`).join('')}</div>`).join('')}</div>`
  : `<p class="ops-empty">${empty}</p>`;

function server(s){
  const {database,cache,memory,disk}=s;
  const mode = s.mode==='standalone'?'单机服务':'社区服务';
  const capacity = (name,used,total) => {
    const pct=ratio(used,total);
    return `<div class="ops-meter"><div class="line"><b>${name}</b><small>${bytes(used)} / ${bytes(total)}　${percent(pct)}</small></div>${bar(pct)}</div>`;
  };
  return cards([
    ['day','运行时长',duration(s.uptime_seconds),mode],
    ['memory','服务进程 CPU',percent(s.cpu_percent),s.cpu_count+' 个逻辑处理器'],
    ['signal','进行中的请求',number(s.active),number(s.threads)+' 个 Python 线程'],
    ['backup','业务数据库',database.ok?'可读':'读取异常',bytes(database.size_bytes)],
  ])+`<div class="ops-pair">${panel('容量使用',capacity('系统内存',memory.used_bytes,memory.total_bytes)
    +capacity('数据盘',disk.used_bytes,disk.total_bytes)
    +(cache?capacity('资源缓存',cache.used_bytes,cache.limit_bytes):''))}
    ${panel('资源缓存',cache?facts([
      ['缓存条目',number(cache.entries)],['命中率',percent(ratio(cache.hits,cache.hits+cache.misses))],
      ['命中 / 未命中',number(cache.hits)+' / '+number(cache.misses)],['刷新次数',number(cache.refreshes)],
    ]):'<p>暂时无法读取缓存</p>')}</div><small>服务启动于 ${stamp(s.started_at)} · CPU 为服务进程占整机的比例</small>`;
}

const groupOf = status => {
  if(['failed','interrupted'].includes(status))return 'error';
  if(['running','cancelling','queued'].includes(status))return 'active';
  return status==='paused'?'paused':'ended';
};
function tasks(s,filter,esc){
  const groups=[['mod','进行中','active','含排队和取消中'],['day','已暂停','paused','等待继续'],
    ['memory','异常','error','失败或中断'],['filled','已结束','ended','完成或取消']];
  const rows = s.items.filter(t=>!filter||groupOf(t.status)===filter);
  return cards(groups.map(([icon,label,key,hint])=>[icon,label,s.items.filter(t=>groupOf(t.status)===key).length,hint]))
    + panel('任务列表', (s.unavailable.length?'<p class="ops-error">暂时无法读取启动器记录</p>':'')
      +grid(['任务','状态','进度','开始时间','结束时间'], rows.map(t=>[
        esc(t.summary),`<b class="ops-${groupOf(t.status)}">${statuses[t.status]||'未知'}</b>`,
        t.progress==null?'—':percent(t.progress)+bar(t.progress),stamp(t.started_at),stamp(t.finished_at)
      ]),filter?'没有符合筛选条件的任务':'暂无任务'))
    + `<small>显示当前 AI 回复与缓存刷新任务${s.local_enabled?'，以及最近 30 条游戏安装与目录同步记录。':'。社区服务不读取玩家设备上的任务。'}</small>`;
}

function trend({series,hours}){
  const max = Math.max(1,...series.map(b=>b.calls));
  const interval = {1:'5 分钟',24:'1 小时',168:'24 小时'}[hours];
  return `<section class="panel ops-trend"><div class="line"><h2>调用趋势</h2><small>每格 ${interval} · 峰值 ${number(Math.max(...series.map(b=>b.calls)))} 次</small></div>
    <div class="ops-bars">${series.map(b=>{
      const label=stamp(b.start)+' 起 · '+number(b.calls)+' 次';
      return `<span title="${label}" aria-label="${label}" role="img"><i style="height:${b.calls?Math.max(4,100*b.calls/max):0}%"></i></span>`;
    }).join('')}</div><div class="line"><small>${stamp(series[0].start)}</small><small>现在</small></div></section>`;
}
const ms = n => n==null?'—':number(n)+' ms';
function tokenCount(row,key){
  const n = row[key+'_known'];
  if(!n) return row.calls?'未上报':'—';
  return number(row[key+'_tokens'])+(n===row.calls?'':` <small>${n}/${row.calls} 次</small>`);
}
function stats(name,s,esc){
  const t=s.total, ai=name==='usage';
  const data=ai?[
    ['ai','模型调用',number(t.calls),number(t.failed)+' 次失败或中断'],
    ['upload','输入 Token',tokenCount(t,'input'),'含已上报的缓存命中'],
    ['mine','输出 Token',tokenCount(t,'output'),'模型生成'],
    ['saved','命中缓存 Token',tokenCount(t,'cached'),'不重复计入输入'],
  ]:[
    ['signal','API 请求',number(t.calls),'按已结束请求统计'],
    ['day','平均耗时',ms(t.mean_ms),'包含流式响应'],
    ['notice','客户端错误',number(t.client_errors),'HTTP 4xx'],
    ['memory','服务端错误',number(t.failed-t.client_errors),'HTTP 5xx'],
  ];
  const rows = s.items.map(r=>ai?
    [esc(r.label),esc(r.detail),number(r.calls),number(r.failed),ms(r.mean_ms),tokenCount(r,'input'),tokenCount(r,'output'),tokenCount(r,'cached')]:
    [`<code>${esc(r.label)}</code>`,esc(r.detail),number(r.calls),ms(r.mean_ms),number(r.client_errors),number(r.failed-r.client_errors)]);
  const headers=ai?['模型','用途','调用','失败 / 中断','平均耗时','输入','输出','命中缓存']:['接口','方法','请求','平均耗时','4xx','5xx'];
  return cards(data)+trend(s)+panel(ai?'模型与用途':'接口明细',grid(headers,rows,ai?'该时段暂无模型调用':'该时段暂无 API 请求'))
    +`<small>${ai?'仅汇总上游返回的 Token 数，分数表示有用量记录的调用次数占比。':'按路由模板合并，排除监控页面的轮询请求。'}</small>`;
}

const endpoint = (name,hours) => '/admin/operations/'+name+(hours?'?hours='+hours:'');
function body(name,s,esc,filter=''){
  if(name==='server')return server(s);
  if(name==='tasks')return tasks(s,filter,esc);
  return stats(name,s,esc);
}
export async function operationsView(name,{api,esc}){
  const history = ['api','usage'].includes(name);
  const data = await api(endpoint(name,history?24:0));
  const [icon,title] = pages[name];
  const controls = history?periods.map(([h,label])=>`<button data-period="${h}" aria-pressed="${h===24}">${label}</button>`).join(''):
    `${name==='tasks'?'<select aria-label="任务状态" id="ops-filter"><option value="">全部状态</option><option value="active">进行中</option><option value="paused">已暂停</option><option value="error">异常</option><option value="ended">已结束</option></select>':''}
     <button id="ops-auto" aria-pressed="true">每 5 秒刷新</button>`;
  return `<div id="operations" data-page="${name}">
    <div class="head"><div><h1>${item(icon,29)}${title}</h1><small id="ops-time">更新于 ${stamp(data.updated_at)}</small></div>
    <div class="ops-controls">${controls}<button id="ops-refresh">刷新</button></div></div>
    <div id="ops-notice" class="ops-error" role="status"></div>
    <div id="ops-data" aria-live="off">${body(name,data,esc)}</div></div>`;
}

export function bindOperations(name,{api,esc}){
  const root = document.querySelector('#operations');
  const get = q=>root.querySelector(q);
  const refresh=get('#ops-refresh'), auto=get('#ops-auto'), filter=get('#ops-filter');
  let hours = auto?0:24, busy=false;
  async function update(next=hours){
    if(busy||!root.isConnected)return;
    busy=refresh.disabled=true;
    try {
      const data=await api(endpoint(name,next));
      if(!root.isConnected)return;
      const content=body(name,data,esc,filter?.value);
      const out=get('#ops-data');
      if(content!==lastHTML){
        out.innerHTML=content;
        lastHTML=content;
      }
      hours=next;
      get('#ops-time').textContent='更新于 '+stamp(data.updated_at);
      get('#ops-notice').textContent='';
      root.querySelectorAll('[data-period]').forEach(b=>b.setAttribute('aria-pressed',String(+b.dataset.period===hours)));
    } catch(error) {
      get('#ops-notice').textContent='刷新失败，保留上次数据。'+error.message;
    } finally {busy=refresh.disabled=false}
  }
  let lastHTML='';
  refresh.onclick=()=>update();
  if(filter)filter.onchange=()=>update();
  root.querySelectorAll('[data-period]').forEach(b=>b.onclick=()=>update(+b.dataset.period));
  if(auto){
    auto.onclick=()=>auto.setAttribute('aria-pressed',String(auto.getAttribute('aria-pressed')!=='true'));
    const timer=setInterval(()=>{
      if(!root.isConnected)return clearInterval(timer);
      if(!document.hidden&&auto.getAttribute('aria-pressed')==='true')update();
    },5000);
  }
}
