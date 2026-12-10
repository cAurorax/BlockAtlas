const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const labels = {iris:'Iris',optifine:'OptiFine', 'vanilla-shader':'原版光影', atmosphere:'氛围', bloom:'辉光', cartoon:'卡通', 'colored-lighting':'彩色光照', fantasy:'奇幻', foliage:'植被', high:'高配置', low:'低配置', medium:'中配置', potato:'轻量', pbr:'PBR', reflections:'反射', shadows:'阴影', 'vanilla-like':'原版风格', 'semi-realistic':'半写实', screenshot:'截图'};
export function shaderCard(x, saved = false, selected = false) {
 return `<article class="resource"><img src="${/^https:\/\/cdn\.modrinth\.com\//.test(x.thumbnail_url||'')?escapeHtml(x.thumbnail_url):'/static/images/fabric-api.jpg'}" alt=""><small class="res-meta"><span class="badge-online">光影包 · 1.20.1</span> · ${Number(x.downloads||0).toLocaleString('zh-CN')} 次下载</small><h3>${escapeHtml(x.name)}</h3><p title="${escapeHtml(x.description)}">${escapeHtml(x.description||'Minecraft 光影包')}</p><div class="shader-resource-tags">${(x.categories||[]).slice(0,8).map(t=>`<span>${escapeHtml(labels[t]||t)}</span>`).join('')}</div><div><a href="${escapeHtml(x.source_url)}" target="_blank" rel="noopener">Modrinth ↗</a> <button type="button" class="small ghost ${saved?'btn-saved':''}" data-shader-bookmark="${escapeHtml(x.id)}">${saved?'★ 已收藏':'☆ 收藏'}</button> <button type="button" class="small" data-shader-add="${escapeHtml(x.id)}" ${selected?'disabled':''}>${selected?'已在草稿 ✓':'＋ 加入草稿'}</button></div></article>`;
}
export async function renderShaderLibrary({api, toast, container, savedIds, selectedIds, onBookmark, onAdd}) {
 const content=container;
 content.innerHTML=`<form id="shader-search" class="lib-toolbar"><input name="search" maxlength="100" placeholder="搜索光影包名称"><button type="submit">搜索</button></form><div class="cat-pills" id="shader-tags"><button type="button" class="active" data-tag="">🔥 热门</button>${[['iris','Iris'],['optifine','OptiFine'],['low','低配置'],['high','高配置'],['shadows','阴影'],['reflections','反射']].map(([key,label])=>`<button type="button" data-tag="${key}">${label}</button>`).join('')}</div><div id="shader-banner" class="online-banner">正在连接 Modrinth…</div><div id="shader-grid"></div><div class="shader-pagination"><button type="button" class="small ghost" id="shader-prev">上一页</button><span id="shader-page"></span><button type="button" class="small ghost" id="shader-next">下一页</button></div>`;
 let page=1,total=0,tag='',seq=0; const form=document.querySelector('#shader-search');
 async function load(){
  const n=++seq, search=new FormData(form).get('search');
  const banner=document.querySelector('#shader-banner'), grid=document.querySelector('#shader-grid');
  banner.textContent='正在加载 Modrinth 光影…';
  try {
   const params=new URLSearchParams({search,version:'1.20.1',sort:search?'relevance':'downloads',page:String(page),page_size:'12',category:tag});
   const data=await api('/shaders?'+params); if(n!==seq || !grid.isConnected)return;
   total=data.total||0; banner.textContent=`🌐 Modrinth · 共 ${total.toLocaleString('zh-CN')} 个适配 1.20.1 的光影包`;
   grid.innerHTML=(data.items||[]).map(x=>shaderCard(x,savedIds.has(x.id),selectedIds.has(x.id))).join('')||'<div class="empty">没有找到匹配的光影包。</div>';
   grid.querySelectorAll('[data-shader-bookmark]').forEach(button=>button.onclick=()=>onBookmark(button.dataset.shaderBookmark,button));
   grid.querySelectorAll('[data-shader-add]').forEach(button=>button.onclick=()=>onAdd(button.dataset.shaderAdd,button));
   document.querySelector('#shader-page').textContent=`第 ${page} 页 · 共 ${Math.max(1,Math.ceil(total/12))} 页`;
   document.querySelector('#shader-prev').disabled=page<=1; document.querySelector('#shader-next').disabled=page*12>=total;
  }catch(e){if(grid.isConnected){banner.textContent='无法加载光影：'+e.message;grid.innerHTML='';}toast(e.message)}
 }
 form.onsubmit=e=>{e.preventDefault();page=1;load()};
 document.querySelectorAll('#shader-tags [data-tag]').forEach(b=>b.onclick=()=>{tag=b.dataset.tag;page=1;document.querySelectorAll('#shader-tags [data-tag]').forEach(x=>x.classList.toggle('active',x===b));load()});
 document.querySelector('#shader-prev').onclick=()=>{if(page>1){page--;load()}};document.querySelector('#shader-next').onclick=()=>{if(page*12<total){page++;load()}};
 await load();
}
