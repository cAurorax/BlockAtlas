// A right click only quotes text. Only explicit image gestures produce pixels.
import {pageSnapshot} from './page-snapshot.js';
import {canvasImage, encodeUpload} from './assistant-image.js';
import {canQuote, createSpotlight, elementText, keyboardElements, textTarget} from './element-picker.js';

import {startTextDrag} from './assistant-text.js';
import {pickLogLines} from '../launch/launch-log.js';

export const pages={
  feed:'玩家广场', friendsFeed:'好友动态', mine:'我的动态', post:'帖子详情', player:'玩家主页',
  library:'资源库 · Mod', libraryShaders:'资源库 · 光影包', libraryDraft:'我的草稿',
  librarySaved:'我的收藏', mod:'Mod 详情', bench:'工作台', launch:'启动游戏',
  worlds:'世界存档', friends:'好友', coop:'联机大厅', settings:'设置', editor:'发布动态',
};
const $=s=>document.querySelector(s);
const clock=sec=>[Math.floor(sec/60),Math.floor(sec%60)].map(x=>String(x).padStart(2,'0')).join(':');
const editor=()=>$('#modal[open] #post-form');
const titleOf=el=>(el.querySelector('h3,.mp-crumb')?.textContent||el.querySelector('strong')?.firstChild?.textContent||'').trim().slice(0,120);
export function pageInfo(state){
  const name=editor()?'editor':state.view;
  const page={name};
  if(name.startsWith('library')||name==='mod'){
    page.visible=[...document.querySelectorAll('#content .resource,#content .mp-page')].filter(el=>el.getClientRects().length)
      .map(titleOf).filter(Boolean).slice(0,12);
  }
  const selector={bench:'.packrow',feed:'.journal-card',worlds:'[data-world]'}[name];
  if(selector)page.count=document.querySelectorAll('#content '+selector).length;
  if(name==='coop')page.count=parseInt($('.members-card .coop-badge')?.textContent,10)||0;
  if(name==='launch'){
    const mb=Number($('#lv-memory-range')?.value)||parseInt($('#lv-ram-mb')?.textContent,10);
    if(mb)page.memory_mb=mb;
    const live=$('#lv-status');
    if(live?.dataset.running)page.running=live.dataset.running==='true';
  }
  return page;
}

export function draftSelection(){
  const form=editor();
  if(!form)throw Error('请先打开发帖编辑器');
  const input=form.elements.content, tags=form.elements.tags.value,title=form.elements.title.value;
  const before=input.value, start=input.selectionStart,end=input.selectionEnd;
  const part=start!==end;
  const text=part?before.slice(start,end):before;
  const names=tags.split(/[,，]/).map(t=>t.trim().slice(0,20)).filter(Boolean).slice(0,5);
  return {data:{kind:part?'excerpt':'draft',title:part?'':title,text,tags:part?[]:names},
    label:(part?'正文选区':'动态草稿')+' · '+text.length+' 字', icon:'edit',
    editing:{form,before,title,tags,start,end,part}};
}

// Shared by the page picker and the normal, browser-native selection menu.
// A quote contains only what the player chose, never its parent card or form.
export function textSelection(value){
  const text=value.trim();
  if(!text)throw Error('请先选中要引用的文字。');
  if([...text].length>3000)throw Error('引用最多 3000 字，请缩短选区。');
  return {data:{kind:'text',text},label:'「'+text+'」',icon:'book'};
}

export function editDraft(edit,proposal,undo=false){
  if(!edit||editor()!==edit.form)throw Error('原编辑器已关闭，请重新选取草稿。');
  const {form,before,title,tags,start,end,part}=edit;
  const input=form.elements.content, labels=form.elements.tags,heading=form.elements.title;
  const nextTitle=proposal.title||title;
  const next=proposal.text?(part?before.slice(0,start)+proposal.text+before.slice(end):proposal.text):before;
  const nextTags=proposal.tags.length?proposal.tags.join(','):tags;
  if(input.value!==(undo?next:before)||labels.value!==(undo?nextTags:tags)||heading.value!==(undo?nextTitle:title))
    throw Error('草稿已更改。为保留你的修改，请重新选取。');
  if(next.length>input.maxLength)throw Error('替换后正文超过 3000 字，请先缩短建议。');
  input.value=undo?before:next;
  heading.value=undo?title:nextTitle;
  labels.value=undo?tags:nextTags;
  for(const el of [input,heading,labels])el.dispatchEvent(new Event('input',{bubbles:true}));
  if(part)input.setSelectionRange(start,undo?end:start+proposal.text.length);
}

