import {item} from '../shared/items.js';

const endpoint = '/pack/projects';
const kinds = {mod: 'Mod', shader: '光影', tag: '标签', lock: '锁定'};
const colors = ['green-bright','ore-diamond','ore-amethyst','ore-gold','ore-redstone'];

function diffList(changes, esc) {
  if (!changes.length) return '<p class="pp-tip">组件、锁定状态和标签相同</p>';
  return `<ul class="pp-diff" tabindex="0">${changes.map(d=>{
    const op = d.kind==='lock'?(d.after?'锁定':'解锁'):!d.before?'新增':!d.after?'移除':'修改';
    return `<li><span data-change="${op}">${op}</span>
      <div><strong>${esc(d.title)}</strong> <small>${kinds[d.kind]}</small>
      ${d.kind==='tag'||d.kind==='lock'?'':`<div>${esc(d.before)}${d.before && d.after?' → ':''}${esc(d.after)}</div>`}</div></li>`;
  }).join('')}</ul>`;
}

const versionLabel = c => c.version_name || 'v'+c.rev;

// One lane per branch, in order of creation. The first edge continues the
// branch (or forks from its base), the second connects the merged branch.
function historyGraph({branches, commits, branch}, esc) {
  const lanes = new Map(branches.map(({id}, i)=>[id,i]));
  const row = 66;
  const spacing = Math.max(13,Math.min(24, 104 / branches.length));
  const width = Math.ceil(36 + (branches.length-1)*spacing);
  const layout = new Map(commits.map((c,i)=>{
    const lane = lanes.get(c.branch_id);
    return [c.id, {x:Math.round(18+lane*spacing), y:row*i+row/2, color:`var(--${colors[lane % colors.length]})`}];
  }));
  const edges = [], nodes = [];
  const buttons = commits.map(c=>{
    const {x,y,color} = layout.get(c.id);
    c.parents.forEach((id,i)=>{
      const p = layout.get(id);
      if (!p) return;
      const path = x === p.x ? `V${p.y}` : i === 0
        ? `V${p.y-24} L${p.x} ${p.y}`
        : `L${p.x} ${y+24} V${p.y}`;
      edges.push(`<path stroke="${i?p.color:color}" d="M${x} ${y} ${path}"/>`);
    });
    nodes.push(`<rect x="${x-5}" y="${y-5}" width="10" height="10" fill="${color}"/>`);
    return `<button type="button" data-commit-id="${c.id}" title="${esc(c.message)}">
      <span><b style="color:${color}">${esc(versionLabel(c))}</b><span>${esc(c.branch)}</span>
      ${c.id===branch.head?'<em>当前</em>':''}${c.releases?.length?'<small>已发布</small>':''}</span>
      <span>${esc(c.message)}</span>
    </button>`;
  });
  return `<div class="pp-graph" role="group" aria-label="选择版本">
    <div style="--lane-width:${width}px;--row-height:${row}px">
      <svg aria-hidden="true" width="${width}" height="${commits.length*row}" fill="none" stroke-width="2.5">
        ${edges.join('')}<g stroke="var(--well)">${nodes.join('')}</g>
      </svg>${buttons.join('')}
    </div>
  </div>`;
}

function actions(label,extra='') {
  return `<div class="pp-footer">${extra}
    <button type="button" class="ghost" data-cancel>取消</button>
    <button type="submit">${label}</button>
  </div>`;
}

function toolbar(state, esc) {
  const {projects,project,branch,branches} = state;
  const options = (items,current) => items.map(p=>`<option value="${p.id}" ${p.id===current?'selected':''}>${esc(p.name)}${p.id!==current&&p.dirty?' · 未提交':''}</option>`).join('');
  const button = (action,title,glyph='',primary=false) =>
    `<button class="small ${primary?'':'ghost'}" type="button" data-project-action="${action}">${glyph?item(glyph,17):''}${title}</button>`;
  return `<fieldset class="pp-bar" aria-label="整合包项目">
    <div class="pp-switches">
      <label>${item('book',22)}项目
        <select aria-label="切换项目" data-project-switch title="${esc(project?.name||'独立草稿')}">
          <option value="0">独立草稿</option>${options(projects,project?.id)}
        </select>
      </label>
      ${button('create','新建项目','',!project)}
      ${project?`<label>分支
        <select aria-label="切换分支" data-branch-switch title="${esc(branch.name)}">${options(branches,branch.id)}</select>
      </label>
      <span class="pp-status">
        <input name="version_name" aria-label="版本名" maxlength="24" autocomplete="off" spellcheck="false">
        <span role="status"></span>
      </span>`:''}
    </div>
    ${project?`<div class="pp-tools">
      ${button('tree','版本树','link')}${button('branch','创建分支')}${button('merge','合并分支')}
      ${button('publish','发布到广场') }${button('commit','提交版本','draft',true)}
    </div>`:'<small>创建项目后可提交版本、管理分支</small>'}
  </fieldset>`;
}

