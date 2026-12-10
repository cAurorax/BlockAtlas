import {analyzeVideoSource, fmtSec, normalizeBox} from './video-timeline.js';
const safe=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

function fmtVideoClock(sec){
 const n=Math.max(0,Number(sec)||0);
 const m=Math.floor(n/60);
 const s=(n%60).toFixed(1).padStart(4,'0');
 return `${String(m).padStart(2,'0')}:${s}`;
}

export async function visionView({api,navigate,toast}){
 const root=document.querySelector('#content'),status=await api('/vision/status');if(!root.isConnected)return;
 root.innerHTML=`<div class="page-head"><div><h1>画面找玩法</h1><p>拖拽、粘贴或选择截图 / 游戏录像（JPG、PNG、WebP、MP4、WebM），视频可定格抽帧并滚轮缩放框选想复现的效果。</p></div></div>
 <div class="lens-grid">
   <section class="panel lens-edit"><header><b id="lens-title">参考画面</b><label class="upload">选择图片或视频<input type="file" id="lens-file" aria-label="选择图片或视频" accept="image/png,image/jpeg,image/webp,video/mp4,video/webm"></label></header>
     <div class="canvaswrap"><canvas id="lens-canvas" aria-label="拖动框选画面区域"></canvas><div class="lens-drop-overlay" aria-hidden="true">松手导入图片（JPG / PNG / WebP）或视频（MP4 / WebM）</div></div>
     <div class="lens-video-bar" id="lens-video-bar" hidden>
       <button type="button" class="small" id="lens-vid-play">▶ 播放</button>
       <button type="button" class="small ghost" id="lens-vid-prev" title="后退 0.5 秒">-0.5s</button>
       <input type="range" class="mc-slider" id="lens-vid-seek" min="0" max="10" step="0.05" value="0" aria-label="视频抽帧进度">
       <button type="button" class="small ghost" id="lens-vid-next" title="前进 0.5 秒">+0.5s</button>
       <span class="lens-vid-clock" id="lens-vid-time">00:00.0 / 00:00.0</span>
       <button type="button" class="small" id="lens-vid-auto" title="自动抽取全片多帧并识别画面中的 Mod">🤖 自动扫描全片</button>
     </div>
     <div class="lens-controls"><span id="lens-size"></span><div class="lens-toolbar"><button type="button" class="small active" id="lens-mode-crop">框选</button><button type="button" class="small ghost" id="lens-mode-pan">拖动</button><button type="button" class="small ghost" id="lens-zoom-out" aria-label="缩小">−</button><span id="lens-zoom-label">100%</span><button type="button" class="small ghost" id="lens-zoom-in" aria-label="放大">＋</button><button type="button" class="small ghost" id="lens-zoom-fit">适应</button><button type="button" class="small ghost" id="full">使用全图</button></div></div>
     <p class="hint lens-tip">支持拖拽图片/视频到画布或 Ctrl+V 直接粘贴截图 · 滚轮缩放（50%–400%）· 按住空格或右键拖动可平移</p>
     <details class="lens-samples"><summary>换张样图</summary><div class="sample-row"><button data-sample="jei">配方界面</button><button data-sample="sodium">水下渲染</button></div></details>
   </section>
   <section class="panel lens-side"><h2>想找什么？</h2><label for="lens-q">补充描述（选填）</label><textarea id="lens-q" rows="3" maxlength="240" placeholder="比如：想在右侧看到合成配方"></textarea>
     <details class="lens-method"><summary id="lens-method-label">本地图库 + Modrinth 联网</summary>
       <label class="mode mc-switch-row"><span class="mc-switch"><input type="checkbox" id="lens-online" ${status.online?'':'disabled'}><i></i></span><span>使用在线视觉模型</span></label>
       <p class="hint" id="lens-method-hint"></p></details>
     <button id="lens-go">查找候选 Mod</button><div id="matches" aria-live="polite"></div>
   </section></div>`;
 const $=s=>root.querySelector(s),cv=$('#lens-canvas'),ctx=cv.getContext('2d'),editBox=$('.lens-edit');
 const videoBar=$('#lens-video-bar'),vidPlay=$('#lens-vid-play'),vidPrev=$('#lens-vid-prev'),vidNext=$('#lens-vid-next'),vidSeek=$('#lens-vid-seek'),vidTime=$('#lens-vid-time'),vidAuto=$('#lens-vid-auto');
 let file=null,source=null,srcW=0,srcH=0,box=[0,0,1,1],start=null,epoch=0,display=0;
 let zoom=1,panX=0,panY=0,tool='crop',spaceHeld=false,panDrag=null;
 let activeVideo=null,activeVideoUrl=null,rafId=0,frameCanvas=null,isVideoMode=false;

 function stopVideoRaf(){
  if(rafId){cancelAnimationFrame(rafId);rafId=0;}
 }
 function cleanupVideo(){
  stopVideoRaf();
  if(activeVideo){try{activeVideo.pause();activeVideo.removeAttribute('src');activeVideo.load();}catch{} activeVideo=null;}
  if(activeVideoUrl){URL.revokeObjectURL(activeVideoUrl);activeVideoUrl=null;}
  isVideoMode=false;
  frameCanvas=null;
  if(videoBar)videoBar.hidden=true;
 }
 function clampPan(){
  if(zoom<=1){panX=0;panY=0;return;}
  panX=Math.min(0,Math.max(cv.width*(1-zoom),panX));
  panY=Math.min(0,Math.max(cv.height*(1-zoom),panY));
 }
 function drawRect(){
  const w=cv.width*zoom,h=cv.height*zoom;
  if(zoom<=1)return {x:(cv.width-w)/2,y:(cv.height-h)/2,w,h};
  return {x:panX,y:panY,w,h};
 }
 function syncZoomUI(){
  const lbl=$('#lens-zoom-label');if(lbl)lbl.textContent=Math.round(zoom*100)+'%';
  const panActive=tool==='pan'||spaceHeld;
  cv.classList.toggle('is-pan',panActive);
  $('#lens-mode-crop')?.classList.toggle('active',tool==='crop');
  $('#lens-mode-crop')?.classList.toggle('ghost',tool!=='crop');
  $('#lens-mode-pan')?.classList.toggle('active',tool==='pan');
  $('#lens-mode-pan')?.classList.toggle('ghost',tool!=='pan');
 }
 function paint(){
  if(!source||!srcW||!srcH)return;
  ctx.clearRect(0,0,cv.width,cv.height);
  const r=drawRect();
  ctx.drawImage(source,r.x,r.y,r.w,r.h);
  const [bx1,by1,bx2,by2]=box;
  const sx=r.x+bx1*r.w,sy=r.y+by1*r.h,sw=(bx2-bx1)*r.w,sh=(by2-by1)*r.h;
  ctx.fillStyle='#0d181c80';
  ctx.beginPath();ctx.rect(r.x,r.y,r.w,r.h);ctx.rect(sx,sy,sw,sh);ctx.fill('evenodd');
  ctx.strokeStyle='#d8ff83';ctx.lineWidth=2.5;ctx.strokeRect(sx,sy,sw,sh);
  ctx.fillStyle='#d8ff83';
  for(const [cx,cy] of [[sx,sy],[sx+sw,sy],[sx,sy+sh],[sx+sw,sy+sh]]){ctx.fillRect(cx-3,cy-3,6,6);}
  $('#lens-size').textContent=Math.round((bx2-bx1)*srcW)+' × '+Math.round((by2-by1)*srcH)+' px';
  syncZoomUI();
 }
 function syncVideoBarUI(){
  if(!activeVideo||!isVideoMode)return;
  const dur=Number.isFinite(activeVideo.duration)&&activeVideo.duration>0?activeVideo.duration:0;
  const cur=Math.max(0,activeVideo.currentTime||0);
  if(vidSeek){
   vidSeek.max=String(dur||10);
   vidSeek.value=String(Math.min(dur||cur,cur));
   const pct=dur>0?Math.min(100,Math.max(0,(cur/dur)*100)):0;
   vidSeek.style.setProperty('--pct',pct.toFixed(1)+'%');
  }
  if(vidTime)vidTime.textContent=`${fmtVideoClock(cur)} / ${fmtVideoClock(dur)}`;
  if(vidPlay)vidPlay.textContent=activeVideo.paused?'▶ 播放':'⏸ 定格';
 }
 function captureVideoFrame(){
  if(!activeVideo||!frameCanvas||!activeVideo.videoWidth||!activeVideo.videoHeight)return;
  const fctx=frameCanvas.getContext('2d');
  fctx.drawImage(activeVideo,0,0,frameCanvas.width,frameCanvas.height);
  source=frameCanvas;
  paint();
  syncVideoBarUI();
 }
 function setZoom(next,clientX,clientY){
  if(!source)return;
  const rect=cv.getBoundingClientRect(),old=drawRect();
  const cx=clientX!=null?(clientX-rect.left)*cv.width/Math.max(1,rect.width):cv.width/2;
  const cy=clientY!=null?(clientY-rect.top)*cv.height/Math.max(1,rect.height):cv.height/2;
  const u=(cx-old.x)/Math.max(1,old.w),v=(cy-old.y)/Math.max(1,old.h);
  zoom=Math.min(4,Math.max(0.5,Math.round(next*100)/100));
  if(zoom<=1){panX=0;panY=0;}
  else{panX=cx-u*cv.width*zoom;panY=cy-v*cv.height*zoom;clampPan();}
  paint();
 }
 async function loadImage(blob){
  const id=++epoch;++display;$('#matches').textContent='';
  if(!blob||blob.size>8*1024*1024){toast('请使用 8 MB 以内的图片');return false}
  const link=URL.createObjectURL(blob);
  try{
   const next=new Image();next.src=link;await next.decode();
   if(id!==epoch)return false;
   cleanupVideo();
   source=next;srcW=next.naturalWidth;srcH=next.naturalHeight;file=blob;box=[0,0,1,1];zoom=1;panX=0;panY=0;
   cv.width=Math.min(srcW,1100);cv.height=Math.max(1,Math.round(cv.width*srcH/srcW));
   paint();
   return true;
  }catch{toast('无法读取图片，请选择 JPG、PNG 或 WebP');return false}finally{URL.revokeObjectURL(link)}
 }
 async function loadVideo(blob){
  const id=++epoch;++display;$('#matches').textContent='';
  if(!blob||blob.size>50*1024*1024){toast('请使用 50 MB 以内的视频（MP4 / WebM）');return false}
  cleanupVideo();
  const url=URL.createObjectURL(blob);
  const v=document.createElement('video');
  v.muted=true;v.playsInline=true;v.preload='auto';v.src=url;
  activeVideo=v;activeVideoUrl=url;isVideoMode=true;file=blob;
  try{
   await new Promise((resolve,reject)=>{
    v.addEventListener('loadedmetadata',resolve,{once:true});
    v.addEventListener('error',()=>reject(new Error('无法解码该视频文件')),{once:true});
   });
   if(id!==epoch||!cv.isConnected)return false;
   const vw=v.videoWidth||1280,vh=v.videoHeight||720;
   const targetW=Math.min(vw,1280);
   const targetH=Math.max(1,Math.round(targetW*vh/vw));
   frameCanvas=document.createElement('canvas');
   frameCanvas.width=targetW;frameCanvas.height=targetH;
   srcW=targetW;srcH=targetH;
   cv.width=Math.min(targetW,1100);cv.height=Math.max(1,Math.round(cv.width*targetH/targetW));
   box=[0,0,1,1];zoom=1;panX=0;panY=0;
   if(videoBar)videoBar.hidden=false;

   const initialTime=Number.isFinite(v.duration)&&v.duration>0?Math.min(0.5,v.duration*0.1):0;
   await new Promise((resolve)=>{
    let settled=false;
    const done=()=>{if(settled)return;settled=true;resolve();};
    v.addEventListener('seeked',done,{once:true});
    v.addEventListener('loadeddata',done,{once:true});
    setTimeout(done,900);
    try{v.currentTime=initialTime;}catch{done();}
   });
   if(id!==epoch||!cv.isConnected)return false;
   captureVideoFrame();

   v.addEventListener('seeked',()=>{if(v===activeVideo)captureVideoFrame();});
   v.addEventListener('ended',()=>{stopVideoRaf();if(v===activeVideo)captureVideoFrame();});
   v.addEventListener('pause',()=>{stopVideoRaf();if(v===activeVideo)captureVideoFrame();});
   v.addEventListener('play',()=>{
    stopVideoRaf();
    const step=()=>{
     if(v!==activeVideo||v.paused||v.ended||!cv.isConnected){stopVideoRaf();return;}
     captureVideoFrame();
     rafId=requestAnimationFrame(step);
    };
    rafId=requestAnimationFrame(step);
   });
   return true;
  }catch{
   cleanupVideo();file=null;
   toast('无法读取视频，请选择有效 MP4 或 WebM 文件');
   return false;
  }
 }
 async function loadMediaFile(f,titleText){
  if(!f)return;
  const isVid=/^video\/(mp4|webm)$/i.test(f.type)||/\.(mp4|webm)$/i.test(f.name||'');
  const isImg=/^image\/(png|jpeg|webp)$/i.test(f.type)||/\.(png|jpe?g|webp)$/i.test(f.name||'');
  if(isVid){
   const ok=await loadVideo(f);
   if(ok&&$('#lens-title')){$('#lens-title').textContent=titleText||f.name||'参考视频';toast('视频已载入，可拖动进度条定格任意一帧框选识别');}
   return;
  }
  if(isImg){
   const ok=await loadImage(f);
   if(ok&&$('#lens-title'))$('#lens-title').textContent=titleText||f.name||'参考画面';
   return;
  }
  toast('仅支持 JPG / PNG / WebP 图片或 MP4 / WebM 视频');
 }
 async function sample(k){try{const r=await fetch('/static/images/'+k+'-scene.jpg');if(!r.ok)throw Error();const blob=await r.blob();const ok=await loadImage(blob);if(ok)$('#lens-title').textContent='参考画面'}catch{toast('样图读取失败')}}
 function point(e){
  const a=cv.getBoundingClientRect(),r=drawRect();
  const cx=(e.clientX-a.left)*cv.width/Math.max(1,a.width),cy=(e.clientY-a.top)*cv.height/Math.max(1,a.height);
  return [Math.min(1,Math.max(0,(cx-r.x)/Math.max(1,r.w))),Math.min(1,Math.max(0,(cy-r.y)/Math.max(1,r.h)))];
 }
 cv.oncontextmenu=e=>{if(zoom>1||tool==='pan')e.preventDefault();};
 cv.onwheel=e=>{if(!source)return;e.preventDefault();setZoom(zoom*(e.deltaY<0?1.15:1/1.15),e.clientX,e.clientY);};
 cv.onpointerdown=e=>{
  if(!source)return;
  if(tool==='pan'||spaceHeld||e.button===1||e.button===2){
   panDrag={x:e.clientX,y:e.clientY,px:panX,py:panY};cv.setPointerCapture(e.pointerId);return;
  }
  start=point(e);cv.setPointerCapture(e.pointerId);
 };
 cv.onpointermove=e=>{
  if(panDrag){
   const a=cv.getBoundingClientRect();
   panX=panDrag.px+(e.clientX-panDrag.x)*cv.width/Math.max(1,a.width);
   panY=panDrag.py+(e.clientY-panDrag.y)*cv.height/Math.max(1,a.height);
   clampPan();paint();return;
  }
  if(!start)return;
  const [x,y]=point(e);
  box=[Math.min(x,start[0]),Math.min(y,start[1]),Math.max(x,start[0]),Math.max(y,start[1])];
  paint();
 };
 const endPointer=()=>{
  if(panDrag){panDrag=null;return;}
  if(!start)return;
  start=null;
  if((box[2]-box[0])*srcW<6||(box[3]-box[1])*srcH<6)box=[0,0,1,1];
  paint();++display;$('#matches').textContent='';
 };
 cv.onpointerup=cv.onpointercancel=endPointer;

 vidPlay?.addEventListener('click',()=>{
  if(!activeVideo)return;
  if(activeVideo.paused)activeVideo.play().catch(()=>{});
  else activeVideo.pause();
  syncVideoBarUI();
 });
 const seekVideoTo=(targetSec)=>{
  if(!activeVideo)return;
  if(!activeVideo.paused)activeVideo.pause();
  const dur=Number.isFinite(activeVideo.duration)&&activeVideo.duration>0?activeVideo.duration:0;
  const clamped=Math.min(Math.max(0,targetSec),dur||targetSec);
  try{activeVideo.currentTime=clamped;}catch{}
  syncVideoBarUI();
 };
 vidSeek?.addEventListener('input',()=>seekVideoTo(Number(vidSeek.value)||0));
 vidPrev?.addEventListener('click',()=>seekVideoTo((activeVideo?.currentTime||0)-0.5));
 vidNext?.addEventListener('click',()=>seekVideoTo((activeVideo?.currentTime||0)+0.5));
 vidAuto?.addEventListener('click',async()=>{
  if(!activeVideoUrl||!isVideoMode){toast('请先导入一段 MP4 / WebM 视频');return;}
  const dst=$('#matches'),id=++display;
  vidAuto.disabled=true;const orig=vidAuto.textContent;vidAuto.textContent='扫描中…';
  dst.textContent='正在抽取视频多帧画面并分析其中出现的 Mod…';
  try{
   const useOnline=Boolean($('#lens-online')?.checked);
   const out=await analyzeVideoSource(activeVideoUrl,{
    api,online:useOnline,maxFrames:8,
    onProgress:(c,t)=>{vidAuto.textContent=`扫描 ${c}/${t}`;}
   });
   if(id!==display||!dst.isConnected)return;
   const items=out?.markers||[];
   dst.innerHTML=`<div class="result-head"><b>${safe(out?.mode||'自动视频识别')}</b><small>抽样 ${out?.analyzed_frames||0} 帧</small></div>`+
    (items.length?items.map((m,idx)=>`<article><b>${safe(fmtSec(m.second))} · ${safe(m.title)} ${m.confidence?`<span class="badge-online">${Math.round(m.confidence*100)}%</span>`:''}</b><p>${safe(m.label||m.description)}</p><div class="lens-vid-match-actions"><button type="button" class="small ghost" data-vid-jump="${idx}">🎯 跳到此帧并框选</button><button type="button" class="small" data-lens-add="${safe(m.mod_slug)}">加入草稿</button></div></article>`).join(''):'<p>未在当前视频中检测到明显的 Mod 界面或特效特征（可在上方开启在线视觉模型，或手动定位一帧框选检索）。</p>');
   dst.querySelectorAll('[data-vid-jump]').forEach(b=>b.onclick=()=>{
    const m=items[Number(b.dataset.vidJump)];if(!m||!activeVideo)return;
    seekVideoTo(m.second);
    const nb=normalizeBox(m.box);
    if(nb){box=nb;paint();}
   });
   dst.querySelectorAll('[data-lens-add]').forEach(b=>b.onclick=async()=>{try{await api('/pack/action',{method:'POST',body:{op:'add',value:b.dataset.lensAdd}});navigate('bench')}catch(err){toast(err.message)}});
   if(items.length){
    seekVideoTo(items[0].second);
    const nb=normalizeBox(items[0].box);
    if(nb){box=nb;paint();}
   }
  }catch(err){if(id===display)dst.textContent=err.message;}
  finally{vidAuto.disabled=false;vidAuto.textContent=orig;}
 });

 $('#lens-mode-crop').onclick=()=>{tool='crop';syncZoomUI();};
 $('#lens-mode-pan').onclick=()=>{tool='pan';syncZoomUI();};
 $('#lens-zoom-out').onclick=()=>setZoom(zoom-0.25);
 $('#lens-zoom-in').onclick=()=>setZoom(zoom+0.25);
 $('#lens-zoom-fit').onclick=()=>{if(!source)return;zoom=1;panX=0;panY=0;paint();};
 $('#full').onclick=()=>{if(source){box=[0,0,1,1];paint();++display;$('#matches').textContent=''}};

 if(editBox){
  editBox.ondragenter=editBox.ondragover=e=>{e.preventDefault();editBox.classList.add('is-dragover');};
  editBox.ondragleave=e=>{if(!editBox.contains(e.relatedTarget))editBox.classList.remove('is-dragover');};
  editBox.ondrop=async e=>{
   e.preventDefault();editBox.classList.remove('is-dragover');
   const f=[...(e.dataTransfer?.files||[])].find(x=>/^(image\/(png|jpeg|webp)|video\/(mp4|webm))$/i.test(x.type)||/\.(png|jpe?g|webp|mp4|webm)$/i.test(x.name));
   if(!f){toast('请拖入 JPG / PNG / WebP 图片或 MP4 / WebM 视频');return;}
   await loadMediaFile(f);
  };
 }

 const onKeyDown=e=>{
  if(!cv.isConnected){document.removeEventListener('keydown',onKeyDown);cleanupVideo();return;}
  if(e.code==='Space'&&!e.target.closest('input,textarea,select,button')){e.preventDefault();if(!spaceHeld){spaceHeld=true;syncZoomUI();}}
 };
 const onKeyUp=e=>{
  if(!cv.isConnected){document.removeEventListener('keyup',onKeyUp);return;}
  if(e.code==='Space'&&spaceHeld){spaceHeld=false;syncZoomUI();}
 };
 const onPaste=async e=>{
  if(!cv.isConnected){document.removeEventListener('paste',onPaste);return;}
  if(e.target.closest('input,textarea')||document.querySelector('dialog[open]'))return;
  const imgItem=[...(e.clipboardData?.items||[])].find(it=>it.type.startsWith('image/'));
  const f=imgItem?.getAsFile();if(!f)return;
  e.preventDefault();await loadMediaFile(f,'剪贴板截图');toast('已粘贴剪贴板截图');
 };
 document.addEventListener('keydown',onKeyDown);
 document.addEventListener('keyup',onKeyUp);
 document.addEventListener('paste',onPaste);

 function syncMethodUI(){
  const useOnline=$('#lens-online')?.checked;
  $('#lens-method-label').textContent=useOnline?'在线视觉模型':'本地图库 + Modrinth 联网';
  const hint=useOnline
    ?'仅发送当前选区截图和描述给视觉模型，并自动搜 Modrinth。'
    :(status.online?'本地比对当前定格画面，补充描述可同步联网搜 Modrinth。':'未启用视觉模型，本地比对当前定格画面并按描述词联网搜 Modrinth。');
  $('#lens-method-hint').innerHTML=`${hint} <a href="#ai" class="ai-inline">${status.online?'模型设置':'配置视觉模型'}</a>`;
 }
 $('#lens-online').onchange=syncMethodUI;
 syncMethodUI();
 $('#lens-file').onchange=async e=>{const f=e.target.files[0];if(!f)return;await loadMediaFile(f);e.target.value='';};
 root.querySelectorAll('[data-sample]').forEach(b=>b.onclick=()=>sample(b.dataset.sample));
 $('#lens-go').onclick=async e=>{
  if(!file&&!isVideoMode)return;
  const btn=e.currentTarget,dst=$('#matches'),id=++display;btn.disabled=true;dst.textContent='正在比对所选画面…';
  try{
   let uploadBlob=file;
   if(isVideoMode&&frameCanvas){
    if(activeVideo&&!activeVideo.paused)activeVideo.pause();
    captureVideoFrame();
    uploadBlob=await new Promise((resolve)=>frameCanvas.toBlob((b)=>resolve(b),'image/jpeg',0.92));
    if(!uploadBlob){uploadBlob=await new Promise((resolve)=>frameCanvas.toBlob((b)=>resolve(b),'image/png'));}
   }
   const form=new FormData();form.append('image',uploadBlob,'frame.jpg');form.append('box',JSON.stringify(box));form.append('query',$('#lens-q').value);form.append('online',$('#lens-online').checked);form.append('cloud','true');
   const out=await api('/vision/search',{method:'POST',body:form});if(id!==display||!dst.isConnected)return;
   const renderCloudItems=(items)=>items.map(v=>`<article><b>${safe(v.title)} <span class="badge-online">MODRINTH 云端</span></b><p>${safe(v.description||'适配 1.20.1 / Fabric 客户端模组')}</p><a target="_blank" rel="noopener" href="${safe(v.source)}">Modrinth ↗</a> <button class="small" data-cloud-add="${safe(v.slug)}">＋ 加入草稿</button></article>`).join('');
   const bindCloudButtons=()=>{dst.querySelectorAll('[data-cloud-add]').forEach(b=>b.onclick=async()=>{const orig=b.textContent;b.disabled=true;b.textContent='解析依赖中…';try{const res=await api('/library/quick-add',{method:'POST',body:{slug:b.dataset.cloudAdd}});b.textContent='已加入 ✓';toast(res.auto_deps?.length?`已加入 ${res.added}（补齐依赖：${res.auto_deps.join('、')}）`:res.last)}catch(err){b.disabled=false;b.textContent=orig;toast(err.message)}});};
   const queriesHtml=out.suggested_queries?.length?`<div class="vision-queries">${out.suggested_queries.map(q=>`<button type="button" data-cloud-q="${safe(q)}">🌐 搜 ${safe(q)}</button>`).join('')}</div>`:'';
   const cloudHtml=(out.cloud_matches?.length||out.cloud_error)?`<div class="vision-cloud-block"><div class="vision-cloud-head"><b>Modrinth 云端扩展结果</b><small>自动补齐前置依赖</small></div><div id="vision-cloud-list">${out.cloud_error?`<p class="hint">${safe(out.cloud_error)}</p>`:renderCloudItems(out.cloud_matches||[])}</div></div>`:'<div id="vision-cloud-list"></div>';
   dst.innerHTML=`<div class="result-head"><b>${safe(out.mode)}</b><small>裁剪 ${out.crop.join(' × ')}</small></div>${out.mode==='在线视觉模型'?'<p>'+safe(out.observation)+'</p>':''}`+out.matches.map(v=>`<article><b>${safe(v.title)}</b><p>${safe(v.reason)}</p><a target="_blank" rel="noopener" href="${safe(v.source)}">核对版本 ↗</a> <button class="small" data-lens-add="${safe(v.slug)}">加入草稿</button></article>`).join('')+(out.matches.length||out.cloud_matches?.length?'':'<p>资源库没有足够相似的项目。试试缩小选区或补充文字。</p>')+queriesHtml+cloudHtml;
   dst.querySelectorAll('[data-lens-add]').forEach(b=>b.onclick=async()=>{try{await api('/pack/action',{method:'POST',body:{op:'add',value:b.dataset.lensAdd}});navigate('bench')}catch(err){toast(err.message)}});
   bindCloudButtons();
   dst.querySelectorAll('[data-cloud-q]').forEach(b=>b.onclick=async()=>{const cloudBox=$('#vision-cloud-list');if(!cloudBox)return;b.disabled=true;try{const res=await api('/vision/cloud-lookup?q='+encodeURIComponent(b.dataset.cloudQ));cloudBox.innerHTML=res.items?.length?renderCloudItems(res.items):'<p class="hint">Modrinth 暂无适配 1.20.1 / Fabric 的匹配结果。</p>';bindCloudButtons()}catch(err){toast(err.message)}finally{b.disabled=false}});
  }catch(err){if(id===display)dst.textContent=err.message}finally{btn.disabled=false}
 };
 await sample('jei');
}
