// Independent admin application. Never use the player's browser session cookie.
import {mountModelForm} from './assistant/personal-models.js';
import {item} from './shared/items.js';
import {pages as operations,operationsView,bindOperations} from './admin/admin-operations.js';
import {mountBrandCube,syncThemeButtons,toggleTheme} from './shared/voxel-3d.js';

const $=q=>document.querySelector(q), root=$('#root'), modal=$('#modal');
const pages={
 ...operations,
 dashboard:['feed','运营概览'],reports:['notice','举报工单'],
 manage:['mine','帖子管理'],users:['friends','用户管理'],
 words:['tags','敏感词库'],audit:['day','操作日志'],settings:['settings','账号设置']
};
const filters=new Map();
const states={page:'dashboard',q:'',pn:1,status:'all',user:null}; let paint=0;
const esc=s=>String(s??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const short=(s,n=65)=>s?.length>n?s.slice(0,n)+'…':s||'（无文字）';
const dt=s=>s?new Date(s).toLocaleString('zh-CN',{hour12:false,timeZone:'Asia/Shanghai'}):'—';
const token=()=>sessionStorage.getItem('atlas-admin')||'';
const badge=(s,warn=false)=>`<span class="badge ${warn?'amber':''}">${esc(s)}</span>`;
function toast(t){$('#message').textContent=t;clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('#message').textContent='',3500)}
async function api(path,method='GET',body){
 const r=await fetch('/api'+path,{method,credentials:'omit',headers:{Authorization:'Bearer '+token(),...(body?{'Content-Type':'application/json'}:{})},...(body?{body:JSON.stringify(body)}:{})});
 const x=await r.json();if(!r.ok){if(r.status===401&&states.user){clearSession();login()}throw Error(typeof x.detail==='string'?x.detail:'请检查输入后重试')}return x;
}
function clearSession(){dlgSeq++;pageReq++;filters.clear();sessionStorage.removeItem('atlas-admin');states.user=null;if(modal.open)modal.close()}
const brand='<div class="brand"><div><b>方块工坊</b><small>管理后台</small></div></div>';
const themeButton='<button id="theme" type="button" data-theme-toggle aria-label="切换明暗主题"></button>';
function theme(){mountBrandCube(root.querySelector('.brand'));syncThemeButtons();$('#theme').onclick=toggleTheme}
function login(){root.innerHTML=`<div class="login"><form id="login"><div class="line">${brand}${themeButton}</div><h1>${item('lock',24)}管理员登录</h1><label for="un">管理账号</label><input id="un" name="username" autocomplete="username" required><label for="pw">密码</label><input id="pw" type="password" name="password" autocomplete="current-password" required><p class="error" id="login-error" role="alert"></p><button type="submit" class="primary">进入管理台</button><div class="line"><button type="button" data-demo="admin">填入演示账号</button><a href="/">返回玩家端</a></div></form></div>`;
 theme();
 $('[data-demo]').onclick=()=>{$('#un').value='admin';$('#pw').value='Admin123!'};
 $('#login').onsubmit=async e=>{e.preventDefault();const b=e.target.querySelector('button[type=submit]');b.disabled=true;try{const x=await api('/auth/login','POST',Object.fromEntries(new FormData(e.target)));sessionStorage.setItem('atlas-admin',x.token);if(x.user.role!=='admin'){await api('/auth/logout','POST');clearSession();throw Error('请使用管理员账号登录')}states.user=x.user;go(location.hash.slice(1)||'dashboard')}catch(err){$('#login-error').textContent=err.message}finally{b.disabled=false}}}