export function resourceSelection(el,state,quote=''){
  const shader=el.dataset.kind==='shader'||!!el.closest('.pack-shader-group');
  const slug=el.dataset.preview||el.querySelector('[data-shader-bookmark]')?.dataset.shaderBookmark||
    el.querySelector('[data-key]')?.dataset.key||el.querySelector('[data-k]')?.dataset.k||
    el.querySelector('[data-remove-shader]')?.dataset.removeShader||(el.matches('.mp-page')?state.modSlug:'');
  const title=titleOf(el)||slug;
  if(!slug||!/^[a-z0-9_-]{1,80}$/i.test(slug))throw Error('该资源没有可用的项目标识。');
  const description=((el.querySelector('.mp-desc')||el.querySelector('p'))?.textContent||'').trim().slice(0,800);
  const version=(el.dataset.resourceVersion||el.querySelector('strong small')?.textContent||'').trim().slice(0,120);
  if(el.matches('.mp-page')){
    const copy=el.querySelector('.mp-prose[data-ready]')?.cloneNode(true);
    copy?.querySelectorAll('a[href]').forEach(a=>a.append(' ('+a.href+')'));
    copy?.querySelectorAll('p,li,br,tr,pre,summary,h1,h2,h3,h4,h5,h6').forEach(node=>node.after('\n'));
    const body=copy?.textContent.trim()||description;
    if([...quote].length>3000)throw Error('引用最多 3000 字，请缩短选区。');
    if([...body].length>120000)throw Error('介绍过长，请改从资源库选取卡片。');
    return {summaryOnly:!copy,data:{kind:'mod',slug,title,description,version,quote,body},
      label:quote?'「'+quote+'」 · '+title:title+' · 资源介绍',icon:'mod'};
  }
  if (!shader && quote) {
    if ([...quote].length>3000) throw Error('引用最多 3000 字，请缩短选区。');
    return {data:{kind:'mod',slug,title,description,version,quote},label:'「'+quote+'」 · '+title,icon:'mod'};
  }
  return {data:{kind:shader?'shader':'mod',slug,title,description,version},label:title,
    icon:shader?'shaders':'mod',thumb:(el.querySelector('.mp-hero img')||el.querySelector('img:not(.mc-item)'))?.getAttribute('src')};
}

function attachment(original,second,video){
  const frame=second!==undefined;
  const label=frame?clock(second)+' · 原始帧':'图片';
  const {image,sizeLabel}=encodeUpload(original);
  const data={kind:frame?'frame':'image',image};
  if(frame)data.second=Math.round(second*1000)/1000;
  return {label,data,original,video,thumb:image,sizeLabel,icon:frame?'video':'shot'};
}
export async function capture(source){
  if(source instanceof HTMLVideoElement){
    source.pause();
    if(source.readyState<2||source.seeking){
      await new Promise((resolve,reject)=>{
        const timer=setTimeout(()=>finish(false),4500);
        function finish(ok){
          clearTimeout(timer);
          source.removeEventListener('loadeddata',ready);source.removeEventListener('seeked',ready);
          if(ok)resolve();else reject(Error('暂时无法读取视频画面，请播放后再试。'));
        }
        function ready(){if(source.readyState>=2&&!source.seeking)finish(true)}
        source.addEventListener('loadeddata',ready);source.addEventListener('seeked',ready);
        if(!source.seeking&&source.preload==='metadata')source.preload='auto';
        ready();
      });
    }
    return attachment(canvasImage(source,source.videoWidth,source.videoHeight),source.currentTime,source);
  }
  if(source instanceof HTMLImageElement){
    await source.decode();
    return attachment(canvasImage(source,source.naturalWidth,source.naturalHeight));
  }
  if(!source||!/^image\/(png|jpeg|webp)$/.test(source.type)||source.size>32*1024*1024)
    throw Error('请选择 32 MB 内的 JPG、PNG 或 WebP 图片。');
  const bitmap=await createImageBitmap(source);
  try{return attachment(canvasImage(bitmap,bitmap.width,bitmap.height))}
  finally{bitmap.close()}
}

