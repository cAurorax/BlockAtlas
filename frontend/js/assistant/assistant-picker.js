// Right-click references containing media require a local preview before attaching.
import {pageSnapshot} from './page-snapshot.js';
import {canvasImage} from './assistant-image.js';
import {reviewCapture} from './capture-review.js';
import {imageReference, maxImages, reviewImages} from './image-attachments.js';
import {canQuote, createSpotlight, elementContent, keyboardElements, textTarget} from './element-picker.js';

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

async function attachment(canvas,signal,{second,pageShot,region}={}){
  const result=await reviewCapture(canvas,{signal,pageShot,region});
  if(!result)return null;
  const {image,sizeLabel,cropped}=result;
  const frame=second!==undefined;
  const data={kind:frame?'frame':'image',image};
  if(frame)data.second=Math.round(second*1000)/1000;
  if(cropped)data.cropped=true;
  const title=pageShot?'网页截图':frame?clock(second):'图片';
  const label=title+(cropped?' · 选区':frame?' · 原始帧':'');
  return {label,data,pageShot,thumb:image,sizeLabel,icon:frame?'video':'shot'};
}

async function sourceCanvas(source){
  if(source instanceof HTMLCanvasElement)
    return canvasImage(source,source.width,source.height);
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
    return canvasImage(source,source.videoWidth,source.videoHeight);
  }
  if(source instanceof HTMLImageElement){
    await source.decode();
    return canvasImage(source,source.naturalWidth,source.naturalHeight);
  }
  if(source instanceof Element){
    // CSS and SVG artwork has no native image bitmap. Isolate just this node.
    const rect=source.getBoundingClientRect(),w=document.documentElement.clientWidth,h=innerHeight;
    const box=[Math.max(0,rect.left/w),Math.max(0,rect.top/h),Math.min(1,rect.right/w),Math.min(1,rect.bottom/h)];
    const canvas=await pageSnapshot(source);
    return canvasImage(canvas,canvas.width,canvas.height,box);
  }
  if(!source||!/^image\/(png|jpeg|webp)$/.test(source.type)||source.size>32*1024*1024)
    throw Error('请选择 32 MB 内的 JPG、PNG 或 WebP 图片。');
  const bitmap=await createImageBitmap(source);
  try{return canvasImage(bitmap,bitmap.width,bitmap.height)}
  finally{bitmap.close()}
}

async function capture(source,signal){
  const canvas=await sourceCanvas(source);
  return attachment(canvas,signal,{second:source instanceof HTMLVideoElement?source.currentTime:undefined});
}

export async function captureImages(sources,signal,text='',limit=maxImages){
  if(sources.length===1){
    const ref=await capture(sources[0],signal);
    if(ref && text){
      ref.data.text=text;
      ref.label+=' · 引用 '+[...text].length+' 字';
    }
    return ref;
  }
  const items=await reviewImages(sources,sourceCanvas,signal,text,limit);
  if(!items)return null;
  return items.length?imageReference(items,text):textSelection(text);
}

const modTitle='.mp-hero h1';
const postTitle='.journal-card h3.post-text';
const postText='.journal-card .post-excerpt,.journal-card .journal-copy > p';
const textAreas=[postText,'.mp-prose[data-ready],.mp-desc,.resource[data-kind="mod"] > p'].join(',');
const paragraphs=[postText,'.mp-prose[data-ready] :is(p,li,h1,h2,h3,h4,h5,h6,pre,summary,tr,blockquote),.mp-desc,.resource[data-kind="mod"] > p'].join(',');
const selectors=[paragraphs,modTitle,postTitle,'#post-content,.vt-stage,#previews video,#previews img,.resource,.packrow,.journal-card video,.journal-card img[data-photo]'].join(',');

