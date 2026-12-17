const esc = (s) =>
  String(s ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[ch]));

export function fmtSec(sec) {
  const n = Math.max(0, Math.floor(Number(sec) || 0));
  const m = Math.floor(n / 60);
  const s = n % 60;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

const paths={
  play:'M4 2h2v1h2v1h2v1h2v1h2v4h-2v1h-2v1H8v1H6v1H4z',
  pause:'M3 2h4v12H3zm6 0h4v12H9z',
  sound:'M1 6h3l5-4v12l-5-4H1zm10-2h2v2h-2zm2 2h2v4h-2zm-2 4h2v2h-2z',
  mute:'M1 6h3l5-4v12l-5-4H1zm9-1h2v2h-2zm4 0h2v2h-2zm-2 2h2v2h-2zm-2 2h2v2h-2zm4 0h2v2h-2z',
  full:'M1 1h6v2H3v4H1zm8 0h6v6h-2V3H9zM1 9h2v4h4v2H1zm12 0h2v6H9v-2h4z',
  exit:'M5 1h2v6H1V5h4zm4 0h2v4h4v2H9zM1 9h6v6H5v-4H1zm8 0h6v2h-4v4H9z',
};
const transport=key=>`<svg viewBox="0 0 16 16" width="16" height="16" shape-rendering="crispEdges" fill="currentColor" aria-hidden="true"><path d="${paths[key]}"/></svg>`;
function control(button,key,title){
  if(button.dataset.symbol===key)return;
  button.dataset.symbol=key;
  button.innerHTML=transport(key);
  button.title=title;
  button.setAttribute('aria-label',title);
}
export function videoTimelineMarkup(videoUrl,{detail=false,poster=''}={}){
  return `<div class="vt-player${detail?' is-detail':''}">
    <div class="vt-stage">
      <video playsinline preload="metadata" src="${esc(videoUrl)}" ${poster?`poster="${esc(poster)}"`:''}></video>
      <button type="button" class="vt-big-play" aria-label="播放视频">${transport('play')}</button>
    </div>
    <div class="vt-rail">
      <button type="button" class="vt-ctl-btn vt-play-btn"></button>
      <div class="vt-track">
        <div class="vt-meter" aria-hidden="true"><i class="vt-progress"></i><i class="vt-locator"></i></div>
        <input type="range" min="0" max="1" step="0.01" value="0" disabled aria-label="视频进度">
      </div>
      <span class="vt-clock"><b class="vt-cur">00:00</b> / <span class="vt-dur">00:00</span></span>
      <button type="button" class="vt-ctl-btn vt-mute-btn"></button>
      <div class="vt-volume">
        <div class="vt-dust" aria-hidden="true"><i></i></div>
        <input type="range" min="0" max="100" step="1" value="100" aria-label="视频音量">
        <output aria-hidden="true"></output>
      </div>
      <button type="button" class="vt-ctl-btn vt-fs-btn"></button>
    </div>
  </div>`;
}

export function mountVideoTimelines(root,{toast}){
  for(const player of root.querySelectorAll('.vt-player:not([data-mounted])')){
    player.dataset.mounted='true';
    const q=selector=>player.querySelector(selector);
    const video=q('.vt-stage video'),play=q('.vt-play-btn'),big=q('.vt-big-play');
    const mute=q('.vt-mute-btn'),fs=q('.vt-fs-btn'),range=q('.vt-track input');
    const volume=q('.vt-volume input'),level=q('.vt-volume output');
    let audible=video.volume||1;
    const paintVolume=()=>{
      if(video.volume>0)audible=video.volume;
      const value=video.muted?0:Math.round(video.volume*100);
      const label=value+'%';
      volume.value=String(value);
      volume.setAttribute('aria-valuetext',label);
      volume.parentElement.style.setProperty('--power',label);
      volume.parentElement.classList.toggle('silent',!value);
      level.value=label;
      control(mute,value?'sound':'mute',value?'静音':'取消静音');
    };
    const current=q('.vt-cur'),total=q('.vt-dur'),meter=q('.vt-meter');
    const sync=()=>{
      big.hidden=!video.paused;
      control(play,video.paused?'play':'pause',video.paused?'播放':'暂停');
      const full=player.matches(':fullscreen');
      control(fs,full?'exit':'full',full?'退出全屏':'全屏播放');
    };
    const position=()=>{
      const duration=Number.isFinite(video.duration)?video.duration:0;
      range.disabled=duration<=0;
      range.max=String(duration||1);
      range.value=String(video.currentTime);
      current.textContent=fmtSec(video.currentTime);
      total.textContent=fmtSec(duration);
      range.setAttribute('aria-valuetext',current.textContent+' / '+total.textContent);
      meter.style.setProperty('--played',(duration?Math.min(100,100*video.currentTime/duration):0)+'%');
    };
    const toggle=()=>{
      if(!video.paused)return video.pause();
      video.play().catch(e=>{if(e.name!=='AbortError')toast('视频暂时无法播放')});
    };
    play.onclick=big.onclick=video.onclick=toggle;
    mute.onclick=()=>{
      const silent=video.muted||!video.volume;
      if(silent&&!video.volume)video.volume=audible;
      video.muted=!silent;
      paintVolume();
    };
    volume.oninput=()=>{
      const value=volume.valueAsNumber;
      video.volume=value/100;
      video.muted=value===0;
      paintVolume();
    };
    fs.onclick=async()=>{
      try{
        if(player.matches(':fullscreen'))await document.exitFullscreen();
        else if(player.requestFullscreen)await player.requestFullscreen();
        else video.webkitEnterFullscreen();
      }catch{toast('当前浏览器无法全屏播放')}
    };
    player.onfullscreenchange=sync;
    range.oninput=()=>{video.currentTime=range.valueAsNumber;position()};
    range.onkeydown=e=>{
      if(e.key===' '){e.preventDefault();toggle();return}
      const next={ArrowLeft:video.currentTime-5,ArrowRight:video.currentTime+5,Home:0,End:video.duration}[e.key];
      if(next===undefined)return;
      e.preventDefault();
      video.currentTime=Math.max(0,Math.min(video.duration,next));
      position();
    };
    video.addEventListener('volumechange',paintVolume);
    for(const name of ['play','pause','ended'])video.addEventListener(name,sync);
    for(const name of ['timeupdate','durationchange','loadedmetadata','seeked'])video.addEventListener(name,position);
    sync();position();paintVolume();
  }
}
