// Page capture is opt-in via the player brand. Other targets remain scoped to their own content.
import {pageSnapshot} from './page-snapshot.js';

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

function canvasImage(source,w,h,box){
  const [x,y,r,b]=box||[0,0,1,1];
  const width=Math.round((r-x)*w), height=Math.round((b-y)*h);
  if(Math.min(width,height)<6)throw Error('画面还未就绪，或选区太小。');
  const canvas=document.createElement('canvas');
  const scale=Math.min(1,1600/Math.max(width,height));
  canvas.width=Math.round(width*scale);canvas.height=Math.round(height*scale);
  const ctx=canvas.getContext('2d');
  // drawImage(video) samples the decoded frame, independent of controls, poster,
  // DOM overlays, pause badges, CSS filters and screen scale.
  ctx.drawImage(source,Math.round(x*w),Math.round(y*h),width,height,0,0,canvas.width,canvas.height);
  return canvas;
}
function attachment(original,second,video){
  const frame=second!==undefined;
  const label=frame?clock(second)+' · 原始帧':'图片';
  const data={kind:frame?'frame':'image',image:original.toDataURL('image/jpeg',.92)};
  if(frame)data.second=Math.round(second*1000)/1000;
  return {label,data,original,video,thumb:data.image,icon:frame?'video':'shot'};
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
  if(!source||!/^image\/(png|jpeg|webp)$/.test(source.type)||source.size>8*1024*1024)
    throw Error('请选择 8 MB 内的 JPG、PNG 或 WebP 图片。');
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
      if(ref.pageShot){next.pageShot=true;next.label=box?'网页截图 · 选区':'网页截图'}
      else if(box){next.label=next.label.replace('原始帧','选区').replace('图片','图片选区')}
      if(box)next.data.cropped=true;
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
  const host=editor()||document.fullscreenElement||$('#content');
  const bar=root.querySelector('.orb-pick-bar');
  const targets=[...host.querySelectorAll(selectors)].filter(el=>el.getClientRects().length);
  const brand=document.fullscreenElement||$('#modal[open]')?null:$('#app .rail-head .brand');
  if(brand?.getClientRects().length)targets.push(brand);
  if(!targets.length){toast('当前页面没有可选的资源、帖子或画面。');onCancel();return ()=>{}}
  const abort=new AbortController();
  const opts={capture:true,signal:abort.signal};
  let target,outline,index=-1,drag,releaseTimer;
  const instructions=host.querySelector('.mp-page')?'拖动选文字，点段落引用整段，点 Mod 标题选整页':
    host.querySelector('.journal-card')?'拖动选择正文，点标题引用整条动态':brand?'选取内容，点左上角方块工坊截图':'选择页面内容';
  const hint=bar.querySelector('span');
  const resetDrag=()=>{
    clearTimeout(releaseTimer);
    drag?.range.clear();
    drag=null;
  };
  const highlight=el=>{
    if(target===el)return;
    outline?.classList.remove('orb-highlight');
    target=el;
    outline=el?.matches(postTitle)?el.closest('.journal-card'):el;
    outline?.classList.add('orb-highlight');
    const name=el?.matches('.vt-stage,video')?'暂停并取帧':el?.matches('.resource,.mp-page,.packrow')?titleOf(el):
      el?.matches('#post-content')?'选取动态正文':el?.matches(postTitle)?'引用整条动态':el?'选取图片':'选择页面内容';
    hint.textContent=el && el===brand?'截取当前网页可见区域':el?.matches(modTitle)?'引用整页 Mod 介绍':el?.matches(paragraphs)?'拖动选择多行，单击引用整段':el?name:instructions;
  };
  const hit=e=>{
    if(brand && brand.contains(e.target))return brand;
    const el=e.target.closest?.(selectors);
    return host.contains(el)&&!root.contains(el)?el:null;
  };
  const close=()=>{
    abort.abort();
    resetDrag();
    bar.hidden=true;highlight(null);
    document.body.classList.remove('orb-picking');
  };
  let cancelled=false;
  const cancel=()=>{cancelled=true;close();onCancel()};
  async function pick(el,quote=null){
    if(!el?.isConnected)return;
    close();
    try{
      let ref;
      if(el===brand){
        const canvas=await pageSnapshot();
        ref={...attachment(canvas),pageShot:true,label:'网页截图'};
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
      toast(el===brand?'网页截图失败，请重试或手动粘贴截图。':
        err.name==='SecurityError'?'该媒体不允许读取画面。':err.message);
      onCancel();
    }
  }
  const stop=e=>{e.stopImmediatePropagation();e.preventDefault()};
  const finishText=()=>{
    if(!drag)return;
    const {el,quote}=drag;
    resetDrag();
    if(!el?.isConnected || quote==='' || (quote==null && !el.matches(paragraphs))){
      hint.textContent=instructions;
      return;
    }
    pick(el,quote);
  };
  window.addEventListener('pointerdown',e=>{
    if(bar.contains(e.target))return;
    stop(e);
    const area=e.target.closest?.(textAreas);
    if(!area || !host.contains(area) || e.button!==0 || !e.isPrimary){
      highlight(hit(e));
      return;
    }
    resetDrag();
    const el=e.target.closest(paragraphs) || area;
    drag={id:e.pointerId,el,range:startTextDrag(area,e)};
    area.setPointerCapture(e.pointerId);
    highlight(null);
    hint.textContent='松开引用所选文字';
  },opts);
  window.addEventListener('pointermove',e=>{
    if(!drag)highlight(hit(e));
    else if(e.pointerId===drag.id)drag.range.move(e);
  },opts);
  window.addEventListener('pointerup',e=>{
    if(!drag && bar.contains(e.target))return;
    stop(e);
    if(e.pointerId!==drag?.id)return;
    drag.quote=drag.range.finish(e);
    // Consume the following click before restoring the page's normal actions.
    // Some touch devices don't dispatch a click after a drag.
    releaseTimer=setTimeout(finishText,80);
  },opts);
  window.addEventListener('pointercancel',resetDrag,opts);
  for(const type of ['mousedown','mouseup','auxclick','contextmenu']){
    window.addEventListener(type,e=>{if(!bar.contains(e.target))stop(e)},opts);
  }
  window.addEventListener('click',e=>{
    if(bar.contains(e.target))return;
    stop(e);
    if(drag)return finishText();
    const el=hit(e);
    if(el)pick(el);
    else hint.textContent=instructions;
  },opts);
  window.addEventListener('keydown',e=>{
    if(e.key==='Escape'){stop(e);cancel();return}
    if(e.key==='Enter'&&target){stop(e);pick(target);return}
    if(['Tab','ArrowRight','ArrowDown','ArrowLeft','ArrowUp'].includes(e.key)){
      stop(e);
      const back=e.shiftKey||['ArrowLeft','ArrowUp'].includes(e.key);
      index=index<0?(back?targets.length-1:0):(index+(back?-1:1)+targets.length)%targets.length;
      targets[index].scrollIntoView({block:'center',behavior:'instant'});
      highlight(targets[index]);
    }else if(!['PageDown','PageUp','Home','End'].includes(e.key))stop(e);
  },opts);
  bar.hidden=false;
  bar.querySelector('button').onclick=cancel;
  document.body.classList.add('orb-picking');
  hint.textContent=instructions;
  return cancel;
}
