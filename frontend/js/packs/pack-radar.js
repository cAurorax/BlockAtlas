import {item} from '../shared/items.js';

function chart(data, esc) {
  const {axes, classified, mod_count, excluded} = data;
  // The outer ring represents the next 10% above the largest share. Ratios
  // stay linear; a pack spread across six axes still has a legible shape.
  const extent = classified ? Math.ceil(Math.max(...axes.map(a=>a.percent))/10)*10 : 100;
  const point = (i,r) => {
    const angle = i*2*Math.PI/axes.length - Math.PI/2;
    return [r*Math.cos(angle), r*Math.sin(angle)].map(n=>Number(n.toFixed(2)));
  };
  const polygon = radius => axes.map((a,i)=>point(i,radius ?? 85*a.percent/extent).join(',')).join(' ');
  const grid = [0.25,0.5,0.75,1].map(r=>`<polygon points="${polygon(85*r)}"/>`).join('');
  const spokes = axes.map((axis,i)=>{
    const [x,y] = point(i,85);
    const [u,v] = point(i,85*axis.percent/extent);
    const [tx,ty] = point(i,104);
    const anchor = !tx?'middle':tx>0?'start':'end';
    const active = axis.percent>0;
    return `<g class="${active?'has-mods':''}">
      <title>${esc([axis.label,...axis.mods].join(' · '))}</title>
      <path d="M0 0 L${x} ${y}"/>
      ${active?`<path class="radar-value" d="M0 0 L${u} ${v}"/><rect x="${u-3}" y="${v-3}" width="6" height="6"/>`:''}
      <text x="${tx}" y="${ty+5}" text-anchor="${anchor}">${esc(axis.label)} <tspan>${axis.percent}%</tspan></text>
    </g>`;
  }).join('');
  const description = axes.map(a=>a.label+' '+a.percent+'%').join('，');
  return `<figure>
    <svg class="pack-radar-chart" viewBox="-182 -121 364 242" role="img" aria-label="${esc(description)}">
      <g class="radar-grid">${grid}</g>
      <polygon class="radar-fill" points="${polygon()}"/>
      ${spokes}
    </svg>
    <figcaption title="${esc(excluded.length?'未计入占比 · '+excluded.join('、'):'各类占比按 Mod 数计算')}">
      ${classified?`已分类 ${classified} / ${mod_count} · 外圈 ${extent}%`:mod_count?'暂无可分类的 Mod':'添加 Mod 后显示玩法占比'}
    </figcaption>
  </figure>`;
}

const radarViews = new WeakMap();

export async function renderPackRadar(host, actions) {
  const request = host.radarRequest = Symbol();
  const current = () => host.isConnected && host.radarRequest === request;
  host.setAttribute('aria-busy', 'true');
  let data;
  try {
    data = await actions.api('/pack/radar');
  } catch {
    if (!current()) return;
    radarViews.delete(host);
    host.innerHTML = '<p class="hint">暂时无法读取雷达图。<button class="ghost small" type="button">重试</button></p>';
    host.querySelector('button').onclick = actions.onReload;
    return;
  } finally {
    if (current()) host.removeAttribute('aria-busy');
  }
  if (!current()) return;
  // The version bar can finish before this request. Updating metadata or
  // switching between identical packs must not replace the focused controls.
  const layout = JSON.stringify([data.stats, data.axes, data.classified, data.excluded, data.mod_count, data.suggested]);
  const previous = radarViews.get(host);
  if (previous?.layout === layout && previous.refresh(request, data, actions)) return;
  radarViews.set(host, mountRadar(host, request, data, actions, layout));
}

