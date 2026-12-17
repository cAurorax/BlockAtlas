import {item} from '../shared/items.js';

export function tagField(id,filter=false) {
  return `<div class="topic-field">
    <label for="${id}">标签 <small data-topic-count></small></label>
    <div class="topic-control">
      <div class="topic-list"></div>
      <div class="topic-entry">
        <input id="${id}" autocomplete="off" maxlength="104" placeholder="${filter?'添加筛选标签':'输入标签，回车添加'}">
        <button type="button" data-add-tag aria-label="添加标签">＋</button>
      </div>
      <input type="hidden" name="${filter?'tag':'tags'}">
    </div>
    <div class="topic-options"></div>
  </div>`;
}

export function mountTags(form,initial,posts,esc,toast) {
  const root=form.querySelector('.topic-field');
  const chips=root.querySelector('.topic-list'), options=root.querySelector('.topic-options');
  const input=root.querySelector('.topic-entry input'), store=root.querySelector('input[type=hidden]');
  let tags=[], choices=[];
  // Keep the draft adapter in sync, including a tag that is still being typed.
  const sync=()=>{store.value=[...tags,input.value.trim()].filter(Boolean).join(',')};
  function render(){
    sync();
    root.querySelector('[data-topic-count]').textContent=tags.length+'/5';
    chips.innerHTML=tags.map((tag,i)=>`<button type="button" data-remove-tag="${i}" aria-label="移除标签 ${esc(tag)}"># ${esc(tag)} <span aria-hidden="true">×</span></button>`).join('');
    options.innerHTML=tags.length===5?'':choices.map((tag,i)=>tags.includes(tag)?'':`<button data-suggest-tag="${i}" type="button"># ${esc(tag)}</button>`).join('');
  }
  function suggest(source){
    choices=[...new Set(source.flatMap(post=>post.tags||[]))].slice(0,6);
    render();
  }
  function set(values){
    tags=[...new Set(values)];
    input.value='';
    render();
  }
  function commit(){
    const additions=input.value.split(/[,，]/).map(t=>t.trim().replace(/^#+/,'').trim()).filter(Boolean);
    const next=[...new Set([...tags,...additions])];
    if(next.length>5 || additions.some(t=>[...t].length>20) || (!additions.length && input.value.trim())){
      input.focus();
      throw Error('最多 5 个标签，每个标签限 1 至 20 个字符');
    }
    set(next);
    return [...tags];
  }
  function add(){
    try {commit();input.focus()} catch(e){toast(e.message)}
  }
  root.querySelector('[data-add-tag]').onclick=add;
  chips.onclick=e=>{
    const button=e.target.closest('button');
    if(!button)return;
    tags.splice(Number(button.dataset.removeTag),1);
    render();
    input.focus();
  };
  options.onclick=e=>{
    const button=e.target.closest('button');
    if(!button)return;
    tags.push(choices[button.dataset.suggestTag]);
    render();
    input.focus();
  };
  input.onkeydown=e=>{
    if(e.isComposing||e.keyCode===229)return;
    if(['Enter',',','，'].includes(e.key)){e.preventDefault();add()}
    if(!input.value&&e.key==='Backspace'){tags.pop();render()}
  };
  input.oninput=sync;
  input.onblur=e=>{
    if(!input.value.trim() || root.contains(e.relatedTarget))return;
    try {commit()} catch { /* Submit reports invalid tags without blocking other fields. */ }
  };
  store.oninput=()=>set(store.value.split(',').filter(Boolean));
  suggest(posts);
  set(initial);
  return {commit,set,suggest};
}

const pad=n=>String(n).padStart(2,'0');
const stamp=d=>`${d.getUTCFullYear()}-${pad(d.getUTCMonth()+1)}-${pad(d.getUTCDate())}`;
const today=()=>new Date(stamp(new Date(Date.now()+8*3600000))+'T00:00:00Z');

export function filterBar(filters,esc){
  return `<form id="filter" class="post-filter">
    <div class="post-search">
      <input type="search" name="q" aria-label="搜索标题或正文" placeholder="搜索标题或正文" value="${esc(filters.q)}">
      <button type="submit">筛选</button>
      <button type="button" id="reset-filter" class="ghost">重置</button>
    </div>
    ${tagField('filter-tags',true)}
    <div class="range-title">${item('day',18)} 发布日期 <small>含起止日</small></div>
    <div class="range-tools">
      <div class="range-dates">
        <input type="hidden" name="start" value="${esc(filters.start)}">
        <input type="hidden" name="end" value="${esc(filters.end)}">
        <button type="button" data-picker="start" aria-controls="post-calendar"></button>
        <span>至</span>
        <button type="button" data-picker="end" aria-controls="post-calendar"></button>
      </div>
      <div class="range-presets">
        ${[[0,'不限'],[1,'今天'],[7,'近 7 天'],[30,'近 30 天']].map(([n,label])=>`<button type="button" data-range="${n}">${label}</button>`).join('')}
      </div>
    </div>
    <div id="post-calendar" hidden></div>
  </form>`;
}

// A date is a Beijing calendar day, independent of the browser's timezone.
function datePicker(form){
  const {start,end}=form.elements;
  const panel=form.querySelector('#post-calendar');
  let active,month;
  const button=key=>form.querySelector(`[data-picker="${key}"]`);
  function preset(days){
    const date=today(),to=stamp(date);
    date.setUTCDate(date.getUTCDate()-days+1);
    return days?[stamp(date),to]:['',''];
  }
  function update(){
    for(const field of [start,end]){
      const b=button(field.name);
      const title=field===start?'开始日期':'结束日期';
      b.textContent=field.value||title;
      b.setAttribute('aria-label',title+(field.value?' '+field.value:''));
      b.setAttribute('aria-expanded',String(active===field));
      b.classList.toggle('has-date',!!field.value);
    }
    form.querySelectorAll('[data-range]').forEach(b=>{
      const [a,z]=preset(Number(b.dataset.range));
      b.setAttribute('aria-pressed',String(a===start.value&&z===end.value));
    });
  }
  function close(){
    active=null;
    panel.hidden=true;
    update();
  }
  function reset(days=0){
    [start.value,end.value]=preset(days);
    close();
  }
  function draw(){
    const y=month.getUTCFullYear(),m=month.getUTCMonth(),now=today();
    const first=(month.getUTCDay()+6)%7, days=new Date(Date.UTC(y,m+1,0)).getUTCDate();
    const years=Array.from({length:Math.max(now.getUTCFullYear(),y)-Math.min(2009,y)+1},(_,i)=>Math.max(now.getUTCFullYear(),y)-i);
    const labels=['一','二','三','四','五','六','日'];
    const cells=Array.from({length:days},(_,i)=>{
      const day=stamp(new Date(Date.UTC(y,m,i+1)));
      const edge=day===start.value||day===end.value;
      const between=start.value && end.value && day>start.value && day<end.value;
      return `<button type="button" data-day="${day}" aria-label="${day}" aria-pressed="${edge}"
        ${day===stamp(now)?'aria-current="date"':''} ${between?'class="in-range"':''}
        ${active===end&&start.value&&day<start.value?'disabled':''}>${i+1}</button>`;
    });
    panel.innerHTML=`<div class="calendar-heading">
      <button type="button" data-step="-1" aria-label="上月" ${y===1900&&m===0?'disabled':''}>‹</button>
      <select aria-label="年" data-year>${years.map(year=>`<option value="${year}" ${year===y?'selected':''}>${year}年</option>`).join('')}</select>
      <select aria-label="月" data-month>${Array.from({length:12},(_,i)=>`<option value="${i}" ${i===m?'selected':''}>${i+1}月</option>`).join('')}</select>
      <button type="button" data-step="1" aria-label="下月" ${y===9998&&m===11?'disabled':''}>›</button>
    </div>
    <div class="calendar-days">${labels.map(l=>`<span>${l}</span>`).join('')}${'<span></span>'.repeat(first)}${cells.join('')}</div>
    <div class="calendar-actions">
      <button type="button" data-clear>清除${active===start?'开始':'结束'}日期</button>
      <button type="button" data-close-picker>完成</button>
    </div>`;
    panel.hidden=false;
    update();
  }
  function open(field,anchor){
    active=field;
    month=new Date(anchor||field.value||start.value||end.value||today());
    month.setUTCDate(1);
    draw();
  }
  for(const field of [start,end]){
    button(field.name).onclick=()=>active===field?close():open(field);
  }
  form.querySelectorAll('[data-range]').forEach(b=>b.onclick=()=>reset(Number(b.dataset.range)));
  panel.onchange=e=>{
    if(e.target.hasAttribute('data-year'))month.setUTCFullYear(Number(e.target.value));
    else month.setUTCMonth(Number(e.target.value));
    draw();
  };
  panel.onclick=e=>{
    const b=e.target.closest('button');
    if(!b)return;
    if(b.dataset.step){
      month.setUTCMonth(month.getUTCMonth()+Number(b.dataset.step));
      draw();
      panel.querySelector(`[data-step="${b.dataset.step}"]`).focus({preventScroll:true});
    }else if(b.dataset.day){
      active.value=b.dataset.day;
      if(active===start){
        if(end.value<start.value)end.value='';
        open(end,start.value);
        button('end').focus({preventScroll:true});
      }else{
        close();
        button('end').focus({preventScroll:true});
      }
    }else{
      if(b.hasAttribute('data-clear'))active.value='';
      button(active.name).focus({preventScroll:true});
      close();
    }
  };
  form.addEventListener('keydown',e=>{
    if(e.key==='Escape'&&active){button(active.name).focus();close()}
  });
  close();
  return {reset,close};
}

export function bindPostFilter(form,filters,posts,esc,toast,onApply){
  const picker=datePicker(form);
  const topics=mountTags(form,filters.tag||[],posts,esc,toast);
  form.onsubmit=e=>{
    e.preventDefault();
    let tag;
    try {tag=topics.commit()} catch(error){toast(error.message);return}
    picker.close();
    const {q,start,end}=form.elements;
    onApply({q:q.value.trim(),start:start.value,end:end.value,...(tag.length?{tag}:{})});
  };
  form.querySelector('#reset-filter').onclick=()=>{
    form.elements.q.value='';
    topics.set([]);
    picker.reset();
    onApply({},true);
  };
  return topics;
}