function dlg(title,body){modal.innerHTML=`<div class="dialog-head"><h2 id="dialog-title">${esc(title)}</h2><button id="close-modal" aria-label="关闭">×</button></div>${body}<p id="dialog-error" class="error" role="alert"></p>`;if(!modal.open)modal.showModal();$('#close-modal').onclick=()=>modal.close()}
function confirm(title,body,run){const seq=++dlgSeq;dlg(title,`<p class="note">${esc(body)}</p><button class="primary" id="confirm">确认${esc(title)}</button>`);$('#confirm').onclick=async e=>{const btn=e.currentTarget;btn.disabled=true;try{await run();if(states.page==='manage')moderationEvents?.postMessage('changed');if(!states.user||seq!==dlgSeq)return;modal.close();toast('操作已保存');await load()}catch(err){if(seq!==dlgSeq||!btn.isConnected)return;if($('#dialog-error'))$('#dialog-error').textContent=err.message;btn.disabled=false}}}
const names={hide_post:'下架帖子',restore_post:'恢复帖子',delete_post:'删除帖子',disable_user:'停用用户',enable_user:'启用用户',delete_user:'删除用户',add_word:'添加敏感词',delete_word:'移除敏感词',review_decision:'举报处理决定'};
// Send only an invalidation signal. Every tab reads the current state with its own session.
const moderationEvents = typeof BroadcastChannel === 'function' ? new BroadcastChannel('atlas-admin-review') : null;
let refreshOnClose = false, dlgSeq = 0, pageReq = 0;
function refreshReview() {
  if (!states.user || !['manage', 'reports', 'dashboard'].includes(states.page)) return;
  if (modal.open) { refreshOnClose = true; return; }
  load();
}
if (moderationEvents) moderationEvents.onmessage = refreshReview;
modal.addEventListener('close', () => {
  dlgSeq++;
  if (refreshOnClose) { refreshOnClose = false; refreshReview(); }
});
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && states.page === 'manage') refreshReview();
});
function go(page,status){
 const next=page==='ai'?'settings':Object.hasOwn(pages,page)?page:'dashboard';
 const rail=root.querySelector('.rail');
 if(rail){
   const menu=$('#menu-toggle');
   if(menu.getAttribute('aria-expanded')==='true')menu.click();
   if(states.page===next&&!status){
     if(location.hash!=='#'+next)history.replaceState(null,'','#'+next);
     if (next === 'manage' || next === 'reports') refreshReview();
     return;
   }
   filters.set(states.page,{q:states.q,pn:states.pn,status:states.status});
 }
 Object.assign(states,{page:next,q:'',pn:1,status:'all'},filters.get(next));
 if(status){states.status=status;states.pn=1}
 dlgSeq++;pageReq++;
 history.replaceState(null,'','#'+next);
 document.title=pages[next][1]+' · 方块工坊管理';
 if(rail){
   for(const b of rail.querySelectorAll('[data-view]')){
     if(b.dataset.view===next)b.setAttribute('aria-current','page');
     else b.removeAttribute('aria-current');
   }
   $('#content').replaceChildren();
   window.scrollTo(0,0);
 }else shell();
 load();
}
const sections=[
 ['社区',['dashboard','reports','manage','users']],
 ['运维',Object.keys(operations)],
 ['系统',['words','audit','settings']],
];
function shell(){
 const {page,user}=states;
 const groups=sections.map(([section,keys])=>`
   <section class="nav-set" aria-label="${section}">
     <small>${section}</small>
     ${keys.map(id=>`<button data-view="${id}" ${page===id?'aria-current="page"':''}>
       <span class="item-slot">${item(pages[id][0],25)}</span>${pages[id][1]}
     </button>`).join('')}
   </section>`).join('');
 root.innerHTML=`<header class="rail">
   ${brand}
   <button id="menu-toggle" aria-controls="ops-nav" aria-expanded="false">管理菜单</button>
   <nav id="ops-nav" aria-label="管理导航">${groups}</nav>
   <div class="account-tools">
     <span class="admin-identity" title="${esc(user.nickname)}">${esc(user.nickname)}</span>
     ${themeButton}
     <a href="/" target="_blank" rel="noopener" title="在新标签页打开玩家端">玩家端 ↗</a>
     <button id="out" title="退出登录 · ${esc(user.nickname)}">退出</button>
   </div>
 </header>
 <main class="main">
   <div id="content" aria-live="polite"></div>
 </main>`;
 theme();
 const toggle=$('#menu-toggle');
 function setMenu(on){
   toggle.setAttribute('aria-expanded',String(on));
   $('.rail').classList.toggle('menu-open',on);
   toggle.textContent=on?'收起菜单':'管理菜单';
 }
 toggle.onclick=()=>setMenu(toggle.getAttribute('aria-expanded')!=='true');
 $('.rail').onkeydown=e=>{
   if(e.key==='Escape'&&toggle.getAttribute('aria-expanded')==='true'){
     setMenu(false);
     toggle.focus();
   }
 };
 root.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>{
   go(b.dataset.view);
   if(toggle.offsetWidth)toggle.focus();
 });
 $('#out').onclick=async()=>{try{await api('/auth/logout','POST')}finally{clearSession();login()}};
}
window.addEventListener('hashchange',()=>{
 if(states.user&&root.querySelector('.rail'))go(location.hash.slice(1));
});
const head=(desc='',extra='')=>`<div class="head"><div><h1>${item(pages[states.page][0],29)}${pages[states.page][1]}</h1>${desc?`<p>${desc}</p>`:''}</div>${extra}</div>`;
function table(cols,rows){
 if(!rows.length)return '<div class="empty">没有符合条件的记录。</div>';
 const headers=cols.map(c=>`<th scope="col" role="columnheader">${esc(c)}</th>`).join('');
 const body=rows.map(row=>{
   const cells=row.map((html,i)=>`<td role="cell">
     <span class="cell-label" aria-hidden="true">${esc(cols[i])}</span>
     <div class="cell-body">${html}</div></td>`).join('');
   return `<tr role="row">${cells}</tr>`;
 }).join('');
 return `<div class="table-box"><table role="table">
   <thead role="rowgroup"><tr role="row">${headers}</tr></thead>
   <tbody role="rowgroup">${body}</tbody></table></div>`;
}
const pager=(total,size)=>`<div class="pager"><button data-page="-1" ${states.pn===1?'disabled':''}>上一页</button><small>第 ${states.pn} 页 / 共 ${Math.max(1,Math.ceil(total/size))} 页　·　${total} 条</small><button data-page="1" ${states.pn*size>=total?'disabled':''}>下一页</button></div>`;
function filter(placeholder){return `<form class="tools" id="filter"><input name="q" type="search" aria-label="搜索" value="${esc(states.q)}" placeholder="${placeholder}"><button class="primary">${item('vision',17)}搜索</button><button type="button" id="reset">清除</button></form>`}
function chart(trend){
 const max=Math.max(1,...trend.flatMap(x=>[x.posts,x.users]));
 return `<svg class="chart" viewBox="0 0 520 158" role="img" aria-label="近七日发帖和注册数量">${[0,1,2,3].map(i=>`<line x1="10" x2="512" y1="${15+i*36}" y2="${15+i*36}"/>`).join('')}${trend.map((x,i)=>{
  const pos=25+i*73, hp=103*x.posts/max, hu=103*x.users/max;
  return `<rect x="${pos}" y="${123-hp}" width="14" height="${hp}" fill="var(--chart-green)"><title>${x.date} 发帖：${x.posts}</title></rect>${x.posts?`<text x="${pos+7}" y="${119-hp}" text-anchor="middle" font-size="10">${x.posts}</text>`:''}<rect x="${pos+17}" y="${123-hu}" width="14" height="${hu}" fill="var(--chart-gold)"><title>${x.date} 注册：${x.users}</title></rect>${x.users?`<text x="${pos+24}" y="${119-hu}" text-anchor="middle" font-size="10">${x.users}</text>`:''}<text class="chart-date" x="${pos}" y="147" font-size="12">${x.date.slice(5)}</text>`;
 }).join('')}</svg>`;
}
function kindsChart(kinds){
 const defs=[['image','图文动态','var(--chart-green)'],['video','视频动态','var(--chart-gold)'],['text','纯文字','var(--chart-blue)']];
 const rows=defs.map(([k,label,color])=>({k,label,color,count:Number(kinds?.find(x=>x.kind===k)?.count||0)}));
 const total=rows.reduce((a,b)=>a+b.count,0);
 if(!total)return '<p class="muted">暂无动态数据</p>';
 const r=46, circ=2*Math.PI*r; let offset=0;
 const arcs=rows.filter(x=>x.count>0).map(x=>{
  const len=circ*(x.count/total), seg=`<circle cx="60" cy="60" r="${r}" fill="none" stroke="${x.color}" stroke-width="18" stroke-dasharray="${len.toFixed(2)} ${circ.toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 60 60)"><title>${x.label}：${x.count}</title></circle>`;
  offset+=len;return seg;
 }).join('');
 const legend=rows.map(x=>`<div class="donut-item"><span class="swatch" style="background:${x.color}"></span><span class="donut-name">${x.label}</span><b>${x.count}</b><small>${Math.round(x.count*100/total)}%</small></div>`).join('');
 return `<div class="donut-wrap"><svg class="donut-svg" viewBox="0 0 120 120" role="img" aria-label="内容形态占比环形图"><circle cx="60" cy="60" r="${r}" fill="none" stroke="var(--well)" stroke-width="18"/>${arcs}<text x="60" y="57" text-anchor="middle" font-size="19" font-weight="700">${total}</text><text x="60" y="73" text-anchor="middle" font-size="10">条动态</text></svg><div class="donut-legend">${legend}</div></div>`;
}
function tagsChart(tags){
 if(!tags?.length)return '<p class="muted">暂无标签数据</p>';
 const max=Math.max(1,...tags.map(t=>Number(t.count||0)));
 return `<div class="bar-list">${tags.slice(0,6).map(t=>`<div class="bar-row"><span class="bar-label"># ${esc(t.name)}</span><div class="bar-track"><i class="bar-fill" style="width:${Math.max(8,Math.round(t.count*100/max))}%"></i></div><b class="bar-val">${t.count}</b></div>`).join('')}</div>`;
}
function activityChart(topUsers){
 if(!topUsers?.length)return '<p class="muted">暂无普通玩家活动数据</p>';
 const max=Math.max(1,...topUsers.map(u=>Number(u.total||0)));
 return `<div class="bar-list">${topUsers.map(u=>{
  const total=Number(u.total||0), pct=total?Math.max(8,Math.round(total*100/max)):0;
  const pW=total?Math.round(u.posts*100/total):0, cW=total?Math.round(u.comments*100/total):0, rW=Math.max(0,100-pW-cW);
  return `<div class="activity-row"><div class="activity-head"><b>${esc(u.nickname)}</b><small>${u.posts} 帖 · ${u.comments} 评 · ${u.ratings} 评星</small></div><div class="bar-track"><div class="activity-bar" style="width:${pct}%"><i style="width:${pW}%;background:var(--chart-green)" title="发帖 ${u.posts}"></i><i style="width:${cW}%;background:var(--chart-gold)" title="评论 ${u.comments}"></i><i style="width:${rW}%;background:var(--chart-blue)" title="评分 ${u.ratings}"></i></div></div></div>`;
 }).join('')}</div><div class="legend" style="margin-top:10px"><i style="background:var(--chart-green)"></i>发帖<i style="background:var(--chart-gold)"></i>评论<i style="background:var(--chart-blue)"></i>评分</div>`;
}
function row(a,b){return `<div class="queue-row"><span>${a}</span><strong>${b}</strong></div>`}
async function dashboard(){
 const [s,w,logs]=await Promise.all([api('/admin/stats'),api('/admin/workspace'),api('/admin/audit')]);
 const c=s.counts;
 const metrics=[
   ['users','周活跃玩家',c.active_7d],
   ['manage','社区帖子',c.posts],
   ['reports','待处理举报',w.pending],
 ];
 const items=metrics.map(([route,name,value])=>`<button class="stat" data-to="${route}" ${route==='reports'?'data-status="open"':''}
    title="${pages[route][1]}"><span class="stat-slot">${item(pages[route][0],32)}</span><span>${name}</span><b>${value}</b></button>`).join('');
 const records=logs.slice(0,4).map(x=>row(esc(names[x.action]||x.action),esc(dt(x.created_at)))).join('')||'<p class="muted">暂无管理记录。</p>';
 return head()+
 `<section class="stats" aria-label="社区数据">${items}</section>
 <div class="panes"><section class="panel"><div class="line"><h2>${item('java',21)}近七天社区增长</h2><span class="legend"><i></i>发帖<i></i>注册</span></div>${chart(s.trend)}</section>
 <section class="panel dispatch">
   <h2>${item('notice',21)}内容审核</h2>
   <div class="review-summary">
     ${row('待核实举报',w.pending?badge(w.pending+' 条',true):'暂无')}
     ${row('已下架帖子',c.hidden+' 条')}
   </div>
   <div class="actions">
     <button class="primary" data-to="reports" data-status="${w.pending?'open':'all'}">${w.pending?'处理举报':'举报记录'}</button>
     <button data-to="manage">查看帖子</button>
   </div>
 </section></div>
 <div class="analytics-grid">
   <section class="panel"><div class="line"><h2>${item('shot',21)}动态类型</h2></div>${kindsChart(s.kinds)}</section>
   <section class="panel"><div class="line"><h2>${item('tags',21)}热门标签</h2><small class="muted">TOP 6</small></div>${tagsChart(s.tags)}</section>
   <section class="panel"><div class="line"><h2>${item('star',21)}活跃玩家排行</h2></div>${activityChart(s.top_users||[])}</section>
 </div>
 <details class="extras"><summary>管理记录与互动数据</summary><div class="panes"><section class="panel"><div class="line"><h2>最近操作</h2><button class="link" data-to="audit">全部记录 →</button></div>${records}</section><section class="panel"><h2>社区互动</h2>${row('评分 / 评论',c.ratings+' / '+c.comments)}${row('实测记录',w.plays)}${row('热门标签',s.tags.slice(0,3).map(x=>'#'+esc(x.name)).join('　')||'暂无')}</section></div></details>`;
}
async function paged(path, size) {
  const stamp = paint;
  const query = new URLSearchParams({q:states.q, page:states.pn});
  if (path === '/posts') query.set('page_size', size);
  const result = await api(path + '?' + query);
  const last = Math.max(1, Math.ceil(result.total / size));
  if (stamp !== paint || states.pn <= last) return result;
  // Deleting the final row can remove the page itself.
  states.pn = last;
  query.set('page', last);
  return api(path + '?' + query);
}
async function manage() {
 const p = await paged('/posts',15);
 const scope = {friends:'好友可见',private:'私密',public:'公开'};
 return head('核对文字、媒体、作者和可见范围。下架后可恢复。') + filter('关键词搜索帖子') +
   table(['编号 / 作者','内容摘要','状态','操作'],p.items.map(x=>[
     '#'+x.id+'<br>'+esc(x.nickname),esc(short([x.title,x.content].filter(Boolean).join(' · '))),
     badge(x.hidden ? '已下架' : scope[x.visibility], x.hidden),
     `<div class="actions"><button data-detail="${x.id}">查看</button>
       <button data-togglepost="${x.id}" data-enable="${x.hidden?1:0}">${x.hidden?'恢复':'下架'}</button>
       <button class="warn" data-delpost="${x.id}">删除</button></div>`
   ])) + pager(p.total,15);
}
async function users(){const p=await paged('/admin/users',20);return head('查找玩家、核对账号状态并管理访问权限。')+filter('用户名或昵称')+table(['用户','角色','最后活跃','状态','操作'],p.items.map(x=>[esc(x.nickname)+'<br><small>@'+esc(x.username)+'</small>',x.role==='admin'?'管理员':'玩家',esc(dt(x.last_active)),badge(x.disabled?'已停用':'正常',x.disabled),x.role==='admin'?'受保护':`<div class="actions"><button data-toggleuser="${x.id}" data-enable="${x.disabled?1:0}">${x.disabled?'启用':'停用'}</button><button class="warn" data-deluser="${x.id}">删除</button></div>`]))+pager(p.total,20)}
let reports=[];
async function cases() {
 const stamp = paint;
 const rows = await api('/admin/reports');
 if (stamp !== paint) return '';
 reports = rows;
 const list = rows.filter(r=>states.status==='all'||(states.status==='closed'?r.done:!r.done));
 const options = [['all','全部'],['open','待处理'],['closed','已处理']].map(([k,v])=>
   `<option value="${k}" ${states.status===k?'selected':''}>${v}</option>`).join('');
 return head('核对帖子或评论，记录处理结果。') +
   `<div class="tools"><label>状态 <select id="status">${options}</select></label></div>` +
   table(['工单','举报对象','举报说明','举报人','状态','操作'],list.map(r=>[
     '#'+r.id,
     r.comment_id ? `评论 #${r.comment_id}<br><small>帖子 #${r.pid}</small>` : '帖子 #'+r.pid,
     esc(short(r.reason)),esc(r.nickname),
     badge(r.done?'已处理':'待处理',!r.done),
     `<button data-case="${r.id}">核查工单</button>`
   ]));
}
async function words(){const items=await api('/admin/words');return head('新增词条用于后续内容过滤。')+'<form id="word-form" class="tools"><input name="word" maxlength="30" required aria-label="新敏感词" placeholder="输入新词条"><button class="primary">添加词条</button></form><section class="panel"><p class="muted">点击词条可移除</p><div class="words">'+items.map(w=>`<button data-word="${esc(w)}">${esc(w)}　×</button>`).join('')+'</div></section>'}
async function audit(){
  const logs=await api('/admin/audit');
  const rows=logs.map(x=>[dt(x.created_at),x.actor,names[x.action]||x.action,x.target])
    .filter(fields=>fields.join(' ').toLowerCase().includes(states.q.trim().toLowerCase()));
  return head('最近 100 次管理操作。')+
    filter('搜索操作者、动作或对象')+table(['时间','操作者','动作','对象 / 说明'],rows.map(row=>row.map(esc)));
}
function settings(){
 return head('')+`<div class="admin-settings">
  <form id="pwd" class="panel"><h2>修改登录密码</h2><label for="old-pwd">原密码</label><input id="old-pwd" required type="password" name="old_password" autocomplete="current-password"><label for="new-pwd">新密码 · 8–72 位</label><input id="new-pwd" required type="password" name="new_password" minlength="8" maxlength="72" autocomplete="new-password"><p class="muted">更新后将退出所有该账号的登录会话。</p><button class="primary">保存新密码</button></form>
  <section id="admin-models" class="panel">
    <h2>社区默认模型</h2>
    <p class="hint">玩家可以在自己的账号中单独设置模型。</p>
    <div class="model-form-host">正在读取模型设置…</div>
  </section>
 </div>`;
}
async function loadModels(host){
 try{
   const config=await api('/admin/ai');
   if(!host.isConnected)return;
   mountModelForm(host,{config,admin:true,api:(path,options={})=>api(path,options.method,options.body)});
 }catch(err){
   if(!host.isConnected)return;
   host.innerHTML='<p class="error">'+esc(err.message)+'</p><button type="button">重试</button>';
   host.querySelector('button').onclick=()=>{host.textContent='正在读取模型设置…';loadModels(host)};
 }
}
const screens={dashboard,reports:cases,manage,users,words,audit,settings};
async function load(){
 const stamp=++paint, el=$('#content'), name=states.page;
 const isOps=Object.hasOwn(operations,name);
 if(!el)return;
 const controls=el.querySelector(':scope > .tools');
 el.setAttribute('aria-busy','true');
 try{
  const content=isOps ? await operationsView(name,{api,esc}) : await screens[name]();
  if(stamp!==paint||!el.isConnected)return;
  if(controls && ['manage','users','reports','words','audit'].includes(states.page)){
   // Results follow the toolbar. Preserve any edits made while the query was pending.
   const next=document.createElement('template');
   next.innerHTML=content;
   const tools=next.content.querySelector('.tools');
   while(controls.nextSibling)controls.nextSibling.remove();
   while(tools.nextSibling)el.append(tools.nextSibling);
  }else el.innerHTML=content;
  if(isOps)bindOperations(name,{api,esc,toast});
  else bind();
 }catch(e){
  if(stamp!==paint||!el.isConnected)return;
  if(controls){toast(e.message);return}
  el.innerHTML='<p class="error">'+esc(e.message)+'</p><button id="retry">重新加载</button>';
  $('#retry').onclick=load;
 }finally{
  if(stamp===paint)el.removeAttribute('aria-busy');
 }
}
async function showPost(id, expectedSeq = null){const seq=expectedSeq??++dlgSeq;const x=await api('/posts/'+id);if(!states.user||seq!==dlgSeq||(expectedSeq!==null&&!modal.open))return false;dlg('帖子 #'+id,`<article class="post"><b>${esc(x.nickname)}</b> · ${esc(dt(x.created_at))}${x.title?'<h3>'+esc(x.title)+'</h3>':''}<p class="note">${esc(x.content)}</p>${x.media.map(m=>{const url='/api/media/'+encodeURIComponent(m.id)+'?token='+encodeURIComponent(token());return m.kind==='video'?`<video controls preload="metadata" src="${url}"></video>`:`<img alt="原帖图片" src="${url}">`}).join('')}<p>${x.tags.map(t=>badge('# '+t)).join(' ')} · ${x.comment_count} 条评论</p></article>`);return true}
function safe(fn){return async e=>{try{await fn(e)}catch(err){if(modal.open&&$('#dialog-error'))$('#dialog-error').textContent=err.message;else toast(err.message)}}}
async function showCase(r) {
 if (!r) return;
 const seq = ++dlgSeq;
 const p = await api('/posts/'+r.pid);
 if (!states.user || seq !== dlgSeq) return;
 const observed = r.stamp+'|'+p.updated_at;
 const isComment = r.comment_id != null;
 const target = isComment ? '评论' : '原帖';
 const comment = isComment ? `<h3 class="report-desc">被举报评论 #${r.comment_id} · ${esc(r.comment_author)}</h3>
   <div class="evidence" data-comment-evidence>${esc(r.comment_content)}</div>` : '';
 const decision = r.done ? badge('已处理') : `<form id="decision">
   <label for="decision-action">人工处理决定</label>
   <select id="decision-action" name="action">
     <option value="keep">结案，不改变${target}可见性</option>
     <option value="hide">下架${target}并结案</option>
   </select>
   ${isComment ? '<p class="hint">仅下架这条评论，保留原帖和其他回复。</p>' : ''}
   <label for="decision-note">处理原因</label>
   <textarea id="decision-note" required name="note" maxlength="300" placeholder="说明判断依据，写入审计日志"></textarea>
   <button class="primary">确认并记录</button></form>`;
 dlg('工单 #'+r.id,`<div class="muted">举报人 ${esc(r.nickname)}　·　${dt(r.stamp)}</div>
   <h3 class="report-desc">举报理由</h3><div class="evidence">${esc(r.reason)}</div>${comment}
   <h3 class="report-desc">原帖 #${r.pid}</h3><div class="evidence">${esc([p.title,p.content].filter(Boolean).join('\n'))}</div>
   <button id="origin">查看完整帖子（${p.media.length} 个媒体）</button><hr>${decision}`);
 $('#origin').onclick=safe(async e=>{
   // Keep the decision, evidence and original revision together while reading the post.
   const btn = e.currentTarget;
   if (btn.disabled) return;
   btn.disabled = true;
   const caseNodes = [...modal.childNodes];
   try {
     const shown = await showPost(r.pid, seq);
     if (!shown || !modal.open || seq !== dlgSeq) return;
     modal.insertAdjacentHTML('beforeend','<button id="backcase">返回工单</button>');
     $('#backcase').onclick=()=>{
       modal.replaceChildren(...caseNodes);
       const origin = $('#origin');
       if (origin) { origin.disabled = false; origin.focus(); }
     };
   } finally {
     btn.disabled = false;
   }
 });
 if ($('#decision')) $('#decision').onsubmit = safe(async e=>{
   e.preventDefault();
   const form = e.currentTarget;
   const submit = form.querySelector('button[type=submit],button.primary');
   if (submit.disabled) return;
   submit.disabled = true;
   const body = {...Object.fromEntries(new FormData(form)),observed};
   try {
     await api('/admin/reports/'+r.id+'/decision','POST',body);
     moderationEvents?.postMessage('changed');
     if (form.isConnected) modal.close();
     toast(body.action==='hide' ? target+'已下架' : '处理结果已记录');
     await load();
   } finally { submit.disabled = false; }
 });
}
function bind(){
 const modelHost=$('#admin-models .model-form-host');
 if(modelHost)loadModels(modelHost);
 const bindAll=(q,fn)=>document.querySelectorAll(q).forEach(b=>b.onclick=safe(()=>fn(b)));
 bindAll('[data-to]',b=>go(b.dataset.to,b.dataset.status));bindAll('[data-page]',async b=>{const next=states.pn+Number(b.dataset.page);if(next<1||b.disabled)return;const pagerEl=b.closest('.pager'),oldPn=states.pn,req=++pageReq;const prevBtns=[...(pagerEl?.querySelectorAll('button')||[])].map(btn=>[btn,btn.disabled]);prevBtns.forEach(([btn])=>{btn.disabled=true});states.pn=next;await load();if(pagerEl?.isConnected){if(req===pageReq&&states.pn===next)states.pn=oldPn;prevBtns.forEach(([btn,wasDisabled])=>{btn.disabled=wasDisabled})}});if($('#filter')){$('#filter').onsubmit=e=>{e.preventDefault();pageReq++;states.q=e.target.q.value;states.pn=1;load()};$('#reset').onclick=()=>{pageReq++;$('#filter').elements.q.value='';states.q='';states.pn=1;load()}}
 bindAll('[data-detail]',b=>showPost(b.dataset.detail));bindAll('[data-case]',b=>showCase(reports.find(r=>r.id===Number(b.dataset.case))));if($('#status'))$('#status').onchange=e=>{states.status=e.target.value;load()};
 for(const [name,kind,end] of [['togglepost','帖子','/admin/posts/'],['toggleuser','账号','/admin/users/']])bindAll('[data-'+name+']',b=>{const id=b.dataset[name],on=b.dataset.enable==='1';confirm(b.textContent+kind,'对象：'+kind+' #'+id,()=>api(end+id+'/status','PUT',{enabled:on}))});
 for(const [name,kind,end] of [['delpost','帖子','/posts/'],['deluser','用户','/admin/users/']])bindAll('[data-'+name+']',b=>confirm('删除'+kind,kind+' #'+b.dataset[name]+' 将永久删除，关联记录也会移除。',()=>api(end+b.dataset[name],'DELETE')));
 bindAll('[data-word]',b=>confirm('移除词条',b.dataset.word,()=>api('/admin/words?word='+encodeURIComponent(b.dataset.word),'DELETE')));
 if($('#word-form'))$('#word-form').onsubmit=safe(async e=>{e.preventDefault();const word=e.target.word.value;await api('/admin/words','POST',{word});if(e.target.word.value===word)e.target.reset();await load()});
 if($('#pwd'))$('#pwd').onsubmit=safe(async e=>{e.preventDefault();await api('/auth/password','PUT',Object.fromEntries(new FormData(e.target)));clearSession();login();toast('密码已更新，请重新登录')});
}
try{if(!token())throw Error();states.user=await api('/auth/me');if(states.user.role!=='admin')throw Error();go(location.hash.slice(1)||'dashboard')}catch{clearSession();login()}