export function cropSelection(ref,onSave){
  const dialog=document.createElement('dialog');
  dialog.className='orb-crop';
  dialog.setAttribute('aria-label','裁剪引用画面');
  dialog.innerHTML=`<header><strong>选取画面</strong><button type="button" aria-label="取消裁剪" class="ghost">×</button></header>
    <div class="orb-image"><img alt="原始画面" draggable="false"><i hidden></i></div>
    <div class="orb-crop-foot"><button type="button" class="ghost" data-full>使用整帧</button>
    <small role="status">拖动框选需要的部分</small><button type="button" data-ok>确定</button></div>`;
  const img=dialog.querySelector('img'),mark=dialog.querySelector('i'),note=dialog.querySelector('small');
  const src=ref.original;
  img.src=src.toDataURL('image/jpeg',.94);
  let box=ref.box, anchor;
  const draw=()=>{
    mark.hidden=!box;
    if(!box){note.textContent='拖动框选需要的部分';return}
    const [x,y,r,b]=box;
    Object.assign(mark.style,{left:x*100+'%',top:y*100+'%',width:(r-x)*100+'%',height:(b-y)*100+'%'});
    note.textContent=`${Math.round((r-x)*src.width)} × ${Math.round((b-y)*src.height)}`;
  };
  const clamp=x=>Math.min(1,Math.max(0,x));
  const point=e=>{
    const rect=img.getBoundingClientRect();
    return [clamp((e.clientX-rect.x)/rect.width),clamp((e.clientY-rect.y)/rect.height)];
  };
  img.onpointerdown=e=>{anchor=point(e);img.setPointerCapture(e.pointerId);e.preventDefault()};
  img.onpointermove=e=>{
    if(!anchor)return;
    const [x,y]=anchor,[r,b]=point(e);
    box=[Math.min(x,r),Math.min(y,b),Math.max(x,r),Math.max(y,b)];
    draw();
  };
  img.onpointerup=img.onpointercancel=()=>{anchor=null};
  dialog.querySelector('header button').onclick=()=>dialog.close();
  dialog.querySelector('[data-full]').onclick=()=>{box=null;draw()};
  dialog.querySelector('[data-ok]').onclick=()=>{
    try{
      const canvas=box?canvasImage(src,src.width,src.height,box):src;
      const next=attachment(canvas,ref.data.second,ref.video);
      if(ref.pageShot){
        next.pageShot=true;
        next.region=ref.region;
        next.label=box||ref.region?'网页截图 · 选区':'网页截图';
      }
      else if(box){next.label=next.label.replace('原始帧','选区').replace('图片','图片选区')}
      if(box||ref.region)next.data.cropped=true;
      onSave({...next,original:src,box});
      dialog.close();
    }catch(err){note.textContent=err.message}
  };
  dialog.onclose=()=>dialog.remove();
  document.body.append(dialog);
  dialog.showModal();
  draw();
}

