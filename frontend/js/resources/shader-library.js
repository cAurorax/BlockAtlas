import { resourceImage } from './resource-images.js';
import {item} from '../shared/items.js';
import {favoriteButton} from './library-items.js';
import {resourcePager,pageSize} from './resource-pager.js';
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const labels = {iris:'Iris',optifine:'OptiFine', 'vanilla-shader':'原版光影', atmosphere:'氛围', bloom:'辉光', cartoon:'卡通', 'colored-lighting':'彩色光照', fantasy:'奇幻', foliage:'植被', high:'高配置', low:'低配置', medium:'中配置', potato:'轻量', pbr:'PBR', reflections:'反射', shadows:'阴影', 'vanilla-like':'原版风格', 'semi-realistic':'半写实', screenshot:'截图'};
export function shaderCard(x, saved = false, selected = false) {
 return `<article class="resource" data-kind="shader"><img loading="lazy" src="${/^https:\/\/cdn\.modrinth\.com\//.test(x.thumbnail_url||'')?escapeHtml(resourceImage(x.thumbnail_url)):'/static/vanilla/item/amethyst_shard.png'}" alt=""><small class="res-meta"><span class="badge-online">光影包 · 1.20.1</span> · ${Number(x.downloads||0).toLocaleString('zh-CN')} 次下载</small><h3>${escapeHtml(x.name)}</h3><p title="${escapeHtml(x.description)}">${escapeHtml(x.description||'Minecraft 光影包')}</p><div class="shader-resource-tags">${(x.categories||[]).slice(0,8).map(t=>`<span>${escapeHtml(labels[t]||t)}</span>`).join('')}</div><div><a href="${escapeHtml(x.source_url)}" target="_blank" rel="noopener">Modrinth ↗</a> ${favoriteButton(x.id,saved,'data-shader-bookmark',escapeHtml)} <button type="button" class="small" data-shader-add="${escapeHtml(x.id)}" ${selected?'disabled':''}>${selected?'已在草稿':'加入草稿'}</button></div></article>`;
}
export async function renderShaderLibrary({api, toast, container, savedIds, selectedIds, onBookmark, onAdd, term, updateHits}) {
 const controls=term?'':`<form id="shader-search" class="lib-toolbar"><input name="search" aria-label="搜索光影包" type="search" maxlength="100" placeholder="搜索光影包名称"><button type="submit">搜索</button></form><div class="cat-pills" id="shader-tags"><button type="button" class="active" data-tag="">${item("fire",17)}热门</button>${[['iris','Iris'],['optifine','OptiFine'],['low','低配置'],['high','高配置'],['shadows','阴影'],['reflections','反射']].map(([key,label])=>`<button type="button" data-tag="${key}">${label}</button>`).join('')}</div>`;
 container.innerHTML=controls+`<div id="shader-banner" class="online-banner" role="status">正在连接 Modrinth…</div><div id="shader-grid"></div><div class="shader-pagination" id="shader-pagination"></div>`;
 let page=1,tag='',seq=0,search=term||'';
 const form=container.querySelector('#shader-search'),grid=container.querySelector('#shader-grid');
 const pagination=container.querySelector('#shader-pagination');
 const pager=resourcePager(pagination,'shader',grid,target=>{page=target;return load()});
 async function load(){
  const n=++seq;
  const banner=container.querySelector('#shader-banner');
  pager.loading();
  banner.textContent='正在加载 Modrinth 光影…';
  try {
   const params=new URLSearchParams({search,version:'1.20.1',sort:search?'relevance':'downloads',page:String(page),page_size:String(pageSize),category:tag});
   const data=await api('/shaders?'+params); if(n!==seq || !grid.isConnected)return;
   const total=data.total??data.items.length;
   updateHits?.('shader',total);
   pagination.hidden=!!term&&total<=pageSize;
   banner.textContent=term?'':`Modrinth · ${total.toLocaleString('zh-CN')} 个光影包`;
   grid.innerHTML=(data.items||[]).map(x=>shaderCard(x,savedIds.has(x.id),selectedIds.has(x.id))).join('')||'<div class="empty">没有找到匹配的光影包。</div>';
   grid.querySelectorAll('[data-shader-bookmark]').forEach(button=>button.onclick=()=>onBookmark(button.dataset.shaderBookmark,button));
   grid.querySelectorAll('[data-shader-add]').forEach(button=>button.onclick=()=>onAdd(button.dataset.shaderAdd,button));
   pager.update(page,total);
   }catch(e){
    if(n!==seq||!grid.isConnected)return;
    updateHits?.('shader',null);
    banner.innerHTML='<span>暂时无法连接光影库。</span><button class="small ghost" type="button">重试</button>';
    banner.querySelector('button').onclick=load;
    grid.replaceChildren();
    pagination.hidden=true;
   }
 }
 function searchFromStart(){search=form.elements.search.value.trim();page=1;load()}
 if(form)form.onsubmit=e=>{e.preventDefault();searchFromStart()};
 container.querySelectorAll('#shader-tags [data-tag]').forEach(b=>b.onclick=()=>{tag=b.dataset.tag;container.querySelectorAll('#shader-tags [data-tag]').forEach(x=>x.classList.toggle('active',x===b));searchFromStart()});
 await load();
}
