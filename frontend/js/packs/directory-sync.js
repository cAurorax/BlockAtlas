import { reviewVersions } from './dependency-plan.js';
import {item} from '../shared/items.js';

const folders = {mods:['mod','Mod'], shaderpacks:['shaders','光影包']};
const amount = bytes => bytes < 1048576 ? Math.ceil(bytes / 1024)+' KB' : (bytes / 1048576).toFixed(1)+' MB';

export function paintSync(host, task, esc) {
  const running = task.status === 'running', failed = task.status === 'failed';
  const percent = Math.max(0,Math.min(100,task.percent||0));
  const bytes = task.bytes_done ? amount(task.bytes_done)+(task.bytes_total?' / '+amount(task.bytes_total):'') : '';
  const file = task.group ? '当前文件 '+task.file_percent+'%' : '';
  const count = task.total ? '已校验 '+task.current+' / '+task.total : '';
  host.hidden = false;
  host.innerHTML = `<div class="directory-progress">
    <div class="launch-install-line">
      <span class="${failed?'launch-warning':''}">${esc(failed?task.error:task.detail)}</span>
      ${failed?'':`<strong>${percent}%</strong>`}
    </div>
    ${failed?'':`<div class="launch-install-bar" role="progressbar" aria-label="目录同步" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${percent}"><i style="--installed:${percent}%"></i></div>`}
    ${running?`<p class="launch-install-detail">${[count,file,bytes].filter(Boolean).join(' · ')}</p>`:''}
    ${task.backup?`<p class="launch-install-detail">原文件备份 · ${esc(task.backup)}</p>`:''}
  </div>`;
}

function changesMarkup(preview, esc) {
  const parts = Object.entries(folders).map(([key,[icon,label]])=>{
    const {items,extras,total_selected} = preview.plans[key];
    const changes = [...extras.map(x=>[x.filename,'移除']),...items.filter(x=>x.status!=='synced')
      .map(x=>[x.filename,x.status==='outdated'?'替换':'添加'])];
    if(!changes.length)return '';
    const onlyBase = key==='mods' && extras.length && items.length===1 && items[0].slug==='fabric-api';
    const warning = onlyBase ? '草稿没有其他 Mod，目录中将只保留 Fabric API。'
      : !total_selected && extras.length ? `草稿没有${label}，将移除该目录中所有${label}文件。` : '';
    return `<section><h3>${item(icon,21)}${label} · ${key}</h3>
      ${warning?`<p class="launch-warning">${warning}</p>`:''}
      <ul>${changes.map(([name,action])=>`<li><b>${action}</b><span>${esc(name)}</span></li>`).join('')}</ul>
    </section>`;
  });
  return `<div class="directory-preview">${parts.join('')}
    <p>只同步顶层 .jar、.zip 和 .shaderpack 文件。移除和替换的原文件会先备份到</p>
    <code>${esc(preview.backup_root)}</code>
    <footer><button class="ghost" type="button" data-cancel-sync>取消</button>
      <button type="button" data-confirm-sync>确认移除并同步</button></footer></div>`;
}

export function bindDirectorySync(host, draft, {api,esc,toast,openModal,modal,navigate,reload}) {
  const button = host.querySelector('#sync-pack-shaders');
  const panel = host.querySelector('#pack-install-status');
  if (document.documentElement.dataset.service === 'cloud') {
    button.onclick = () => toast('请在本机客户端同步游戏目录。');
    return;
  }
  button.draft = draft;
  if (button.onclick) {
    if (!button.disabled) panel.hidden = true;
    return;
  }
  let timer, generation = 0;
  const show = text=>{panel.hidden=false;panel.textContent=text};
  const poll = (ms=450) => {
    clearTimeout(timer);
    timer = setTimeout(async()=>{
      if(!button.isConnected)return;
      try{
        const {task} = await api('/launch/sync');
        if(!button.isConnected)return;
        paintSync(panel,task,esc);
        if(task.status==='running')return poll();
        button.disabled=false;
        if(task.status==='success')toast('游戏目录已同步')
      }catch{
        if(!button.isConnected)return;
        show('进度暂时无法读取，正在重试…');
        poll(1800);
      }
    },ms);
  };
  function progress(task) {
    button.disabled = task.status==='running';
    paintSync(panel,task,esc);
    if(button.disabled)poll();
    else if(task.status==='success')toast('游戏目录已同步');
  }
  function fail(error) {
    if(!button.isConnected)return;
    button.disabled=false;
    show(error.message);
    toast(error.message);
  }
  async function start(preview, confirmed=false){
    if(!button.isConnected)return;
    button.disabled=true;
    show('正在校验目录…');
    try{
      const {task}=await api('/launch/sync',{method:'POST',body:{revision:preview.revision,confirm_removal:confirmed}});
      if(button.isConnected)progress(task);
    }catch(error){fail(error)}
  }
  function resume(){
    const id=++generation;
    api('/launch/status').then(({sync,running})=>{
      if(id!==generation||!button.isConnected)return;
      if(sync?.status==='running')return progress(sync);
      button.disabled=running;
      if(running){
        show('游戏运行中，退出游戏后可同步。');
        timer=setTimeout(()=>{if(button.isConnected)resume()},2500);
      }else panel.hidden=true;
    }).catch(()=>{if(id===generation)button.disabled=false});
  }
  button.onclick=async()=>{
    ++generation;
    clearTimeout(timer);
    button.disabled=true;
    show('正在检查游戏目录…');
    try{
      const {state:installation,running,sync}=await api('/launch/status');
      if(!button.isConnected)return;
      if(sync?.status==='running')return progress(sync);
      if(running)return resume();
      if(!installation?.launchable){
        show('请先安装游戏本体。');
        const install=document.createElement('button');
        install.type='button';install.className='small ghost';install.textContent='前往启动游戏';
        install.onclick=()=>navigate('launch');panel.append(' ',install);toast(panel.firstChild.textContent);
        button.disabled=false;
        return;
      }
      const shaders = button.draft.shaders||[];
      if(shaders.length){
        show('正在检查光影前置兼容性…');
        const adjusted = await reviewVersions(await api('/pack/shaders',{method:'POST',body:{expected_slugs:shaders,slugs:shaders,preview_changes:true}}));
        if(!adjusted){button.disabled=false;show('已取消同步');return;}
        if(!button.isConnected)return;
        await reload();
      }
      if(!button.isConnected)return;
      const preview=await api('/launch/sync/plan');
      if(!button.isConnected)return;
      const plans=Object.values(preview.plans);
      if(plans.every(x=>x.in_sync)){
        button.disabled=false;
        show('目录已与草稿一致');
        return;
      }
      if(!plans.some(x=>x.extra_count||x.items.some(row=>row.status==='outdated')))return start(preview);
      if(modal.open)throw new Error('请先关闭当前窗口，再预览同步。');
      panel.hidden=true;
      openModal('确认目录同步',changesMarkup(preview,esc),'files');
      const confirm=modal.querySelector('[data-confirm-sync]');
      if(!preview.plans.mods.extra_count&&!preview.plans.shaderpacks.extra_count)confirm.textContent='确认替换并同步';
      let accepted=false;
      modal.addEventListener('close',()=>{if(!accepted)button.disabled=false},{once:true});
      modal.querySelector('[data-cancel-sync]').onclick=()=>modal.close();
      confirm.onclick=()=>{accepted=true;modal.close();start(preview,true)};
    }catch(error){fail(error)}
  };
  resume();
}