const modTitle='.mp-hero h1';
const postTitle='.journal-card h3.post-text';
const postText='.journal-card .post-excerpt,.journal-card .journal-copy > p';
const textAreas=[postText,'.mp-prose[data-ready],.mp-desc,.resource[data-kind="mod"] > p'].join(',');
const paragraphs=[postText,'.mp-prose[data-ready] :is(p,li,h1,h2,h3,h4,h5,h6,pre,summary,tr,blockquote),.mp-desc,.resource[data-kind="mod"] > p'].join(',');
const selectors=[paragraphs,modTitle,postTitle,'#post-content,.vt-stage,#previews video,#previews img,.resource,.packrow,.journal-card video,.journal-card img[data-photo]'].join(',');
export function startPicking({root,state,onSelect,onCancel,toast}){
  const log=$('#modal[open] #lv-log-wrap');
  if(log)return pickLogLines(log,{onSelect,onCancel,toast});
  const host=root.closest('dialog[open]')||document.fullscreenElement||$('#app');
  const bar=root.querySelector('.orb-pick-bar');
  const brand=host.id==='app'?host.querySelector('.rail-head .brand'):null;
  const abort=new AbortController();
  const opts={capture:true,signal:abort.signal};
  const spotlight=createSpotlight(bar,abort.signal);
  let target,hovered,drag,releaseTimer,point;
  const levels=[];
  const instructions=host.id==='app'?'左键拖动截图 · 右键引用文字 · ↑↓ 调整范围':'右键引用文字 · ↑↓ 调整范围';
  const hint=bar.querySelector('span');
  const resetDrag=()=>{
    clearTimeout(releaseTimer);
    drag?.range?.clear();
    drag=null;
  };
  const highlight=(el,special=null)=>{
    target=el;
    spotlight(el);
    const action=special && special===brand?'截取当前网页可见区域':special?.matches('.vt-stage,video')?'暂停并取帧':
      special?.matches('.resource,.packrow')?titleOf(special):special?.matches('#post-content')?'引用动态草稿':
      special?.matches(postTitle)?'引用整条动态':special?.matches(modTitle)?'引用整页 Mod 介绍':
      special?.matches(paragraphs)?'引用整段':special?.matches('img')?'引用图片':'';
    hint.textContent=instructions+(action?' · 单击'+action:'');
  };
  const hit=e=>{
    if(brand && brand.contains(e.target))return brand;
    const el=e.target.closest?.(selectors);
    return host.contains(el)&&!root.contains(el)?el:null;
  };
  const hover=e=>{
    point={x:e.clientX,y:e.clientY};
    const special=hit(e);
    const el=special && special===brand?brand:textTarget(e.target,host)||special;
    if(el!==hovered || !target){
      hovered=el;
      levels.length=0;
      highlight(el,special);
    }
  };
  // A newly mounted panel may still be fading in on the first pointer move.
  // Re-hit-test after layout changes even if the mouse has stayed still.
  const refresh=()=>{
    if(!point || drag)return;
    const {x,y}=point;
    const node=document.elementFromPoint(x,y);
    if(node)hover({target:node,clientX:x,clientY:y});
  };
  host.addEventListener('animationend',refresh,opts);
  window.addEventListener('scroll',refresh,opts);
  window.addEventListener('resize',refresh,opts);
  const close=()=>{
    abort.abort();
    resetDrag();
    bar.hidden=true;
    document.body.classList.remove('orb-picking');
  };
  let cancelled=false;
  const cancel=()=>{cancelled=true;close();onCancel()};
  function quoteElement(el){
    if(!el?.isConnected || !host.contains(el)){
      hint.textContent='这里没有可引用的文字，请换一个元素';
      return;
    }
    try{
      const text=elementText(el);
      if(!text){hint.textContent='这里没有可引用的文字，请换一个元素';return}
      const ref=textSelection(text);
      close();
      onSelect(ref);
    }catch(err){hint.textContent=err.message}
  }
  async function pick(el,quote=null,region=null){
    if(!el?.isConnected)return;
    // Snapshot the current layout before closing collapses expanded post text.
    const shot=region || el===brand ? pageSnapshot() : null;
    close();
    try{
      let ref;
      if(shot){
        const canvas=await shot;
        const image=region?canvasImage(canvas,canvas.width,canvas.height,region):canvas;
        ref={...attachment(image),pageShot:true,region:!!region,label:region?'网页截图 · 选区':'网页截图'};
        if(region)ref.data.cropped=true;
      }
      else if(el.matches('.vt-stage,video'))ref=await capture(el.matches('video')?el:el.querySelector('video'));
      else if(el.matches(modTitle))ref=resourceSelection(el.closest('.mp-page'),state);
      else if(el.matches(postText))ref=textSelection(quote??el.innerText);
      else if(quote || el.matches(paragraphs)){
        const text=quote || el.innerText.trim();
        if(!text)throw Error('请选择介绍里的文字。');
        ref=resourceSelection(el.closest('.mp-page,.resource'),state,text);
      }
      else if(el.matches('img'))ref=await capture(el);
      else if(el.matches('#post-content'))ref=draftSelection();
      else if(el.matches(postTitle)){
        const postId=el.closest('.journal-card').dataset.postId;
        const post=state.posts.find(p=>String(p.id)===postId);
        if(!post)throw Error('动态已更新，请重新选取。');
        ref={label:'动态 · '+(post.title||post.content).slice(0,24),icon:'mine',
          data:{kind:'post',title:(post.title||'').slice(0,80),text:post.content.slice(0,3000),tags:post.tags.slice(0,5)}};
      }else ref=resourceSelection(el,state);
      if(!cancelled)onSelect(ref);
    }catch(err){
      if(cancelled)return;
      toast(shot?'网页截图失败，请重试或手动粘贴截图。':
        err.name==='SecurityError'?'该媒体不允许读取画面。':err.message);
      onCancel();
    }
  }
  const stop=e=>{e.stopImmediatePropagation();e.preventDefault()};
  const finishDrag=()=>{
    if(!drag)return;
    const {el,quote,rect}=drag;
    resetDrag();
    if(rect){
      const {left,top,width,height}=rect;
      if(width<8 || height<8){
        highlight(null);
        hint.textContent='选区太小，请重新拖动';
        return;
      }
      const w=document.documentElement.clientWidth,h=innerHeight;
      return pick(host,null,[left/w,top/h,(left+width)/w,(top+height)/h]);
    }
    if(!el?.isConnected || quote==='' || (quote==null && !el.matches(paragraphs))){
      hint.textContent=instructions;
      return;
    }
    pick(el,quote);
  };
  const drawRegion=e=>{
    const x=Math.max(0,Math.min(document.documentElement.clientWidth,e.clientX));
    const y=Math.max(0,Math.min(innerHeight,e.clientY));
    const width=Math.abs(x-drag.x),height=Math.abs(y-drag.y);
    if(!drag.rect && Math.max(width,height)<5)return;
    // A cancelled drag must not click the button underneath on release.
    if(!drag.rect && e.buttons)host.setPointerCapture(e.pointerId);
    drag.rect={left:Math.min(x,drag.x),top:Math.min(y,drag.y),width,height};
    target=null;
    spotlight(null,drag.rect);
    hint.textContent=Math.round(width)+' × '+Math.round(height)+' · 松开截图';
  };
  window.addEventListener('pointerdown',e=>{
    if(bar.contains(e.target))return;
    stop(e);
    if(!e.isPrimary || drag)return;
    hover(e);
    if(e.button!==0)return;
    resetDrag();
    const area=e.target.closest?.(textAreas);
    if(area && host.contains(area) && (e.shiftKey || e.pointerType==='touch')){
      const el=e.target.closest(paragraphs) || area;
      drag={id:e.pointerId,el,range:startTextDrag(area,e)};
      area.setPointerCapture(e.pointerId);
      highlight(null);
      hint.textContent='松开引用所选文字';
    }else if(host.id==='app' && e.pointerType!=='touch'){
      drag={id:e.pointerId,x:e.clientX,y:e.clientY};
      e.target.setPointerCapture(e.pointerId);
    }
  },opts);
  window.addEventListener('pointermove',e=>{
    if(!drag)hover(e);
    else if(e.pointerId===drag.id){
      if(drag.range)drag.range.move(e);
      else drawRegion(e);
    }
  },opts);
  window.addEventListener('pointerup',e=>{
    if(!drag && bar.contains(e.target))return;
    stop(e);
    if(e.pointerId!==drag?.id)return;
    if(drag.range)drag.quote=drag.range.finish(e);
    else{
      drawRegion(e);
      if(!drag.rect){resetDrag();return}
    }
    // Consume the following click before restoring the page's normal actions.
    // Some touch devices don't dispatch a click after a drag.
    releaseTimer=setTimeout(finishDrag,80);
  },opts);
  window.addEventListener('pointercancel',()=>{resetDrag();highlight(null)},opts);
  window.addEventListener('wheel',e=>{if(drag)stop(e)}, {...opts,passive:false});
  for(const type of ['mousedown','mouseup','auxclick']){
    window.addEventListener(type,e=>{if(!bar.contains(e.target))stop(e)},opts);
  }
  window.addEventListener('contextmenu',e=>{
    stop(e);
    if(drag || bar.contains(e.target))return;
    hover(e);
    quoteElement(target);
  },opts);
  window.addEventListener('click',e=>{
    if(!drag && bar.contains(e.target))return;
    stop(e);
    if(drag)return finishDrag();
    const el=hit(e);
    if(el)pick(el);
    else if(e.pointerType==='touch')quoteElement(textTarget(e.target,host));
    else hint.textContent=instructions;
  },opts);
  window.addEventListener('keydown',e=>{
    if(e.key==='Escape'){stop(e);cancel();return}
    if(drag){stop(e);return}
    if(e.key==='Enter'&&target){
      stop(e);
      if(!e.shiftKey && (target===brand || target.matches(selectors)))pick(target);
      else quoteElement(target);
      return;
    }
    if(target && ['ArrowUp','ArrowDown'].includes(e.key)){
      stop(e);
      if(e.key==='ArrowUp'){
        const parent=target.parentElement;
        if(parent && parent!==host && host.contains(parent) && !parent.matches('#content,main') && canQuote(parent)){
          levels.push(target);
          highlight(parent);
        }
      }else if(levels.length)highlight(levels.pop());
      return;
    }
    if(['Tab','ArrowRight','ArrowDown','ArrowLeft','ArrowUp'].includes(e.key)){
      stop(e);
      const targets=[...host.querySelectorAll(selectors+','+keyboardElements)].filter(el=>
        !brand?.contains(el) && (el.matches('#post-content') || canQuote(el)));
      if(brand?.getClientRects().length)targets.push(brand);
      if(!targets.length)return;
      const back=e.shiftKey||['ArrowLeft','ArrowUp'].includes(e.key);
      const current=targets.indexOf(target);
      const index=current<0?(back?targets.length-1:0):(current+(back?-1:1)+targets.length)%targets.length;
      point=hovered=null;
      levels.length=0;
      targets[index].scrollIntoView({block:'center',behavior:'instant'});
      highlight(targets[index],targets[index]);
    }else if(!['PageDown','PageUp','Home','End'].includes(e.key))stop(e);
  },opts);
  bar.hidden=false;
  bar.querySelector('button').onclick=cancel;
  document.body.classList.add('orb-picking');
  hint.textContent=instructions;
  return cancel;
}
