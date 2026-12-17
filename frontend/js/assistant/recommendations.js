import {item as sprite} from '../shared/items.js';

// Only identities supplied by the catalog tools become navigation targets.
const validSlug = slug => typeof slug==='string' && /^[a-zA-Z0-9_-]{1,80}$/.test(slug);
const validResource = s => validSlug(s?.slug) && (s.kind!=='shader'||validSlug(s.project_slug));
const originalUrl = s => s.kind==='shader' ? 'https://modrinth.com/shader/'+encodeURIComponent(s.project_slug)
  : 'https://modrinth.com/mod/'+encodeURIComponent(s.slug);
const resourceUrl = s => s.kind==='shader' ? originalUrl(s) : '#mod/'+encodeURIComponent(s.slug);
function resourceLink(source,esc){
  const title=esc(source.title||source.slug);
  if(!validResource(source))return title;
  const shader=source.kind==='shader';
  return `<a class="orb-mod-link" href="${resourceUrl(source)}" ${shader?'target="_blank" rel="noopener noreferrer"':''} title="在${shader?' Modrinth ':'资源库'}查看 ${title}">${title}</a>`;
}
export function resourceSources(sources,esc){
  const links=(sources||[]).filter(validResource);
  if(!links.length)return '';
  const shader=links[0].kind==='shader';
  return `<div class="orb-mod-results"><small>${sprite(shader?'shaders':'library',16)}${shader?'光影包 · Modrinth':'站内资源'}</small>
    ${links.map(source=>`<div>${resourceLink(source,esc)}<a class="orb-original" title="在 Modrinth 查看" href="${originalUrl(source)}" rel="noopener noreferrer" target="_blank">来源 ↗</a></div>`).join('')}
  </div>`;
}

export function shareResources(sources) {
  return (sources||[]).filter(validResource).map(s=>s.title+' '+new URL(resourceUrl(s),location.origin+'/').href);
}

export function recommendationMarkup(s, esc, asset, fmtDownloads) {
  const choices = s.recommendations || (s.recommendation ? [s.recommendation] : []);
  if(!choices.length)return '';
  const shader = choices[0]?.kind==='shader';
  const cards = choices.map((item,i)=>{
    const added = (shader ? s.shaders||[] : s.mods).includes(item.slug);
    const icon = asset(item.icon);
    const meta = [item.version, item.downloads ? fmtDownloads(item.downloads) : ''].filter(Boolean);
    return `<li>
      <strong>${icon ? `<img src="${icon}" alt="" width="24" height="24">` : ''}${resourceLink(item,esc)}</strong>
      <p>${esc(item.reason)}</p>
      <div class="bc-line"><small>${esc(meta.join(' · '))}</small>
        <a href="${originalUrl(item)}" target="_blank" rel="noopener noreferrer">来源 ↗</a>
        ${item.slug==='fabric-api'?'':`<button type="button" class="small" data-plan-add="${esc(item.slug)}" data-kind="${shader?'shader':'mod'}" data-name="${esc(item.title)}" aria-label="${added?'已加入':'预览加入'}第 ${i+1} 项 ${esc(item.title)}" ${added?'disabled data-added':''}>${added?'已加入':'预览加入'}</button>`}
      </div></li>`;
  }).join('');
  const followUp = choices.length>1?'比较这几个的区别':shader?'详细介绍这个光影包':'详细介绍这个 Mod';
  return `
      <div class="bc-terms"><small>${shader?'光影包 · Iris':'Fabric'} 1.20.1</small>${(s.search_terms||[]).map(t=>`<span>${esc(t)}</span>`).join('')}</div>
      ${s.search_notice?`<small>${esc(s.search_notice)}</small>`:''}
      <ol aria-label="最近推荐的${shader?'光影包':' Mod'}">${cards}</ol>
      <div class="bc-line">
        <button class="small ghost" type="button" data-prompt="${followUp}">${followUp}</button>
        <button class="small ghost" type="button" data-next-batch="${shader?'shader':'mod'}">换一批</button>
      </div>`;
}
