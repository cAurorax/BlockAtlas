import {item} from '../shared/items.js';

function favoriteLabel(saved,remove=false){
  return item(saved?'filled':'saved',19)+(saved?(remove?'取消收藏':'已收藏'):'收藏');
}

export function favoriteButton(id,saved,attribute,esc){
  return `<button type="button" class="small ghost bookmark-button${saved?' btn-saved':''}"
    aria-pressed="${saved}" ${attribute}="${esc(id)}">${favoriteLabel(saved,attribute==='data-unbm')}</button>`;
}

export function updateFavorite(button,saved){
  button.classList.toggle('btn-saved',saved);
  button.setAttribute('aria-pressed',String(saved));
  button.innerHTML=favoriteLabel(saved);
  if(!matchMedia('(prefers-reduced-motion: reduce)').matches){
    button.querySelector('img').animate([
      {transform:'translateY(-5px) scale(.75)'},
      {transform:'translateY(1px) scale(1.22)'},
      {transform:'none'},
    ],{duration:330,easing:'ease-out'});
  }
}

export function modCard(x,{esc,asset,fmtDownloads,alias,saved,draft,collection=false,local=false}){
  const unavailable = x.availability === 'preview' || x.availability === 'incompatible';
  const description=esc(local?alias[x.slug]||x.description:x.description);
  const title=esc(x.title||x.slug);
  const slug=esc(x.slug);
  const icon=asset(x.icon);
  const source=/^https:\/\//.test(x.source||'')
    ?`<a href="${esc(x.source)}" target="_blank" rel="noopener">来源 ↗</a>`:'';
  return `<article class="resource" data-preview="${slug}" data-kind="mod" data-resource-version="${esc(x.version||'')}">
    ${icon?`<img loading="lazy" src="${icon}" alt="">`:item('mod',48)}
    <small class="res-meta">${unavailable ? (x.availability === 'preview' ? '仅预览版' : '暂无兼容版') : local ? esc(x.version||'Fabric') : fmtDownloads(x.downloads)}</small>
    <h3><a class="resource-open" href="#mod/${encodeURIComponent(x.slug)}">${title}</a></h3>
    <p title="${description}">${description}</p>
    <div>${source}
      ${collection && !x.project_only?`<button type="button" class="small ghost" data-notes="${slug}">实测记录</button>`:''}
      ${favoriteButton(x.slug,saved,collection?'data-unbm':'data-bm',esc)}
      ${x.slug==='fabric-api'?'':`<button type="button" class="small" data-quick-add="${slug}" ${unavailable?'data-unavailable':''} ${draft||unavailable?'disabled':''}>${draft?'已在草稿':'加入草稿'}</button>`}
    </div>
  </article>`;
}

// The two personal tabs have independent filters. All filtering is local and
// keeps the draft controls, scroll position and in-progress edits mounted.
export function personalFilters(host){
  const row=host.querySelector('#personal-filter');
  const search=row.querySelector('input'),kind=row.querySelector('select');
  const result=row.querySelector('output'),clear=row.querySelector('button');
  const grid=host.querySelector('#resource-grid');
  const values=new Map();
  let active;
  function apply(){
    if(!active)return;
    const term=search.value.trim().toLowerCase();
    values.set(active,{q:search.value,type:kind.value});
    const cards=[...grid.querySelectorAll('article')];
    let count=0;
    for(const card of cards){
      const name=[card.dataset.preview,card.querySelector('h3')?.textContent,card.querySelector('p')?.textContent].join(' ').toLowerCase();
      card.hidden=!!((kind.value&&kind.value!==card.dataset.kind)||(term&&!name.includes(term)));
      if(!card.hidden)count++;
    }
    clear.hidden=!kind.value&&!search.value;
    result.textContent=clear.hidden?'':count?`显示 ${count} / ${cards.length}`:'没有匹配的资源';
  }
  search.oninput=kind.onchange=apply;
  clear.onclick=()=>{search.value=kind.value='';apply();search.focus()};
  return tab=>{
    if(active!==tab){
      active=tab==='draft'||tab==='saved'?tab:null;
      row.hidden=!active;
      const filters=values.get(active);
      search.value=filters?.q||'';
      kind.value=filters?.type||'';
      search.placeholder=active==='draft'?'搜索草稿中的资源':'搜索收藏中的资源';
    }
    apply();
  };
}