export async function renderProjects(host,{api,toast,esc,openModal,modal,onReload,publish,askMerge}) {
  if (!host) return;
  const request = host.projectsRequest = Symbol();
  const current = () => host.isConnected && host.projectsRequest === request;
  host.refreshProjects = () => renderProjects(host,{api,toast,esc,openModal,modal,onReload,publish,askMerge});
  let state;
  try {
    state = await api(endpoint);
  } catch (err) {
    if (!current()) return;
    host.innerHTML = `<div class="pp-bar"><small>${esc(err.message)}</small><button class="ghost small">重试</button></div>`;
    host.querySelector('button').onclick = host.refreshProjects;
    return;
  }
  if (!current()) return;
  const {project, branch, branches, commits, dirty, presets} = state;
  const byId = id => commits.find(c=>c.id===Number(id));
  const head = byId(branch?.head);
  const post = (op,data) => api(endpoint+'/'+op,{method:'POST',body:{revision:state.revision,...data}});
  const versions = (selected,exclude) => commits.filter(c=>c.id!==exclude).map(c=>
    `<option value="${c.id}" ${c.id===selected?'selected':''}>${esc(versionLabel(c))} · ${esc(c.branch)} · ${esc(c.message)}</option>`).join('');
  const summary = c => `<span>${c.mod_count} Mod · ${c.shader_count} 光影包</span>`;
  const chooseVersion = c => `<label>选择版本<select name="commit_id">${versions(c.id)}</select></label>`;

  const html = toolbar(state,esc);
  if (host.projectMarkup !== html || !host.querySelector('fieldset')) host.innerHTML=html;
  host.projectMarkup=html;
  const version = host.querySelector('.pp-status input');
  let saving;
  if (version) {
    const status = host.querySelector('.pp-status [role="status"]');
    const normal = () => {
      status.textContent = dirty ? state.changes.length+' 项未提交' : '已提交';
      status.classList.toggle('pp-warn', dirty);
    };
    const syncInput = () => {
      version.value = head.version_name || '';
      version.placeholder = 'v'+head.rev;
      version.title = versionLabel(head)+' · 回车或移开焦点保存，清空恢复自动编号';
      version.dataset.commit = head.id;
    };
    if (document.activeElement !== version || version.dataset.commit !== String(head.id)) syncInput();
    normal();
    version.onkeydown = e => {
      if (e.isComposing || !['Enter','Escape'].includes(e.key)) return;
      e.preventDefault();
      e.stopPropagation();
      if (e.key === 'Escape') syncInput();
      version.blur();
    };
    version.onblur = () => {
      const name = version.value.trim();
      if (saving || name === (head.version_name || '')) return syncInput();
      version.readOnly = true;
      status.textContent = '保存中…';
      saving = post('rename', {version_name:name}).then(next => {
        state.revision = next.revision;
        head.version_name = name;
        return true;
      }).catch(async err => {
        toast(err.message);
        if (current() && /刷新|已变更|已变化/.test(err.message)) await host.refreshProjects();
        return false;
      }).finally(() => {
        saving = null;
        version.readOnly = false;
        if (current()) { syncInput(); normal(); }
      });
    };
  }
  const bar = host.querySelector('fieldset');
  const refresh = async (op,body,notice,form) => {
    if (bar.inert) return;
    bar.inert = true;
    if (form) form.inert = true;
    try {
      await post(op,body);
      if (!host.isConnected) return;
      if (form?.isConnected && modal.open) modal.close();
      toast(notice);
      await onReload();
    } catch (err) {
      if (!host.isConnected) return;
      toast(err.message);
      if (!form || /刷新|已变更|已变化/.test(err.message)) await onReload();
    } finally {
      bar.inert=false;
      if (form) form.inert=false;
    }
  };

  function dialog(title,body,submit,glyph='book') {
    openModal(title,`<form class="pp-form">${body}</form>`,glyph);
    const form = modal.querySelector('.pp-form');
    form.querySelector('[data-cancel]').onclick = () => modal.close();
    form.onsubmit=e=>{
      e.preventDefault();
      if (form.inert || form.querySelector('[type=submit]').disabled) return;
      const data = Object.fromEntries(new FormData(form));
      for (const key of ['name','message']) if (key in data) {
        data[key]=data[key].trim();
        if (!data[key]) return form.elements[key].focus();
      }
      submit(data,form);
    };
    form.querySelector('input,textarea,select')?.focus({preventScroll:true});
    return form;
  }

  const versionField = (value='', rev=(commits[0]?.rev||0)+1) =>
    `<label>版本名<input name="version_name" maxlength="24" value="${esc(value)}" placeholder="留空使用 v${rev}" autocomplete="off"></label>`;

  function create() {
    dialog('新建整合包项目',`
      <label>项目名称<input name="name" maxlength="40" required placeholder="例如，方块世界" autocomplete="off"></label>
      ${versionField('',1)}
      <label>初始内容<select name="source">
        <option value="draft">当前草稿</option><option value="empty">空白项目</option>
        ${presets.length?`<optgroup label="已存方案">${presets.map(p=>`<option value="${p.id}">${esc(p.name)}</option>`).join('')}</optgroup>`:''}
      </select></label>
      <p class="pp-tip">创建后进入主分支，未填写版本名时使用 v1。原草稿会保留。</p>
      ${actions('创建项目')}`,({name,source,version_name},form)=>{
      const from = Number(source) ? {preset_id:Number(source)} : {from_draft:source==='draft'};
      refresh('create',{name,version_name,...from},'已创建「'+name+'」',form);
    });
  }

  function commit() {
    if (!dirty) return toast('与已提交的 '+versionLabel(head)+' 相同，修改草稿后再提交');
    dialog('提交版本',`
      <p class="pp-heading">${esc(project.name)} · ${esc(branch.name)} · 基于 ${esc(versionLabel(head))}</p>
      ${versionField()}
      <label>更新说明<textarea name="message" maxlength="200" rows="2" placeholder="这次修改了什么？" required></textarea></label>
      <strong>草稿变更 · ${state.changes.length}</strong>
      ${diffList(state.changes,esc)}${actions('提交版本')}`,({message,version_name},form)=>
      refresh('commit',{message,version_name},'已提交到「'+branch.name+'」',form),'draft');
  }

  function fork(c=head) {
    dialog('创建分支',`
      <label>分支名称<input name="name" maxlength="40" required placeholder="例如，科技路线" autocomplete="off"></label>
      ${chooseVersion(c)}
      <p class="pp-tip">创建后切换到新分支。${dirty?'未提交的修改会留在原分支。':''}</p>
      ${actions('创建并切换')}`,({name,commit_id},form)=>
      refresh('branch',{name,commit_id:Number(commit_id)},'已切换到「'+name+'」',form),'link');
  }

  function restore(c) {
    dialog('还原到当前草稿',`
      <strong>${esc(versionLabel(c))} · ${esc(c.message)}</strong>
      <p class="pp-tip">将「${esc(branch.name)}」的草稿替换为 ${esc(versionLabel(c))}，可撤销。分支仍停留在 ${esc(versionLabel(head))}。${dirty?'未提交的修改会被替换。':''}</p>
      ${actions('还原到草稿')}`,(_,form)=>refresh('restore',{commit_id:c.id},'已载入 '+versionLabel(c)+'，可在草稿中撤销',form),'backup');
  }

  function release(c=head) {
    const form = dialog('发布到广场',`
      ${chooseVersion(c)}<div class="pp-release"></div>
      ${dirty?'<p class="pp-tip pp-warn">未提交的修改不会随此版本发布。</p>':''}
      ${actions('编辑动态')}`,({commit_id})=>{
      const choice=byId(commit_id);
      const releases=commits.filter(v=>v.branch_id===choice.branch_id).flatMap(v=>v.releases||[]);
      publish({...choice,project_id:project.id,project:project.name,releases});
    },'feed');
    const input = form.elements.commit_id;
    input.onchange=()=>{
      const choice = byId(input.value);
      form.querySelector('.pp-release').innerHTML=`<strong>${esc(versionLabel(choice))} · ${esc(choice.message)}</strong>${summary(choice)}`;
    };
    input.onchange();
  }

  function tree() {
    openModal('版本树',`<section class="pp-history">
      <header><strong>${esc(project.name)}</strong><span>${branches.length} 个分支 · ${commits.length} 次提交</span></header>
      <div class="pp-history-body">
        ${historyGraph(state,esc)}
        <div class="pp-selection">
          <div class="pp-description"></div>
          <div class="pp-compare"><label>比较起点<select name="before"></select></label>
            <div class="pp-changes" role="status"></div>
          </div>
          <div class="pp-history-actions">
            <button type="button" class="small ghost" data-project-action="restore">还原到草稿</button>
            <button type="button" class="small ghost" data-project-action="publish">发布到广场</button>
            <button type="button" class="small" data-project-action="branch">从此版本创建分支</button>
          </div>
        </div>
      </div></section>`,'link');

    const history = modal.querySelector('.pp-history');
    const graph = history.querySelector('.pp-graph');
    const before = history.querySelector('select');
    const status = history.querySelector('.pp-changes');
    let selected, sequence=0;
    async function compare() {
      const ticket = ++sequence;
      status.setAttribute('aria-busy','true');
      try {
        const data = await post('diff',{before:Number(before.value),after:selected.id});
        if (history.isConnected && ticket===sequence) status.innerHTML=diffList(data.changes,esc);
      } catch (err) {
        if (ticket===sequence) status.textContent=err.message;
      } finally {
        if (ticket===sequence) status.removeAttribute('aria-busy');
      }
    }
    function select(c) {
      if (!c || c===selected) return;
      selected=c;
      graph.querySelector('[aria-pressed=true]')?.setAttribute('aria-pressed','false');
      graph.querySelector(`[data-commit-id="${c.id}"]`).setAttribute('aria-pressed','true');
      const branchHeads = branches.filter(b=>b.head===c.id).map(b=>b.name);
      history.querySelector('.pp-description').innerHTML=`
        <div><b>${esc(versionLabel(c))} · ${esc(c.branch)}</b>${summary(c)}</div>
        <strong>${esc(c.message)}</strong>
        <small>${new Date(c.stamp).toLocaleString('zh-CN',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'})}
          ${c.parents.length?' · 来自 '+c.parents.map(id=>esc(versionLabel(byId(id)))).join(' + '):' · 初始版本'}</small>
        ${branchHeads.length?`<small>分支顶端 · ${esc(branchHeads.join('、'))}</small>`:''}`;
      history.querySelector('[data-project-action=restore]').disabled=!dirty && c.id===head.id;
      before.closest('.pp-compare').hidden = commits.length===1;
      if (commits.length===1) return;
      before.innerHTML=versions(c.parents[0]??(head.id!==c.id?head.id:commits[0].id),c.id);
      compare();
    }
    before.onchange=compare;
    graph.onclick=e=>select(byId(e.target.closest('button')?.dataset.commitId));
    history.querySelector('[data-project-action=restore]').onclick=()=>restore(selected);
    history.querySelector('[data-project-action=publish]').onclick=()=>release(selected);
    history.querySelector('[data-project-action=branch]').onclick=()=>fork(selected);
    select(head);
    const node=graph.querySelector('[aria-pressed=true]');
    graph.scrollTop=node.offsetTop - (graph.clientHeight-node.offsetHeight)/2;
  }

  function merge() {
    if (dirty) return toast('请先提交当前分支的修改，再合并其他分支');
    const sources=branches.filter(b=>b.id!==branch.id);
    if (!sources.length) return toast('只有一个分支。请先创建分支并提交修改');
    const choices=new Map(), conflicts=new Map();
    const form=dialog('合并分支',`
      <p class="pp-heading">合并到「${esc(branch.name)}」· ${esc(versionLabel(head))}</p>
      <label>来源分支<select name="branch_id">${sources.map(b=>
        `<option value="${b.id}">${esc(b.name)} · ${esc(versionLabel(byId(b.head)))}${b.dirty?' · 忽略未提交修改':''}</option>`).join('')}</select></label>
      <div class="pp-preview">
        <div class="pp-conflicts"></div>
        <div role="status"></div>
      </div>
      ${versionField()}
      <label>合并说明<input name="message" maxlength="200" required></label>
      ${actions('确认合并并提交',`<button class="small ghost pp-ask" type="button" hidden>${item('signal',16)}询问助手</button>`)}`,({message,version_name},form)=>
      refresh('merge',{...selection(),apply:true,message,version_name},'已合并到「'+branch.name+'」',form),'link');

    const source=form.elements.branch_id;
    const apply=form.querySelector('[type=submit]');
    const result=form.querySelector('[role=status]');
    const box=form.querySelector('.pp-conflicts');
    const ask=form.querySelector('.pp-ask');
    const selection=()=>({branch_id:Number(source.value),choices:Object.fromEntries(choices)});
    let pending=0;
    function showOptions() {
      const buttons = [['ours','当前分支'],['theirs','来源分支']];
      box.innerHTML=Array.from(conflicts.values()).map(entry=>
        `<section><b>${esc(entry.title)}</b><div>${buttons.map(([id,label])=>
          `<button type="button" class="ghost" data-key="${esc(entry.key)}" data-choice="${id}" aria-pressed="${choices.get(entry.key)===id}">
            <small>${label}</small>${esc(entry[id])}</button>`).join('')}</div></section>`).join('');
    }
    async function preview() {
      const ticket=++pending;
      apply.disabled=true;
      ask.disabled=true;
      result.setAttribute('aria-busy','true');
      try {
        const plan=await post('merge',{...selection(),apply:false});
        if (!form.isConnected || pending!==ticket) return;
        const oldSize=conflicts.size;
        for (const conflict of plan.conflicts) conflicts.set(conflict.key,conflict);
        if (oldSize!==conflicts.size) showOptions();
        const count=plan.conflicts.length;
        const errors=[...(count?[`请为 ${count} 项冲突选择保留的版本`]:[]),...plan.errors];
        result.innerHTML=errors.map(text=>`<p class="pp-warn">${esc(text)}</p>`).join('')+
          (plan.changes.length?`<strong>合并后的变化 · ${plan.changes.length}</strong>`+diffList(plan.changes,esc):
            errors.length?'':'<p class="pp-tip">内容没有变化，提交后将记录合并关系。</p>');
        apply.disabled=!!errors.length;
        ask.hidden=!askMerge || !errors.length;
        ask.disabled=false;
        ask.onclick=()=>{
          const details=[...plan.errors,...plan.conflicts.map(v=>`${v.title}（当前 ${v.ours}，来源 ${v.theirs}）`)];
          askMerge(('合并 Minecraft 1.20.1 Fabric 整合包分支时遇到以下问题，请分析兼容性并建议如何处理。\n'+details.join('\n')).slice(0,400));
        };
      } catch (err) {
        if (pending===ticket) result.textContent=err.message;
      } finally {
        if (pending===ticket) result.removeAttribute('aria-busy');
      }
    }
    box.onclick=e=>{
      const chosen=e.target.closest('[data-choice]');
      if (!chosen) return;
      choices.set(chosen.dataset.key,chosen.dataset.choice);
      chosen.parentNode.querySelectorAll('button').forEach(btn=>btn.setAttribute('aria-pressed',String(btn===chosen)));
      preview();
    };
    source.onchange=()=>{
      choices.clear();
      conflicts.clear();
      showOptions();
      result.textContent='';
      const from=sources.find(b=>b.id===Number(source.value));
      form.elements.message.value=`合并 ${from.name} 到 ${branch.name}`;
      preview();
    };
    source.onchange();
  }

  const controls={create,branch:fork,tree,commit,merge,publish:release};
  bar.onclick=async e=>{
    const op=e.target.closest('[data-project-action]')?.dataset.projectAction;
    if (!op || (saving && !await saving) || !current()) return;
    controls[op]();
  };
  bar.onchange=async e=>{
    if (!e.target.matches('[data-project-switch],[data-branch-switch]')) return;
    const projectSwitch=e.target.matches('[data-project-switch]');
    const id=Number(e.target.value);
    const body=projectSwitch?{project_id:id}:{project_id:project.id,branch_id:id};
    const title=e.target.selectedOptions[0].textContent.replace(/ · 未提交$/,'');
    e.target.value=projectSwitch?(project?.id??0):branch.id;
    if ((saving && !await saving) || !current()) return;
    refresh('switch',body,'已切换到「'+title+'」');
  };
}
