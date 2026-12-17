import {item} from '../shared/items.js';

const mainItems=[['feed','玩家广场','广场'],['library','资源库','资源'],['bench','工作台','工作台'],['launch','启动游戏','启动'],['friends','好友','好友'],['coop','联机大厅','联机'],['worlds','世界存档','存档']];
function navItem([key,title,short],active,index){
  return `<button type="button" data-view="${key}" aria-label="${title}" title="${title}（快捷键 ${index+1}）" ${key===active?'aria-current="page" class="active"':''}><span class="hotbar-idx" aria-hidden="true">${index+1}</span><span class="item-slot">${item(key,28)}</span><span class="nav-label">${title}</span><span class="nav-mini" aria-hidden="true">${short}</span></button>`;
}
function sectionFor(active){
  return ({friendsFeed:"friends",mod:"library",post:"feed",player:"feed",libraryShaders:"library",libraryDraft:"library",librarySaved:"library"})[active]||active;
}
export function activateSection(view){
  const section=sectionFor(view);
  document.querySelectorAll('#rail-nav [data-view]').forEach(btn=>{
    const active=btn.dataset.view===section;
    btn.classList.toggle('active',active);
    if(active)btn.setAttribute('aria-current','page');
    else btn.removeAttribute('aria-current');
  });
}
export function sidebar(active){
  const section=sectionFor(active);
  return `<div class="navgroup primary-pages">${mainItems.map((entry,index)=>navItem(entry,section,index)).join('')}</div>`;
}
const compact=window.matchMedia('(max-width: 900px)');
export function closeRail(restore=false){
  const open=document.body.classList.contains('rail-open'),rail=document.querySelector('.sidebar'),toggle=document.querySelector('#rail-toggle');
  document.body.classList.remove('rail-open');
  if(rail){rail.removeAttribute('role');rail.removeAttribute('aria-modal')}
  if(toggle){toggle.setAttribute('aria-expanded','false');toggle.setAttribute('aria-label','展开导航')}
  const main=document.querySelector('#app > main');if(main)main.inert=false;
  if(restore&&open)toggle?.focus();
}
export function bindRail(){
  const toggle=document.querySelector('#rail-toggle'),rail=document.querySelector('.sidebar');
  toggle.onclick=()=>{
    if(document.body.classList.contains('rail-open'))return closeRail(true);
    if(!compact.matches)return;
    document.body.classList.add('rail-open');document.querySelector('#app > main').inert=true;
    rail.setAttribute('role','dialog');rail.setAttribute('aria-modal','true');
    toggle.setAttribute('aria-label','收起导航');toggle.setAttribute('aria-expanded','true');
    rail.querySelector('[aria-current=page]')?.focus();
  };
  document.querySelector('#rail-scrim').onclick=()=>closeRail(true);
}
compact.addEventListener('change',()=>closeRail());
document.addEventListener('keydown',e=>{
  if(!document.body.classList.contains('rail-open'))return;
  if(document.querySelector('#player-pouch:not([hidden])'))return;
  if(e.key==='Escape'){e.preventDefault();closeRail(true);return}
  if(e.key!=='Tab')return;
  const buttons=[...document.querySelectorAll('.sidebar button,.sidebar summary')].filter(b=>b.getClientRects().length);if(!buttons.length)return;
  if(e.shiftKey&&document.activeElement===buttons[0]){e.preventDefault();buttons.at(-1).focus()}
  if(!e.shiftKey&&document.activeElement===buttons.at(-1)){e.preventDefault();buttons[0].focus()}
});
