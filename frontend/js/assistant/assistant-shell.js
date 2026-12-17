import {item} from '../shared/items.js';

export const glyphs={
  usage:'M3 3v18h18M8 16v-5m5 5V5m5 11V8',
  refresh:'M20 11a8 8 0 1 0-2 7M20 4v7h-7',
  history:'M3 10a9 9 0 1 1 2 8M3 4v6h6M12 7v5l4 2', new:'M12 4v16M4 12h16',
  max:'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5',
  min:'M4 9h5V4m6 0v5h5m0 6h-5v5m-6 0v-5H4',hide:'M4 12h16',
  pick:'M3 8V3h5m8 0h5v5m0 8v5h-5m-8 0H3v-5m5-4h8m-4-4v8',
  net:'M2 12h20M12 2a10 10 0 1 0 .01 0M12 2c-6 5-6 15 0 20 6-5 6-15 0-20',
  back:'M20 12H4m7-7-7 7 7 7',close:'M5 5l14 14M19 5 5 19',
};
export const svg=key=>`<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="${glyphs[key]}"/></svg>`;
export const control=(id,key,label)=>`<button type="button" id="${id}" class="orb-icon ghost" aria-label="${label}" title="${label}">${glyphs[key]?svg(key):item(key,18)}</button>`;

// Persistent sibling of the router. Inside a native modal only descendants
// can receive input. Move the same nodes to retain active streams and drafts.
export function createShell({title,buttons='',body,modal,onOpen,onHide,onContext,onMaximize}){
  const root=document.createElement('div');
  root.id='assistant-root';
  root.innerHTML=`<button type="button" id="orb-open" aria-expanded="false" aria-controls="assistant-window" aria-label="打开${title}" title="${title}">${item('book',36)}</button>
    <section id="assistant-window" aria-label="${title}" role="dialog" hidden>
      <header class="orb-head" title="拖动标题栏移动窗口"><strong>${item('ai',23)}<span>${title}</span></strong>
        ${buttons}${control('orb-max','max','放大窗口')}${control('orb-hide','hide','收起助手')}</header>
      ${body}
      ${['n','s','e','w','nw','ne','sw','se'].map(edge=>
        `<div class="orb-resizer" data-edge="${edge}" aria-hidden="true" title="拖动调整窗口大小"></div>`).join('')}
    </section>
    <div class="orb-pick-bar" role="status" hidden>${svg('pick')}<span>选择页面内容</span><button type="button" class="small ghost">取消 · Esc</button></div>`;
  const $=s=>root.querySelector(s), orb=$('#orb-open'), panel=$('#assistant-window');
  const controller=new AbortController(), signal=controller.signal;
  const size=58;
  root.style.setProperty('--orb-size',size+'px');
  const head=$('.orb-head');
  const clamp=(value,limit)=>Math.max(0,Math.min(value,limit));
  let ball, position, expandedPosition, drag, suppress=false;
  const expanded=()=>panel.classList.contains('orb-large');
  const placePanel=point=>{
    if(expanded())expandedPosition=point;
    else position=point;
  };
  function layout(){
    const width=root.clientWidth, height=root.clientHeight;
    if(!width||!height)return;
    const gap=innerWidth<600?12:20;
    const x=ball?clamp(ball.x*(width-size),width-size):width-size-gap;
    const y=ball?clamp(ball.y*(height-size),height-size):height-size-gap;
    root.style.setProperty('--orb-gap',gap+'px');
    root.style.setProperty('--orb-x',x+'px');
    root.style.setProperty('--orb-y',y+'px');
    const anchor=expanded()?expandedPosition:position;
    if(!panel.hidden&&panel.offsetWidth){
      const w=panel.offsetWidth,h=panel.offsetHeight;
      const usableHeight=height-(root.closest('.vt-player:fullscreen')&&innerHeight>550&&innerWidth>590?92:0);
      // A manually positioned window has its own origin, independent of the book.
      if(anchor){
        // CSS also clamps during rotation, before ResizeObserver runs.
        panel.style.left=`clamp(0px,${anchor.x}px,100% - var(--panel-width))`;
        panel.style.top=`clamp(0px,${anchor.y}px,100% - var(--panel-height) - ${height-usableHeight}px)`;
      }else{
        panel.style.removeProperty('left');
        panel.style.removeProperty('top');
      }
      // Leave a reachable book next to the window after a free drop.
      if(!anchor){
        root.dataset.side=x+size/2<width/2?'left':'right';
        const left=panel.offsetLeft, top=panel.offsetTop;
        if(x<left+w && x+size>left && y<top+h && y+size>top){
          if(x+size+10+w<=width)panel.style.left=x+size+10+'px';
          else if(x>=w+10)panel.style.left=x-w-10+'px';
          else if(y>=h+10)panel.style.top=y-h-10+'px';
          else if(y+size+10+h<=usableHeight)panel.style.top=y+size+10+'px';
        }
      }
      if(drag?.mode!=='resize')root.dataset.side=panel.offsetLeft+w/2<width/2?'left':'right';
    }
  }
  function setBook(unread){
    if(orb.hasAttribute('data-unread')!==unread){
      orb.toggleAttribute('data-unread',unread);
      orb.innerHTML=item(unread?'ai':'book',36);
    }
    orb.title=unread?title+' · 有新回复':title;
    orb.setAttribute('aria-label',(panel.hidden?'打开':'收起')+orb.title);
  }
  function notify(){if(panel.hidden)setBook(true)}
  function show(focus=true){
    panel.hidden=false;
    orb.setAttribute('aria-expanded','true');
    setBook(false);
    layout();
    return onOpen?.(focus);
  }
  function hide(restore=true){
    if(panel.hidden)return;
    panel.hidden=true;
    orb.setAttribute('aria-expanded','false');
    setBook(false);
    onHide?.();
    if(restore)orb.focus({preventScroll:true});
  }
  function attach(){
    const inModal=modal?.open&&modal.querySelector('#post-form, #lv-log-wrap');
    const player=document.fullscreenElement?.closest('.vt-player');
    // A quote can open the assistant inside another top-layer dialog.
    const parent=root.closest('dialog[open]')||(inModal?modal:player||document.body);
    if(root.parentElement!==parent)parent.append(root);
    layout();onContext?.();
  }
  const observer=new MutationObserver(attach);
  if(modal)observer.observe(modal,{childList:true,attributes:true,attributeFilter:['open']});
  document.body.append(root);
  document.addEventListener('fullscreenchange',attach,{signal});
  layout();
  const bounds=new ResizeObserver(layout);
  bounds.observe(root);
  bounds.observe(panel);
  window.addEventListener('resize',layout,{signal});

  function draggable(handle,mode){
    const edge=handle.dataset.edge;
    handle.onpointerdown=e=>{
      if(e.button!==0||!e.isPrimary||drag)return;
      if(mode==='window'&&e.target.closest('button,input,a,select,textarea'))return;
      e.preventDefault();
      if(mode==='ball')suppress=false;
      const node=mode==='ball'?orb:panel;
      const heightVar=matchMedia('(max-width:590px)').matches?'--orb-sheet-h':'--orb-h';
      drag={mode,id:e.pointerId,x:e.clientX,y:e.clientY,left:node.offsetLeft,top:node.offsetTop,
        w:node.offsetWidth,h:node.offsetHeight,heightVar,
        sidebar:parseFloat(getComputedStyle(panel).getPropertyValue('--sidebar-extra'))||0,
        ball,position,expandedPosition,oldWidth:panel.style.getPropertyValue('--orb-w'),
        oldHeight:panel.style.getPropertyValue(heightVar)};
      handle.setPointerCapture(e.pointerId);
    };
    handle.onpointermove=e=>{
      if(!drag||drag.id!==e.pointerId)return;
      const dx=e.clientX-drag.x, dy=e.clientY-drag.y;
      if(!drag.moved&&Math.hypot(dx,dy)<5)return;
      drag.moved=true;
      root.dataset.dragging=mode;
      const w=root.clientWidth,h=root.clientHeight;
      if(mode==='ball'){
        suppress=true;
        if(!panel.hidden)placePanel({x:panel.offsetLeft,y:panel.offsetTop});
        ball={x:clamp((drag.left+dx)/Math.max(1,w-size),1),
              y:clamp((drag.top+dy)/Math.max(1,h-size),1)};
      }else if(mode==='window'){
        placePanel({x:clamp(drag.left+dx,w-drag.w),y:clamp(drag.top+dy,h-drag.h)});
      }else{
        const west=edge.includes('w'), north=edge.includes('n');
        if(west||edge.includes('e')){
          const available=west?drag.left+drag.w:w-drag.left;
          const width=Math.min(available,drag.w+(west?-dx:dx));
          panel.style.setProperty('--orb-w',Math.max(345,width-drag.sidebar)+'px');
        }
        if(north||edge.includes('s')){
          const available=north?drag.top+drag.h:h-drag.top;
          const height=Math.min(available,drag.h+(north?-dy:dy));
          panel.style.setProperty(drag.heightVar,Math.max(360,height)+'px');
        }
        // Anchor the opposite edges using the actual size after CSS viewport limits.
        placePanel({x:drag.left+(west?drag.w-panel.offsetWidth:0),
                    y:drag.top+(north?drag.h-panel.offsetHeight:0)});
      }
      layout();
    };
    handle.onpointerup=handle.onpointercancel=handle.onlostpointercapture=e=>{
      if(!drag||drag.mode!==mode||e.pointerId&&e.pointerId!==drag.id)return;
      if(e.type!=='pointerup'){
        ({ball,position,expandedPosition}=drag);
        panel.style.setProperty('--orb-w',drag.oldWidth);
        panel.style.setProperty(drag.heightVar,drag.oldHeight);
      }
      // After a quick swipe Edge can omit the next synthesized click. Handle
      // a stationary touch on release, and ignore its click if one does arrive.
      const tapped=mode==='ball'&&e.type==='pointerup'&&e.pointerType==='touch'&&!drag.moved;
      drag=null;
      delete root.dataset.dragging;
      if(tapped){
        suppress=true;
        togglePanel();
      }else layout();
    };
  }
  draggable(orb,'ball');
  draggable(head,'window');
  panel.querySelectorAll('.orb-resizer').forEach(handle=>draggable(handle,'resize'));
  function togglePanel(){panel.hidden?show():hide()}
  orb.onclick=e=>{
    if(suppress&&e.detail){suppress=false;return}
    togglePanel();
  };
  $('#orb-hide').onclick=()=>hide();
  $('#orb-max').onclick=e=>{
    const full=panel.classList.toggle('orb-large');
    e.currentTarget.innerHTML=svg(full?'min':'max');
    e.currentTarget.title=full?'还原窗口':'放大窗口';
    e.currentTarget.setAttribute('aria-label',e.currentTarget.title);
    onMaximize?.(full);
    layout();
  };
  window.addEventListener('keydown',e=>{
    if(e.key!=='Escape'||panel.hidden||root.classList.contains('is-picking'))return;
    if(document.getElementById('orb-quote-menu'))return;
    if([...document.querySelectorAll('dialog[open]')].some(el=>!el.contains(root)))return;
    if(root.querySelector('[data-escape]:not([hidden])')){
      root.querySelector('[data-escape]:not([hidden])').click();
    }else hide();
    e.preventDefault();e.stopImmediatePropagation();
  },{capture:true,signal});
  return {root,$,panel,show,hide,attach,signal,notify,
    destroy(){controller.abort();observer.disconnect();bounds.disconnect();root.remove()}};
}