function mountRadar(host, request, data, actions, layout) {
  const current = () => host.isConnected && host.radarRequest === request;
  const { esc } = actions;
  const {stats} = data;
  const expanded = host.querySelector('details')?.open ?? true;
  const pending = host.querySelector('input')?.value || '';
  host.innerHTML = `<details class="pack-radar" ${expanded?'open':''}>
    <summary>
      <strong>${item('feed',24)}整合包雷达图</strong>
      <div class="radar-stats">
        <span>推荐内存 <b>${stats.recommended_mb} MB</b></span>
        <span title="${esc(stats.missing.join('、'))}">缺失依赖 <b class="${stats.missing_deps?'warn':''}">${stats.missing_deps} 项</b></span>
        <button type="button" class="ghost" title="查看依赖与冲突图">声明冲突 <b class="${stats.conflict_pairs?'bad':''}">${stats.conflict_pairs} 组</b></button>
      </div>
    </summary>
    <div class="radar-body">
      ${chart(data,esc)}
      <form class="radar-tags">
        <div class="radar-tags-head"><strong>${item('tags',20)}整合包标签</strong><small aria-live="polite"></small></div>
        <div class="radar-choices"></div>
        <div class="radar-add">
          <input aria-label="自定义整合包标签" placeholder="自定义标签" maxlength="20" autocomplete="off">
          <button class="small ghost" type="submit">添加</button>
        </div>
      </form>
    </div>
  </details>`;
  const form = host.querySelector('form'), input = form.querySelector('input');
  host.querySelector('.radar-stats button').onclick=e=>{
    e.preventDefault();
    actions.onOpenConflicts();
  };
  const options = form.querySelector('.radar-choices');
  const count = form.querySelector('small');
  const choices = [...new Set([...data.suggested,...data.axes.map(a=>a.label),'水槽'])];
  input.value=pending;
  const buttons = new Map();
  let desired = data.pack_tags;
  let saving = false;
  function paint() {
    count.textContent=desired.length+' / 5';
    // Retain the DOM and focus of all unchanged choices. Only custom chips
    // are ever inserted or removed after the first render.
    for(const [tag, button] of buttons){
      if(choices.includes(tag)||desired.includes(tag))continue;
      if(document.activeElement===button)input.focus({preventScroll:true});
      button.remove();
      buttons.delete(tag);
    }
    for(const tag of new Set([...choices,...desired])){
      let button=buttons.get(tag);
      if(!button){
        button=document.createElement('button');
        button.type='button';
        button.className='ghost';
        button.dataset.packTag=tag;
        if(data.suggested.includes(tag)){
          const hint=document.createElement('small');
          hint.textContent='推荐';
          button.append(hint);
        }
        button.append(tag);
        options.append(button);
        buttons.set(tag,button);
      }
      const pressed=String(desired.includes(tag));
      if(button.getAttribute('aria-pressed')!==pressed)button.setAttribute('aria-pressed',pressed);
    }
  }
  async function flush(){
    // Coalesce fast toggles while serializing revisions. Never dim the form.
    if(saving)return;
    saving=true;
    form.setAttribute('aria-busy','true');
    try{
      while(current()&&desired!==data.pack_tags){
        const sent=desired;
        const reply=await actions.api('/pack/tags',{method:'PUT',body:{revision:data.revision,pack_tags:sent}});
        if(!current())return;
        Object.assign(data,reply);
        if(sent===desired){
          desired=data.pack_tags;
          paint();
        }
      }
      if(current())actions.onSaved?.();
    }catch(err){
      if(!current())return;
      desired=data.pack_tags;
      paint();
      actions.toast(err.message);
      if(err.message.includes('草稿已经变化'))await actions.onReload();
      else actions.onSaved?.();
    }finally{
      saving=false;
      form.removeAttribute('aria-busy');
    }
  }
  function update(tag, custom=false) {
    if(!current())return;
    if(!tag)return input.focus();
    if(custom&&desired.includes(tag)){input.value='';return input.focus()}
    const next=desired.includes(tag)?desired.filter(t=>t!==tag):[...desired,tag];
    if(next.length>5)return actions.toast('最多选择 5 个整合包标签');
    desired=next;
    if(custom){input.value='';input.focus({preventScroll:true})}
    paint();
    flush();
  }
  options.onclick=e=>{
    const button=e.target.closest('button');
    if(button)update(button.dataset.packTag);
  };
  form.onsubmit=e=>{
    e.preventDefault();
    update(input.value.trim().replace(/^#+/,'').trim(),true);
  };
  paint();
  return {
    layout,
    refresh(nextRequest, nextData, nextActions) {
      if (saving || !form.isConnected) return false;
      request = nextRequest;
      actions = nextActions;
      data = nextData;
      desired = data.pack_tags;
      paint();
      return true;
    },
  };
}