// The feed only mounts the first photo of an album. Expand the +N cover
// when the player selects the photo group or the whole post, never a lone img.
function postAlbum(el,state){
  if(!el.matches('.journal-card,.post-thumb'))return;
  const card=el.closest('.journal-card');
  const cover=card?.querySelector('img[data-photo]');
  if(!cover || !canQuote(cover))return;
  const post=state.posts.find(item=>String(item.id)===card.dataset.postId);
  const photos=post?.media;
  if(!photos?.length || photos.some(item=>item.kind!=='image') || photos[0].url!==cover.dataset.photo)return;
  const displayed=[...card.querySelectorAll('img[data-photo]')];
  if(displayed.some(img=>!canQuote(img)))return;
  return {
    text:el===card?[post.title,post.content].filter(Boolean).join('\n'):'',
    media:photos.map(({url})=>{
      const existing=displayed.find(img=>img.dataset.photo===url);
      if(existing)return existing;
      const image=new Image();
      image.src=url;
      return image;
    }),
  };
}

export function startPicking({root,state,onSelect,onCancel,toast,imageUnsupported}){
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
  const instructions=host.id==='app'?'左键拖动截图 · 右键引用图文 · ↑↓ 调整范围':'右键引用图文 · ↑↓ 调整范围';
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
  const review=new AbortController();
  const cancel=()=>{review.abort();close();onCancel()};
  async function quoteElement(el,textOnly=false){
    if(!el?.isConnected || !host.contains(el) || !canQuote(el)){
      hint.textContent='这里没有可引用的内容，请换一个元素';
      return;
    }
    let textRef,media;
    try{
      const content=postAlbum(el,state)||elementContent(el);
      media=content.media;
      if(content.text)textRef=textSelection(content.text);
    }catch(err){hint.textContent=err.message;return}
    if(textOnly && !textRef){hint.textContent='这里没有文字，右键可以引用画面';return}
    if(textRef && (textOnly || !media.length || imageUnsupported())){
      close();
      if(!textOnly && media.length)textRef.notice='当前模型不支持图片，仅引用文字';
      onSelect(textRef);
      return;
    }
    if(media.length>maxImages){
      hint.textContent=`选中了 ${media.length} 张图片，每次最多 ${maxImages} 张，请缩小选区`;
      return;
    }
    // Read geometry before leaving picking mode changes the page layout.
    const pending=captureImages(media.length?media:[el],review.signal,textRef?.data.text);
    close();
    try{
      const ref=await pending;
      if(review.signal.aborted)return;
      if(!ref)return onCancel();
      onSelect(ref);
    }catch(err){
      if(review.signal.aborted)return;
      if(textRef)onSelect({...textRef,notice:'无法读取画面，仅引用文字'});
      else{
        toast(err.name==='SecurityError'?'该媒体不允许读取画面。':'无法读取选中画面，请尝试拖动截图。');
        onCancel();
      }
    }
  }
  async function pick(el,quote=null,region=null){
    if(!el?.isConnected)return;
    // Snapshot the current layout before closing collapses expanded post text.
    const shot=region || el===brand ? pageSnapshot() : null;
    close();
    try{
      let ref;
      if(shot)ref=await attachment(await shot,review.signal,{pageShot:true,region});
      else if(el.matches('.vt-stage,video'))ref=await capture(el.matches('video')?el:el.querySelector('video'),review.signal);
      else if(el.matches(modTitle))ref=resourceSelection(el.closest('.mp-page'),state);
      else if(el.matches(postText))ref=textSelection(quote??el.innerText);
      else if(quote || el.matches(paragraphs)){
        const text=quote || el.innerText.trim();
        if(!text)throw Error('请选择介绍里的文字。');
        ref=resourceSelection(el.closest('.mp-page,.resource'),state,text);
      }
      else if(el.matches('img'))ref=await capture(el,review.signal);
      else if(el.matches('#post-content'))ref=draftSelection();
      else if(el.matches(postTitle)){
        const postId=el.closest('.journal-card').dataset.postId;
        const post=state.posts.find(p=>String(p.id)===postId);
        if(!post)throw Error('动态已更新，请重新选取。');
        ref={label:'动态 · '+(post.title||post.content).slice(0,24),icon:'mine',
          data:{kind:'post',title:(post.title||'').slice(0,80),text:post.content.slice(0,3000),tags:post.tags.slice(0,5)}};
      }else ref=resourceSelection(el,state);
      if(!review.signal.aborted){if(ref)onSelect(ref);else onCancel()}
    }catch(err){
      if(review.signal.aborted)return;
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
    hint.textContent=Math.round(width)+' × '+Math.round(height)+' · 松开调整选区';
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
      else quoteElement(target,e.shiftKey);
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
