import {item} from '../shared/items.js';

// Keep the search in the fragment so a reload or Back from a preview restores it.
export function currentSearch(){
  const route=/^#search\/(posts|resources)\?(.+)$/.exec(location.hash);
  if(!route)return;
  const term=new URLSearchParams(route[2]).get('q')?.trim().slice(0,80);
  if(term)return {view:route[1]==='resources'?'library':'feed',term};
}

export function showSearch({modal,openModal,navigate}){
  const current=currentSearch();
  openModal('快速检索',`<form id="hud-q-form" class="hud-search-modal">
    <input id="hud-q-input" type="search" name="q" autofocus required maxlength="80" autocomplete="off"
      aria-label="搜索关键词" placeholder="动态、Mod 或光影包">
    <div class="hud-search-actions">
      <button type="submit" data-qmode="posts">${item('feed')}搜动态</button>
      <button type="submit" data-qmode="resources" id="hud-q-resources">${item('library')}搜资源</button>
    </div>
  </form>`,'vision');
  const form=modal.querySelector('form'),input=form.elements.q;
  input.value=current?.term||'';
  input.select();
  input.oninput=()=>input.setCustomValidity('');
  form.onsubmit=event=>{
    event.preventDefault();
    const term=input.value.trim();
    if(!term){
      input.setCustomValidity('请输入搜索关键词');
      input.reportValidity();
      return;
    }
    const mode=event.submitter?.dataset.qmode||'posts';
    modal.close();
    const hash='#search/'+mode+'?'+new URLSearchParams({q:term});
    if(location.hash!==hash)history.pushState(null,'',hash);
    navigate(mode==='resources'?'library':'feed',false);
  };
}

export function resultHeading(search,escape){
  const label=search.view==='feed'?'动态':'资源';
  document.title=search.term+' · '+label+'搜索 · 方块工坊';
  return `<header class="quick-result-title">
    <h1>${item(search.view,26)}<span>${escape(search.term)}</span></h1>
    <span role="status" class="muted" id="search-summary">${label}搜索结果</span>
  </header>`;
}

// Load the two catalogues independently. A slow shader service should never
// delay the Mod list or reset the type a player already selected.
export function resourceTypes(host){
  const buttons=[...host.querySelectorAll('[data-results-kind]')];
  const counts={};
  let chosen=false;
  function display(kind){
    for(const btn of buttons){
      const active=btn.dataset.resultsKind===kind;
      btn.setAttribute('aria-pressed',String(active));
      host.querySelector('#'+btn.getAttribute('aria-controls')).hidden=!active;
    }
  }
  for(const button of buttons)button.onclick=()=>{chosen=true;display(button.dataset.resultsKind)};
  display('mod');
  return (kind,count)=>{
    counts[kind]=count;
    const button=buttons.find(b=>b.dataset.resultsKind===kind);
    button.querySelector('small').textContent=count==null?'暂不可用':count.toLocaleString('zh-CN');
    if(!chosen&&'mod' in counts&&!counts.mod&&counts.shader)display('shader');
  };
}
