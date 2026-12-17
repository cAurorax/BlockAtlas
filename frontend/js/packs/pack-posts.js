import {item} from '../shared/items.js';

const esc = (v) => String(v ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

const versionLabel = v => v.version_name || 'v'+(v.revision ?? v.rev);

export function packCard(post, compact = false) {
  if (!post.pack) return '';
  const {count,shader_count:shaders=0,id}=post.pack;
  const label=`${count} Mod${shaders?' · '+shaders+' 光影':''}`;
  if (compact) {
    return `<button type="button" class="post-pack-pill" data-pack-details="${post.id}/${id}">${item('bench',18)}整包 ${esc(versionLabel(post.pack))} · ${label} ↗</button>`;
  }
  return `<div class="pack-release"><div><small>整合包 ${esc(versionLabel(post.pack))}</small><strong>${label}</strong></div><button type="button" class="small ghost" data-pack-details="${post.id}/${id}">查看整包与实测 →</button></div>`;
}

export function packEditor(post) {
  return `<label class="pack-attach"><input type="checkbox" name="attach_pack"><span><b>${post?.pack?'把当前草稿发布为新版本':'附上我的整合包'}</b><small>${post?.pack?'原版本和实测记录会保留。':'其他玩家可以将这一版添加到方案。'}</small></span></label>`;
}

async function api(path, method='GET',body,signal) {
  const r=await fetch('/api'+path,{method,signal,credentials:'same-origin',headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined});
  const j=await r.json();if(!r.ok)throw Error(typeof j.detail==='string'?j.detail:'操作未完成，请检查输入后重试');return j;
}

async function evidenceOptions(){
  const choices=[];let page=1,total=Infinity;
  while((page-1)*50<total){const r=await api('/posts?scope=mine&page_size=50&page='+page++);
    total=r.total;choices.push(...r.items.filter(x=>x.visibility==='public'&&!x.hidden&&x.media?.length));}
  return choices;
}

function renderTree(container,tree) {
  const box=container.querySelector('.pack-branches');
  const selected=tree.current_id;
  container.querySelector('summary small').textContent=tree.nodes.length+' 个版本';
  // The same tree is returned for every visible node. Preserve the buttons and
  // their keyboard focus, including when a new version is appended elsewhere.
  const prior=new Map(Array.from(box.children,row=>[+row.querySelector('[data-node]').dataset.node,row]));
  const offset=box.scrollTop;
  tree.nodes.forEach((n,i)=>{
    let row=prior.get(n.id);
    if(!row){
      row=document.createElement('div');
      row.className='pack-branch';
      row.innerHTML=`<i aria-hidden="true"></i>
        <button type="button" class="ghost" data-node><span><b></b><small></small></span></button>
        <button type="button" class="small ghost" data-compare aria-pressed="false">对比</button>`;
    }
    if(box.children[i]!==row)box.insertBefore(row,box.children[i]||null);
    row.style.setProperty('--depth',Math.min(n.depth,7));
    row.querySelector('i').hidden=!n.depth;
    const node=row.querySelector('[data-node]'),compare=row.querySelector('[data-compare]');
    node.dataset.node=n.id;
    node.dataset.post=n.pid;
    node.querySelector('b').textContent=node.title=n.title;
    node.querySelector('small').textContent=n.author+' · '+versionLabel(n);
    compare.dataset.compare=n.id;
    compare.disabled=n.id===selected;
    compare.textContent=compare.disabled?'当前':'对比';
    compare.setAttribute('aria-pressed','false');
    if(compare.disabled)node.setAttribute('aria-current','true');
    else node.removeAttribute('aria-current');
  });
  const ids=new Set(tree.nodes.map(n=>n.id));
  for(const [id,row] of prior)if(!ids.has(id))row.remove();
  if(prior.size)box.scrollTop=offset;
  else {
    const active=box.querySelector('[aria-current]');
    if(active&&box.scrollHeight>box.clientHeight)
      box.scrollTop=active.getBoundingClientRect().top-box.getBoundingClientRect().top-box.clientHeight/2;
  }
}

function comparison(diff){
  const lines=[`${diff.a.title} ${versionLabel(diff.a)} → ${diff.b.title} ${versionLabel(diff.b)}`];
  if(diff.only_b.length)lines.push('新增　'+diff.only_b.map(m=>m.title).join('、'));
  if(diff.only_a.length)lines.push('移除　'+diff.only_a.map(m=>m.title).join('、'));
  for(const m of diff.version_diffs)lines.push(m.title+'　'+m.version_a+' → '+m.version_b);
  if(diff.shaders_b.length)lines.push('新增光影　'+diff.shaders_b.map(m=>m.title+' '+m.version).join('、'));
  if(diff.shaders_a.length)lines.push('移除光影　'+diff.shaders_a.map(m=>m.title+' '+m.version).join('、'));
  if(lines.length===1)lines.push('两个版本的组件相同。');
  return lines.join('\n');
}

function reports(v){
  const total=Object.values(v.totals).reduce((a,b)=>a+b,0);
  return `<h3>${esc(versionLabel(v))} 实测墙</h3><p>${v.totals['成功']||0} 成功 / ${total} 人实测 · 异常 ${v.totals['异常']||0} · 未启动 ${v.totals['未启动']||0}</p>
    ${v.trials.map(t=>`<article class="pack-trial"><b>${esc(t.nickname)} · ${esc(t.outcome)}</b><p>${esc(t.note)}</p>${(t.evidence?.media||[]).map(m=>m.kind==='video'?`<video controls preload="metadata" src="${esc(m.url)}"></video>`:`<img loading="lazy" src="${esc(m.url)}" alt="实测截图">`).join('')}</article>`).join('')}`;
}

function release(v,canPublish){
  const component=(m,icon)=>`<div>${item(icon,17)}<strong>${esc(m.title)}${icon==='mod'&&v.locks.includes(m.slug)?item('lock',14):''}</strong><small>${esc(m.version)}</small></div>`;
  return `<div class="pack-meta"><b>Java 1.20.1 / Fabric</b><span data-version>${esc(versionLabel(v))}</span></div>
    ${v.pack_tags.length?`<div class="pack-topics">${v.pack_tags.map(t=>`<span># ${esc(t)}</span>`).join('')}</div>` : ''}
    <h3>组件清单 · ${v.mods.length+v.shaders.length}</h3>
    <div class="pack-pins" tabindex="0" aria-label="组件清单">${v.mods.map(m=>component(m,'mod')).join('')}${v.shaders.map(m=>component(m,'shaders')).join('')}</div>
    <div class="pack-buttons">
      <button type="button" data-copy-preset ${v.saved?'disabled':''}>${item('draft',18)}${v.saved?'已添加到方案':'添加到方案'}</button>
      <button type="button" class="ghost" data-fork-project aria-expanded="false">${item('bench',18)}创建项目</button>
      ${canPublish?'<button type="button" class="ghost" data-update-pack>发布更新</button>':''}
    </div>
    <p data-pack-message role="status">${v.saved?'已存为「'+esc(v.saved)+'」':''}</p>
    <form data-project-form hidden>
      <label>项目名称<input name="projectName" required maxlength="40" autocomplete="off"></label>
      <small>从 ${esc(versionLabel(v))} 创建独立项目，保留当前草稿。</small>
      <p role="alert" hidden></p>
      <div class="pack-buttons">
        <button>创建并打开</button>
        <button type="button" class="ghost" data-cancel-project>取消</button>
      </div>
    </form>
    <div data-reports>${reports(v)}</div>
    <form data-trial><label>记录我在这版的实测</label><select name="outcome"><option>成功</option><option>异常</option><option>未启动</option></select><textarea required maxlength="500" rows="2" name="note" placeholder="运行环境、测试步骤与现象"></textarea>
    <label>附上自己的公开媒体帖（可选）</label><select name="evidence"><option value="">仅文字</option></select>
    <button>保存本版实测</button><small role="alert"></small></form>`;
}

function bindFork(dialog,pid,vid,name){
  const trigger=dialog.querySelector('[data-fork-project]');
  const form=dialog.querySelector('[data-project-form]');
  const input=form.elements.projectName;
  const error=form.querySelector('[role=alert]');
  input.value=Array.from(name.trim()).slice(0,40).join('');
  input.oninput=()=>{error.hidden=true};
  function toggle(){
    form.hidden=!form.hidden;
    trigger.setAttribute('aria-expanded',String(!form.hidden));
    if(form.hidden)trigger.focus({preventScroll:true});
    else {
      form.scrollIntoView({block:'nearest'});
      input.focus({preventScroll:true});
      input.select();
    }
  }
  trigger.onclick=toggle;
  form.querySelector('[data-cancel-project]').onclick=toggle;
  form.onsubmit=async e=>{
    e.preventDefault();
    if(!input.value.trim()){
      error.textContent='请输入项目名称';
      error.hidden=false;
      input.focus();
      return;
    }
    dialog.querySelector('.pack-body').inert=true;
    error.hidden=true;
    try{
      const project=await api('/pack/projects/fork','POST',{post_id:pid,version_id:vid,name:input.value.trim()});
      if(!dialog.open)return;
      const bench=document.querySelector('#rail-nav [data-view=bench]');
      if(bench){
        dialog.close();
        bench.click();
      }else{
        toggle();
        dialog.querySelector('[data-pack-message]').textContent='已创建「'+project.name+'」，可在工作台查看。';
      }
    }catch(err){
      error.textContent=err.message;
      error.hidden=false;
    }finally{dialog.querySelector('.pack-body').inert=false}
  };
}

function bindRelease(dialog,pid,vid,path,v,edit,evidence,notes){
  const form=dialog.querySelector('[data-trial]'),status=dialog.querySelector('[data-pack-message]');
  const draft=notes.get(vid);
  if(draft){
    form.elements.note.value=draft.note;
    form.elements.outcome.value=draft.outcome;
  }
  evidence.then(mine=>{
    if(!form.isConnected)return;
    const options=form.elements.evidence;
    mine.forEach(p=>options.add(new Option('#'+p.id+' '+((p.title||p.content).slice(0,50)||'媒体帖'),p.id)));
    options.value=draft?.evidence||'';
  });
  bindFork(dialog,pid,vid,v.title);
  if(edit)dialog.querySelector('[data-update-pack]').onclick=()=>{
    dialog.close();
    edit.click();
    const box=document.querySelector('#post-form [name=attach_pack]');
    if(box)box.checked=true;
  };
  dialog.querySelector('[data-copy-preset]').onclick=async e=>{
    const btn=e.currentTarget;
    btn.disabled=true;
    try{
      const copy=await api(path+'/preset','POST');
      btn.innerHTML=item('draft',18)+'已添加到方案';
      status.textContent='已存为「'+copy.name+'」，可在工作台载入。';
    }catch(err){btn.disabled=false;status.textContent=err.message}
  };
  form.onsubmit=async e=>{
    e.preventDefault();
    const btn=form.querySelector('button'),data=new FormData(form);
    btn.disabled=true;
    form.querySelector('[role=alert]').textContent='';
    try{
      await api(path+'/trials','POST',{outcome:data.get('outcome'),note:data.get('note'),evidence_post_id:Number(data.get('evidence'))||null});
      notes.delete(vid);
      if(!form.isConnected)return;
      form.reset();
      const updated=await api(path);
      if(form.isConnected)dialog.querySelector('[data-reports]').innerHTML=reports(updated);
    }catch(err){form.querySelector('[role=alert]').textContent=err.message}
    finally{btn.disabled=false}
  };
}

function openRelease(postId,versionId){
  const dialog=document.createElement('dialog'),notes=new Map();
  dialog.className='pack-sheet';
  dialog.setAttribute('aria-label','整合包版本');
  dialog.innerHTML=`<div class="modal-head">
      <div><small role="status">正在读取固定版本…</small><h2>整包档案</h2></div>
      <button type="button" data-close aria-label="关闭">×</button>
    </div>
    <div class="pack-body">
      <details class="pack-tree" open>
        <summary>${item('link',17)}整合包树 <small></small></summary>
        <div class="pack-branches" tabindex="0" aria-label="整合包来源及分支"></div>
      </details>
      <section class="pack-panel" aria-label="版本详情">
        <p data-version-diff role="status" hidden></p>
        <div data-release></div>
      </section>
    </div>`;
  const tree=dialog.querySelector('.pack-tree'),panel=dialog.querySelector('.pack-panel');
  const status=dialog.querySelector('.modal-head small'),summary=dialog.querySelector('[data-version-diff]');
  const title=dialog.querySelector('h2');
  const evidence=evidenceOptions().catch(()=>[]);
  let current,pending,load,compare;
  dialog.onclose=()=>{
    load?.abort();
    compare?.abort();
    dialog.remove();
  };
  dialog.querySelector('[data-close]').onclick=()=>dialog.close();
  document.body.appendChild(dialog);
  dialog.showModal();

  async function show(pid,vid){
    // Keep the current details and navigation in place until both responses
    // are ready. A late response must never replace a more recent selection.
    if(vid===pending)return;
    load?.abort();
    if(vid===current){
      status.textContent='整合包版本';
      return;
    }
    pending=vid;
    const controller=load=new AbortController();
    const path='/posts/'+pid+'/packs/'+vid;
    const read=url=>api(url,'GET',null,controller.signal);
    panel.inert=true;
    panel.setAttribute('aria-busy','true');
    const delay=current&&setTimeout(()=>{status.textContent='正在切换版本…'},220);
    try{
      const [v,graph]=await Promise.all([read(path),read(path+'/tree')]);
      if(!dialog.open||controller.signal.aborted)return;
      const edit=v.can_update&&document.querySelector(`[data-edit="${pid}"]`);
      const offset=panel.scrollTop;
      if(current)notes.set(current,Object.fromEntries(new FormData(panel.querySelector('[data-trial]'))));
      current=vid;
      title.textContent=title.title=v.title;
      compare?.abort();
      summary.hidden=true;
      renderTree(tree,graph);
      panel.querySelector('[data-release]').innerHTML=release(v,!!edit);
      bindRelease(dialog,pid,vid,path,v,edit,evidence,notes);
      panel.scrollTop=offset;
      status.textContent='整合包版本';
    }catch(err){
      if(!controller.signal.aborted)status.textContent=err.message;
    }finally{
      clearTimeout(delay);
      if(load===controller){
        pending=null;
        panel.inert=false;
        panel.removeAttribute('aria-busy');
      }
    }
  }

  tree.onclick=async e=>{
    const node=e.target.closest('[data-node]');
    if(node)return show(+node.dataset.post,+node.dataset.node);
    const button=e.target.closest('[data-compare]');
    if(!button||panel.inert)return;
    compare?.abort();
    const controller=compare=new AbortController();
    const already=button.getAttribute('aria-pressed')==='true';
    tree.querySelectorAll('[data-compare]').forEach(b=>b.setAttribute('aria-pressed','false'));
    summary.hidden=already;
    if(already)return;
    button.setAttribute('aria-pressed','true');
    summary.textContent='正在对比…';
    panel.scrollTop=0;
    try{
      const diff=await api('/packs/compare?a='+button.dataset.compare+'&b='+current,'GET',null,controller.signal);
      if(!controller.signal.aborted)summary.textContent=comparison(diff);
    }catch(err){if(!controller.signal.aborted)summary.textContent=err.message}
  };
  show(postId,versionId);
}

document.addEventListener('click',e=>{
  const b=e.target.closest('[data-pack-details]');
  if(b)openRelease(...b.dataset.packDetails.split('/').map(Number));
});
