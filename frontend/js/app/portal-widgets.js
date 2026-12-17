import {avatarUrl,userProfileMeta} from '../shared/avatars.js';
import {item} from '../shared/items.js';

export function portalTags(posts,esc) {
  const counts=new Map();
  for(const post of posts)for(const tag of post.tags||[])counts.set(tag,(counts.get(tag)||0)+1);
  return [...counts].sort((a,b)=>b[1]-a[1]).slice(0,8)
    .map(([tag])=>`<button type="button" class="portal-tag-chip" data-portal-tag="${esc(tag)}"># ${esc(tag)}</button>`)
    .join('')||'<small>本页暂无标签</small>';
}

export function renderPortalLeft(host,{user,posts,api,esc,navigate,onTagPick}){
  const profile=userProfileMeta(user.id);
  host.innerHTML=`
    <section class="panel portal-profile">
      <div class="portal-avatar-frame"><img src="${esc(avatarUrl(user.id))}" alt="" width="58" height="58"></div>
      <div class="portal-user-name"><strong>${esc(user.nickname)}</strong>
        <small class="portal-user-handle">@${esc(user.username)}</small>
      </div>
      ${profile?.bio?`<p class="portal-user-bio">${esc(profile.bio)}</p>`:''}
      <div class="portal-user-stats">
        <button type="button" data-go-stat="mine"><b id="ps-posts">–</b><span>动态</span></button>
        <button type="button" data-go-stat="friends"><b id="ps-friends">–</b><span>好友</span></button>
      </div>
    </section>
    <section class="panel portal-tags-card">
      <div class="portal-card-cap"><span>本页话题</span></div>
      <div class="portal-tag-cloud">${portalTags(posts,esc)}</div>
    </section>`;
  host.querySelectorAll('[data-go-stat]').forEach(btn=>btn.onclick=()=>navigate(btn.dataset.goStat));
  host.querySelector('.portal-tag-cloud').onclick=event=>{
    const btn=event.target.closest('[data-portal-tag]');
    if(btn)onTagPick(btn.dataset.portalTag);
  };
  api('/posts?scope=mine&page=1').then(data=>{
    if(host.isConnected)host.querySelector('#ps-posts').textContent=data.total;
  }).catch(()=>{});
  api('/friends').then(data=>{
    if(host.isConnected)host.querySelector('#ps-friends').textContent=data.filter(f=>f.status==='accepted').length;
  }).catch(()=>{});
}

export function renderPortalRight(host,{api,navigate}){
  host.innerHTML=`
    <section class="panel portal-pack-mini">
      <div class="portal-card-cap"><span>整合包草稿</span>${item('bench',24)}</div>
      <strong id="ps-pack-origin">我的整合包</strong>
      <p id="ps-pack-summary">正在读取草稿…</p>
      <div id="ps-pack-tags" class="pack-tag-list" hidden></div>
      <button type="button" class="small ghost portal-wide-btn" data-rgo="bench">打开工作台</button>
    </section>
    <nav class="panel portal-links" aria-label="常用功能">
      <button type="button" data-rgo="libraryDraft">${item('draft',24)}我的草稿<small id="ps-draft-count"></small></button>
      <button type="button" data-rgo="librarySaved">${item('saved',24)}我的收藏<small id="ps-saved-count"></small></button>
    </nav>`;
  host.querySelectorAll('[data-rgo]').forEach(btn=>btn.onclick=()=>navigate(btn.dataset.rgo));
  const summary=host.querySelector('#ps-pack-summary');
  api('/pack').then(pack=>{
    if(!host.isConnected)return;
    const mods=pack.mods?.length||0,shaders=pack.shaders?.length||0;
    host.querySelector('#ps-draft-count').textContent=mods+shaders;
    host.querySelector('#ps-pack-origin').textContent=pack.origin?.label||'我的整合包';
    summary.textContent=mods+shaders?`${mods} 个 Mod · ${shaders} 个光影包`:'还没有添加资源';
    const tags=host.querySelector('#ps-pack-tags');
    tags.hidden=!pack.pack_tags?.length;
    for(const name of pack.pack_tags||[]){
      const chip=document.createElement('span');
      chip.textContent='# '+name;
      tags.append(chip);
    }
  }).catch(()=>{summary.textContent='暂时无法读取草稿'});
  Promise.all([api('/bookmarks'),api('/shaders/bookmarks')]).then(([mods,shaders])=>{
    if(!host.isConnected)return;
    const total=mods.length+shaders.length;
    host.querySelector('#ps-saved-count').textContent=total;
    if(total)host.querySelector('.mc-saved').outerHTML=item('filled',24);
  }).catch(()=>{});
}
