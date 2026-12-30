import {bindQuoteMenu} from './assistant-quote-menu.js';
import {bindTurnRetry} from './turn-retry.js';
import {openPersonalSettings} from './personal-models.js';
import {usagePanel,bindUsage} from './assistant-usage.js';
import {conversationMarkup,streamTurn,replyText,quoteLabel} from './bench-chat.js';
import {item} from '../shared/items.js';
import {createShell,control,svg} from './assistant-shell.js';
import {pages,pageInfo,draftSelection,editDraft,captureImages,startPicking,resourceSelection,textSelection} from './assistant-picker.js';
import {imageReference,maxImages} from './image-attachments.js';

const uid=()=>Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-');
const buttons=control('ai-new','new','新对话')+control('orb-history','history','历史会话')+
  control('orb-usage','usage','用量统计')+control('my-model-settings','settings','模型设置');
const body=`${usagePanel}<div class="orb-workspace">
  <section id="orb-chat">
    <div class="orb-context"><span id="orb-page"></span><button id="ai-model-name" type="button" class="ghost"></button></div>
    <div class="ai-chat-feed" role="log" aria-label="聊天记录"></div>
    <div id="bc-error" role="alert" hidden></div>
    <div id="bc-setup" role="status" hidden>模型未启用<button class="small ghost" id="orb-check">重新检测</button></div>
    <div id="orb-context-tools" hidden></div>
    <form id="adjust">
      <div id="orb-wiki" class="orb-wiki-chip" hidden>${item('help',19)}<div><b>原版 Wiki · Java 1.20.1</b></div>${control('orb-wiki-remove','close','取消本轮原版 Wiki 检索')}</div>
      <div id="orb-reference" hidden></div>
      <div id="orb-log-state" hidden role="status"><span></span><button type="button" class="small ghost"></button></div>
      <textarea name="q" rows="2" maxlength="400" aria-label="给工坊助手发消息" placeholder="问问工坊助手…"></textarea>
      <div class="orb-actions">
        <button id="orb-pick" type="button" class="ghost" title="选取页面内容">${svg('pick')}选取</button>
        <button id="orb-network" type="button" class="ghost" aria-pressed="true" title="允许搜索 Modrinth，关闭后仍会连接已配置的模型">${svg('net')}联网</button>
        ${control('orb-tools','new','更多工具')}
        <small class="bc-length" hidden></small><button type="button" id="orb-stop" class="ghost" hidden aria-label="停止回答" title="停止回答"></button><button type="submit" class="small">发送</button>
      </div>
    </form>
    <input id="orb-file" type="file" multiple hidden accept="image/png,image/jpeg,image/webp">
    <input id="orb-log-file" type="file" hidden accept=".log,.txt,text/plain">
  </section>
  <aside id="orb-threads" aria-label="历史会话" hidden>
    <div class="orb-sub"><strong>历史会话</strong>${control('orb-back','close','收起历史会话')}</div>
    <div class="orb-thread-bar">
      <input id="ai-find-thread" type="search" placeholder="搜索会话" maxlength="48" aria-label="搜索会话">
      <button id="bc-multi" class="small ghost" aria-pressed="false">多选</button>
    </div>
    <div id="bc-selection" class="orb-thread-bar" hidden>
      <label><input type="checkbox" id="bc-select-all"><span>全选</span></label>
      <small id="bc-count" role="status"></small>
      <button id="bc-clear" class="small ghost">清空选择</button>
    </div>
    <div id="ai-thread-list"></div>
    <div id="bc-thread-actions" class="orb-thread-bar"><button id="bc-rename" class="small ghost">重命名当前会话</button><button id="bc-delete" class="small ghost">删除当前会话</button></div>
    <form id="bc-title" hidden><input aria-label="会话名称" maxlength="48" required><button class="small">保存</button><button type="button" class="small ghost">取消</button></form>
    <div id="orb-delete" hidden><p role="alert"></p><button type="button" class="small danger">确认删除</button> <button type="button" class="small ghost">取消</button></div>
  </aside>
</div>`;

const ideas={
  bench:['分析当前草稿的依赖关系和冲突','推荐一个查配方的 Mod'],
  launch:['推荐适合我当前配置的 JVM 参数','我现在分配了多少内存？'],
  feed:['我现在在哪个页面？','帮我找一个显示配方的 Mod'],
  coop:['怎么邀请好友联机？'], worlds:['我有几个世界？','如何备份存档？'],
  library:['介绍我当前页面上的 Mod','推荐几个探索地牢的 Mod'],
  libraryShaders:['推荐三款低配电脑能用的光影包','帮我找保留原版风格、有水面反射的光影'],
};
export function mountAssistant({state,api,toast,esc,asset,fmtDownloads,modal,onPackChange}){
  let busy=false,loaded=false,loadFailed=false,network=true,threads=[],pack,config,reference;
  let active='',loadId=0,cancelPick,route,openId=0;
  let running,logPicker;
  let selectedThreads=null,confirmTargets=null;
  const drafts=new Map(),edits=new Map();
  const shell=createShell({title:'工坊助手',buttons,body,modal,onContext:pageChanged,
    onOpen:open,onHide(){hideTools();cancelLogPick();usage.close(false)},
    onMaximize(full){
      if(full&&!historyOpen()&&root.clientWidth>=700)showHistory(true,false);
      if(!full&&autoHistory)showHistory(false,false);
    }});
  const {root,$,panel,signal}=shell;
  const usage=bindUsage(shell,api,esc);
  const heading=$('.orb-head strong>span');
  const feed=$('.ai-chat-feed'),form=$('#adjust'),input=form.elements.q,send=form.querySelector('[type=submit]');
  const error=$('#bc-error'),tools=$('#orb-context-tools'),titleForm=$('#bc-title');
  const retry=bindTurnRetry(error,submit);
  const threadList=$('#ai-thread-list'),threadSearch=$('#ai-find-thread'),selectAll=$('#bc-select-all');
  const chat=$('#orb-chat'),sidebar=$('#orb-threads'),historyButton=$('#orb-history');
  let autoHistory=false;
  const historyOpen=()=>!sidebar.hidden;
  historyButton.setAttribute('aria-controls','orb-threads');
  historyButton.setAttribute('aria-expanded','false');
  $('#orb-tools').setAttribute('aria-expanded','false');
  $('#orb-tools').setAttribute('aria-controls','orb-context-tools');
  const logState=$('#orb-log-state'),logFile=$('#orb-log-file');
  const hasLog=()=>reference?.data.kind==='log';
  const visual=ref=>!!(ref?.data.image || ref?.data.images);
  const wiki=$('#orb-wiki');
  $('#orb-wiki-remove').onclick=()=>{retry.clear();wiki.hidden=true;storeDraft();composer();focus()};
  const page=()=>pageInfo(state);
  const current=()=>!signal.aborted;
  const connected=()=>!!config?.text?.enabled;
  const imageUnsupported=()=>connected()&&!config.text.supports_images;
  const imageWarning='当前模型不支持图片模态。请切换到支持图片的模型，或移除图片后发送。';
  const inEditor=()=>page().name==='editor';
  function showError(value){
    retry.clear();
    error.textContent=value||'';
    error.hidden=!value;
    if(value&&chat.inert)toast(value);
  }
  function report(err){if(current())showError(err?.message||String(err))}
  function focus(){if(!panel.hidden&&!chat.inert&&!usage.open())input.focus({preventScroll:true})}
  function hideTools(){tools.hidden=true;$('#orb-tools').removeAttribute('data-escape');$('#orb-tools').setAttribute('aria-expanded','false')}
  function syncSidebar(){
    if(panel.hidden)return;
    const drawer=historyOpen()&&$('.orb-workspace').clientWidth<570;
    chat.inert=drawer;
    panel.toggleAttribute('data-drawer',drawer);
  }
  const workspaceSize=new ResizeObserver(syncSidebar);
  workspaceSize.observe($('.orb-workspace'));
  function showHistory(open,manual=true){
    hideTools();
    autoHistory=open&&!manual;
    if(!open)resetHistory();
    sidebar.hidden=!open;
    panel.toggleAttribute('data-history',open);
    $('#orb-back').toggleAttribute('data-escape',open);
    historyButton.setAttribute('aria-expanded',String(open));
    syncSidebar();
    if(open&&manual)threadSearch.focus({preventScroll:true});
    if(!open&&manual)focus();
  }
  function returnToChat(){
    usage.close(false);
    if(chat.inert)showHistory(false);
    else focus();
  }
  function composer(){
    const canStop=running&&!running.stopping;
    const interrupt=canStop&&!!input.value.trim();
    send.textContent=running?.stopping?'停止中…':canStop?(interrupt?'发送':'停止'):busy?'处理中…':loadFailed?'重新连接':!loaded?'加载中…':connected()?'发送':'配置模型';
    send.title=interrupt?'打断当前回答并发送新消息':canStop?'停止回答':send.textContent;
    send.classList.toggle('orb-stopping',!!canStop&&!interrupt);
    $('#orb-stop').hidden=!interrupt;
    send.disabled=(!loaded&&!loadFailed)||!!logPicker||(busy&&!canStop);
    input.placeholder=canStop?'输入新问题可打断当前回答…':reference?.excerpt?'想了解选中日志里的什么？':hasLog()?'补充异常现象，或直接发送诊断…':connected()?'问问工坊助手…':'可以先写下问题，配置后再发送…';
    $('#orb-network').hidden=hasLog();
    if(!wiki.hidden&&connected()&&!running)input.placeholder='输入原版玩法或合成问题，本轮先查 Wiki…';
  }
  function status(){
    const slot=config?.text;
    const label=$('#ai-model-name');
    label.textContent=!config?'读取模型…':slot.enabled?slot.model:'配置模型';
    label.title=label.textContent+' · 模型设置';
    label.classList.toggle('connected',!!slot?.enabled);
    $('#bc-setup').hidden=!config||connected();
    composer();
    chat.setAttribute('aria-busy',String(busy));
    root.querySelectorAll('#ai-new,#orb-pick,#orb-tools,#orb-network,[data-log-pick],[data-diagnosis],[data-next-batch],[data-plan-add],[data-apply],[data-discard],[data-plan-undo],[data-post-patch]').forEach(b=>{
      b.disabled=busy||!!logPicker||!loaded||b.hasAttribute('data-added');
    });
    historyControls();
    $('#my-model-settings').disabled=busy||!config;
    label.disabled=busy||!config;
  }
  function suggest(){
    const box=$('.orb-ideas');if(!box)return;
    const name=page().name;
    if(name==='editor'&&!reference){
      box.innerHTML=`<button class="ghost small" data-draft>${item('edit',17)}引用动态草稿</button>`;
      return;
    }
    const quick=({mod:['这个 Mod 是做什么的？','和我的草稿兼容吗？'],shader:['介绍这个光影包'],
      log:['为什么启动失败？','检查 Mod 版本和依赖','给我逐步排查建议'],
      image:['这个画面里可能用了哪些 Mod？'],frame:['这个画面里可能用了哪些 Mod？'],
      text:['解释这段话的含义','这段话里的术语是什么意思？'],
      post:['介绍这条动态提到的玩法'],draft:['帮我润色这条动态','帮我拟几个标签'],excerpt:['润色选中的这段话']})[reference?.data.kind];
    const prompts=quick||ideas[name]||['我现在在哪个页面？','检查我的整合包草稿'];
    box.innerHTML=prompts.map(t=>`<button class="small ghost" data-prompt="${esc(t)}">${esc(t)}</button>`).join('');
    if(name==='launch'&&!hasLog())box.innerHTML+=`<button class="small ghost" data-diagnosis>${item('console',17)}诊断启动日志</button>`;
  }
  function pageChanged(){
    const name=page().name;
    if(route!==name){
      retry.clear();
      cancelPick?.();
      if(reference?.editing&&!inEditor())setReference();
      hideTools();
      route=name;
    }
    const viewingLog=modal.open&&modal.querySelector('#lv-log-wrap');
    $('#orb-page').textContent='当前页面 · '+(viewingLog?'运行日志':pages[name]||'方块工坊');
    $('#orb-pick').title=viewingLog?'选择日志行':'左键拖动截图，右键引用图文，单击视频取帧';
    const editor=modal.open&&modal.querySelector('#post-form');
    let cleared=false;
    for(const [key,edit] of edits){
      if(edit.form!==editor){edits.delete(key);cleared=true}
    }
    for(const draft of drafts.values()){
      if(draft.reference?.editing&&draft.reference.editing.form!==editor)draft.reference=null;
    }
    if(reference?.editing&&reference.editing.form!==editor)setReference();
    if(cleared&&pack&&!busy)render(false);
    suggest();
  }
  function storeDraft(){
    if(!active)return;
    if(input.value||reference||!wiki.hidden)drafts.set(active,{text:input.value,reference,wiki:!wiki.hidden});
    else drafts.delete(active);
    const counter=$('.bc-length');
    counter.hidden=input.value.length<330;
    counter.textContent=input.value.length+' / 400';
  }
  function setReference(ref){
    if(visual(ref) && ref.data.text && imageUnsupported()){
      ref={...textSelection(ref.data.text),notice:'当前模型不支持图片，仅引用文字'};
    }
    cancelLogPick();
    reference=ref;
    if(hasLog())wiki.hidden=true;
    retry.clear();
    const slot=$('#orb-reference');
    slot.hidden=!ref;
    slot.replaceChildren();
    if(ref){
      const pic=ref.data.image?ref.thumb:asset(ref.thumb);
      const images=ref.data.images;
      const thumb=images?'':pic?`<img class="orb-thumb" src="${pic}" alt="">`:item(ref.icon,21);
      const label=quoteLabel(ref.label);
      const mixed=visual(ref) && ref.data.text;
      const previewText=mixed || (ref.data.kind==='text' && (ref.data.text.length>16 || ref.data.text.includes('\n')));
      slot.innerHTML=`<div class="orb-chip${hasLog()?' orb-log':''}">${thumb}<div><b title="${esc(ref.label)}">${esc(label)}</b>
        ${images?`<div class="orb-strip">${images.map(({image},index)=>`<span><img src="${image}" alt="图片 ${index+1}"><button type="button" data-remove-image="${index}" aria-label="移除第 ${index+1} 张图片">×</button></span>`).join('')}</div>`:''}
        ${ref.notice?`<small class="orb-image-size">${esc(ref.notice)}</small>`:''}
        ${previewText?`<details><summary>查看引用全文 · ${[...ref.data.text].length} 字</summary><div class="orb-text-preview">${esc(ref.data.text)}</div></details>`:''}
        ${mixed?'<button type="button" id="orb-text-only">只保留文字</button>':''}
        ${ref.summaryOnly?'<small>已附摘要与链接，正文加载后会一并发送</small>':ref.data.body?'<small>随问题发送引用、Modrinth 链接和页面介绍</small>':''}
        ${ref.sizeLabel?`<small class="orb-image-size">${esc(ref.sizeLabel)}</small>`:''}
        ${ref.pageShot?'<small>发送前请检查画面中的隐私信息</small>':''}
        ${hasLog()?`<small>${ref.excerpt?'仅附所选行，发送前脱敏':ref.lines+' 行 · 发送时仅附脱敏摘要'}</small>`:''}
        ${visual(ref)&&imageUnsupported()?'<button type="button" id="orb-visual" class="ghost">模型设置</button>':''}</div>
        ${hasLog()?'<button type="button" class="ghost" data-log-pick>换日志</button>':''}${control('orb-remove','close','移除引用')}</div>`;
      $('#orb-remove').onclick=()=>{setReference();showError();focus()};
      slot.querySelectorAll('[data-remove-image]').forEach(button=>{
        button.onclick=()=>select(imageReference(images.filter((_,i)=>i!==Number(button.dataset.removeImage)),ref.data.text));
      });
      if($('#orb-text-only'))$('#orb-text-only').onclick=()=>select(textSelection(ref.data.text));
      if($('#orb-visual'))$('#orb-visual').onclick=()=>settings($('#orb-visual'));
    }
    suggest();storeDraft();composer();
  }
  function context(){
    if(reference?.editing){
      const {form,before,tags,title}=reference.editing;
      if(!form.isConnected||form.elements.content.value!==before||form.elements.title.value!==title||form.elements.tags.value!==tags||!inEditor())
        throw Error('动态草稿已改变，请重新引用。');
    }
    const data=reference?{...reference.data}:null;
    if (reference?.summaryOnly) {
      // A player can quote the summary while the full article is still loading.
      const pageEl=document.querySelector('.mp-page');
      if (pageEl?.dataset.projectSlug===data.slug && pageEl.querySelector('.mp-prose[data-ready]')) {
        data.body=resourceSelection(pageEl,{modSlug:data.slug},data.quote).data.body;
      }
    }
    if(visual(reference)){
      if(imageUnsupported())throw Error(imageWarning);
      data.use_vision=true;
    }
    return {page:page(),online:network&&!hasLog(),reference:data,...(!wiki.hidden?{wiki:true}:{})};
  }
  function historyControls(){
    const locked=busy||!loaded||!!logPicker, choosing=!!selectedThreads;
    for(const el of sidebar.querySelectorAll('button:not(#orb-back),input')){
      el.disabled=locked||!!confirmTargets&&!el.closest('#orb-delete');
    }
    $('#bc-multi').textContent=choosing?'取消多选':'多选';
    $('#bc-multi').setAttribute('aria-pressed',String(choosing));
    $('#bc-thread-actions').hidden=!!confirmTargets||!titleForm.hidden;
    $('#orb-delete').hidden=!confirmTargets;
    $('#bc-rename').hidden=choosing;
    $('#bc-selection').hidden=!choosing;
    $('#bc-delete').textContent=choosing?'删除所选':'删除当前会话';
    if(!choosing)return;
    const shown=threadList.querySelectorAll('input'),count=selectedThreads.size;
    let checked=0;
    for(const box of shown){
      box.checked=selectedThreads.has(box.value);
      if(box.checked)checked++;
    }
    selectAll.checked=shown.length>0&&checked===shown.length;
    selectAll.indeterminate=checked>0&&!selectAll.checked;
    selectAll.disabled=locked||!!confirmTargets||!shown.length;
    selectAll.nextElementSibling.textContent=threadSearch.value.trim()?'全选结果':'全选';
    $('#bc-count').textContent='已选 '+count+' 项'+(count>checked?'（含其他结果）':'');
    $('#bc-clear').disabled=$('#bc-delete').disabled=locked||!!confirmTargets||!count;
  }
  function historyList(){
    const title=threads[0]?.title;
    heading.textContent=title&&title!=='新对话'?title:'工坊助手';
    heading.title=heading.textContent;
    const term=threadSearch.value.trim().toLowerCase();
    const markup=threads.filter(t=>t.title.toLowerCase().includes(term)).map(t=>{
      const here=t.id===active;
      const label=`${item(here?'draft':'book',18)}<span title="${esc(t.title)}">${esc(t.title)}</span>${here?'<small>当前</small>':''}`;
      return selectedThreads
        ? `<label><input type="checkbox" value="${esc(t.id)}">${label}</label>`
        : `<button type="button" class="ghost" data-thread="${esc(t.id)}" ${here?'aria-current="true"':''}>${label}</button>`;
    }).join('')||'<small>没有匹配的会话</small>';
    if(threadList.markup!==markup){threadList.innerHTML=markup;threadList.markup=markup}
    historyControls();
  }
  function resetHistory(){
    selectedThreads=confirmTargets=null;
    titleForm.hidden=true;
    threadSearch.value='';
    historyList();
  }
  function render(scroll=true){
    const markup=conversationMarkup(pack,esc,asset,fmtDownloads,edits);
    if(feed.markup!==markup||feed.querySelector('.orb-interrupted')){
      feed.innerHTML=markup;feed.markup=markup;
      suggest();
    }
    if(scroll)feed.scrollTop=feed.scrollHeight;
    historyList();status();
  }
  async function reload(scroll=true){
    const id=++loadId;
    const [snapshot,list,settings]=await Promise.all([api('/pack'),api('/pack/threads'),api('/me/ai')]);
    if(!current()||id!==loadId)return;
    if((snapshot.thread_id||'main')!==list[0].id)throw Error('会话已在其他页面切换，请重新读取。');
    const visionChanged=config&&config.text.supports_images!==settings.text.supports_images;
    pack=snapshot;threads=list;config=settings;
    const ids=new Set(list.map(t=>t.id));
    for(const id of drafts.keys())if(!ids.has(id))drafts.delete(id);
    for(const [turn,edit] of edits)if(!ids.has(edit.thread))edits.delete(turn);
    if(active!==list[0].id||confirmTargets?.some(id=>!ids.has(id)))resetHistory();
    if(selectedThreads)for(const id of selectedThreads)if(!ids.has(id))selectedThreads.delete(id);
    if(visionChanged&&visual(reference))setReference(reference);
    if(active!==list[0].id){
      active=list[0].id;
      // The first thread can finish loading after the player starts typing.
      const draft=drafts.get(active)||(!loaded?{text:input.value,reference}:null);
      input.value=draft?.text||'';
      const ref=draft?.reference;
      wiki.hidden=!draft?.wiki;
      setReference(ref?.editing&&!ref.editing.form.isConnected?null:ref);
      showError();
    }
    loaded=true;
    loadFailed=false;
    render(scroll);
  }
  async function open(shouldFocus){
    const id=++openId;
    let lid=loadId;
    syncSidebar();pageChanged();
    try{
      if(!busy){
        const req=reload(!loaded);
        lid=loadId;
        await req;
      }
      if(!current()||id!==openId||lid!==loadId)return;
      if(shouldFocus)focus();
    }catch(err){
      if(!current()||id!==openId||lid!==loadId)return;
      loadFailed=true;report(err);status();
    }
  }
  async function change(op,fields={}){
    if(busy)return;
    if(op==='new'&&!pack?.messages.length){
      returnToChat();
      return;
    }
    busy=true;status();
    try{
      await api('/pack/threads',{method:'POST',body:{op,active,...fields}});
      const removed=op==='delete'?fields.targets:[];
      const keepHistory=op==='rename'||(op==='delete'&&!removed.includes(active));
      await reload();
      if(!keepHistory){
        returnToChat();
        feed.scrollTop=feed.scrollHeight;
      }
      else resetHistory();
      if(removed.length)toast('已删除 '+removed.length+' 个会话');
    }catch(err){
      if(op==='delete'){
        resetHistory();
        await reload(false).catch(report);
      }
      report(err);
    }
    finally{busy=false;status()}
  }
  function settings(trigger){
    if(!config||document.querySelector('#personal-model-dialog'))return;
    openPersonalSettings({api,config,returnFocus:trigger,
      onUpdate(kind,next){
        if(!current())return;
        config[kind]=next;
        if(visual(reference))setReference(reference);
        status();showError(visual(reference)&&imageUnsupported()?imageWarning:'');
      }});
  }
  function select(ref){
    if(!current())return;
    setReference(ref);hideTools();showError(visual(reference)&&imageUnsupported()?imageWarning:'');focus();
  }
  function pick(){
    hideTools();showError();
    root.classList.add('is-picking');
    const finish=()=>{
      root.classList.remove('is-picking');
      cancelPick=null;focus();
    };
    cancelPick=startPicking({root,state,toast,imageUnsupported,onSelect:ref=>{finish();select(ref)},onCancel:finish});
  }
  function toolMenu(){
    if(!tools.hidden)return hideTools();
    tools.innerHTML=`
      <button type="button" data-upload>${item('shot')}添加图片</button>
      <button type="button" data-diagnosis>${item('console')}诊断启动日志</button>
      <button type="button" data-prompt="分析当前草稿的依赖关系、缺失前置和冲突，给出处理建议。">${item('link')}分析依赖关系</button>
      <button type="button" data-prompt="检查我的整合包草稿">${item('bench')}检查整合包</button>
      <button type="button" data-prompt="结合当前启动设置，推荐可以添加的 JVM 参数并解释各自的用途。">${item('java')}添加 JVM 参数</button>
      <button type="button" data-wiki aria-pressed="${!wiki.hidden}" ${hasLog()?'disabled title="请先移除启动日志"':'title="本轮先查本地 Java 1.20.1 资料，再交给模型回答"'}>${item('help')}原版 Wiki 检索</button>
      ${inEditor()?`<button type="button" data-draft>${item('edit')}引用动态草稿</button>`:''}`;
    tools.hidden=false;tools.scrollTop=0;$('#orb-tools').setAttribute('data-escape','');$('#orb-tools').setAttribute('aria-expanded','true');
  }
  function cancelLogPick(){
    logState.hidden=true;
    if(!logPicker)return;
    logPicker.abort();
    logPicker=null;
    status();
  }
  async function attachLog(mode='latest',file){
    if(busy||!loaded||logPicker)return;
    hideTools();showError();
    const controller=logPicker=new AbortController();
    const message=logState.querySelector('span'),button=logState.querySelector('button');
    message.textContent=mode==='pick'?'正在打开日志选择器…':'正在准备日志…';
    button.textContent='取消';button.onclick=cancelLogPick;
    logState.hidden=false;
    status();
    const body=new FormData();
    if(file)body.append('file',file);
    try{
      const signalForPick=AbortSignal.any([signal,controller.signal]);
      const snapshot=await api('/launch/status',{signal:signalForPick});
      if(!snapshot.state?.launchable)throw Error('请先安装游戏本体');
      const result=await api(mode==='pick'?'/launch/logs/pick?attach=true':'/launch/logs/attachment',
        {method:'POST',body,signal:signalForPick});
      if(!current()||controller!==logPicker)return;
      logState.hidden=true;
      if(!result.cancelled){
        select({data:{kind:'log',token:result.token},label:'启动日志 · '+result.name,lines:result.lines,icon:'console'});
      }
    }catch(err){
      if(!current()||controller!==logPicker)return;
      logState.hidden=true;
      if(err.message.includes('请先安装游戏本体')){
        showError('请先安装游戏本体，再诊断启动日志。');
        return;
      }
      const browser=mode==='pick'||mode==='upload';
      message.textContent=err.message;
      button.textContent=browser?'从电脑选择':'选择日志';
      button.onclick=()=>browser?logFile.click():attachLog('pick');
      logState.hidden=false;
    }finally{
      if(current()&&controller===logPicker){logPicker=null;status();focus()}
    }
  }
  logFile.onchange=()=>{
    const file=logFile.files?.[0];
    logFile.value='';
    if(file)attachLog('upload',file);
  };
  async function mutate(path,body,changed=false){
    if(busy)return;
    busy=true;status();showError();
    try{
      await api(path,{method:'POST',body});
      if(!current())return;
      await reload();
      if(changed)await onPackChange();
    }catch(err){report(err)}
    finally{busy=false;status()}
  }
  function previewAdd(slug,title,kind='mod'){
    returnToChat();
    return mutate('/pack/action',{op:'preview_add',thread_id:active,request_id:uid(),value:slug,
      context:{online:network,page:page(),reference:{kind,slug,title}}});
  }
  function stop(replace=false){
    const turn=running;
    if(!turn||turn.stopping)return;
    turn.replace=replace?input.value:'';
    // Abort the local reader immediately, even if the model hasn't sent a byte.
    turn.stopping=api('/pack/chat-stop',{method:'POST',body:{thread_id:active,request_id:turn.id}})
      .catch(()=>{if(current())showError('已停止显示，未收到服务端确认。')});
    turn.controller.abort();
    composer();
  }
  async function summarize(thread,id){
    if(pack.thread_title||pack.messages.length>2)return;
    const target=threads.find(t=>t.id===thread);
    if(!target)return;
    const prior=target.title;
    try{
      const result=await api('/pack/threads/summary',{method:'POST',body:{thread_id:thread,request_id:id}});
      const row=threads.find(t=>t.id===thread);
      if(current()&&row&&result.title&&row.title===prior&&result.title!==prior){
        row.title=result.title;
        historyList();
      }
    }catch{ /* The conversation already has an immediate topic-based title. */ }
  }
  $('#orb-stop').onclick=()=>stop();
  async function submit(e, nextBatch, retrying=false){
    e.preventDefault();
    if(retrying&&(running||busy||logPicker))return;
    if(running)return stop(!!input.value.trim());
    if(busy||logPicker)return;
    if(!loaded||loadFailed)return open(true);
    if(!connected())return settings(send);
    const typed=input.value;
    const question=nextBatch?'换一批，保留之前的要求':typed.trim()||(reference?.excerpt?'请解释选中的日志行，并说明是否需要处理。':
      hasLog()?'请诊断这份启动日志，说明原因并给出排查建议。':
      visual(reference) && reference.data.text?'请结合图片和引用的文字，解释这部分内容。':
      reference?.data.images?'请按顺序分析这些图片，比较它们的异同。':
      reference?.data.image?'请分析这张图片，看看里面可能用到了哪些 Mod。':
      reference?.data.kind==='text'?'请解释选中的文字。':'');
    if(!question)return focus();
    let ctx;
    try{ctx=context()}catch(err){return report(err)}
    if(nextBatch)ctx.next_batch=nextBatch;
    const ref=reference;
    const prior=retry.matchingId(active,question,ctx);
    if(retrying&&(!prior||nextBatch&&typed))return showError('问题或页面已变化，请确认后重新发送。');
    const id=prior||uid();
    const request={request_id:id,thread_id:active,value:question,context:ctx};
    if(ref?.editing)edits.set(id,{...ref.editing,thread:active});
    const turn=running={id,controller:new AbortController()};
    busy=true;loadId++;hideTools();showError();
    input.value='';wiki.hidden=true;setReference(null);status();
    feed.querySelector('.orb-interrupted')?.remove();
    const welcome=feed.querySelector('.bc-welcome');
    if(welcome)welcome.hidden=true;
    const pending=document.createElement('div');
    pending.innerHTML=`<div class="bc-question">${ref?`<small class="orb-quote">${esc(quoteLabel(ref.label))}</small>`:''}${esc(question)}</div>
      <div class="bc-thinking orb-wait" role="status">正在思考</div><div class="bc-text"></div>`;
    feed.append(pending);feed.scrollTop=feed.scrollHeight;
    try{
      await streamTurn({feed,request,signal:AbortSignal.any([signal,turn.controller.signal])},pending.querySelector('.bc-thinking'),pending.querySelector('.bc-text'));
      if(!current()||turn.stopping)return;
      running=null;composer();
      await reload();
      if(current())summarize(request.thread_id,id);
      if(current()&&panel.hidden)shell.notify();
    }catch(err){
      if(!current()||turn.stopping)return;
      // A player can start composing a new question during the stream.
      // Never attach a previous image, quoted text or log to that new draft.
      const restore=!input.value&&!reference&&wiki.hidden&&active===request.thread_id&&
        (!ref?.editing||ref.editing.form.isConnected);
      if(restore){
        input.value=typed;
        wiki.hidden=!ctx.wiki;
        setReference(ref);
      }
      if(err.message.includes('启用模型'))config.text.enabled=false;
      showError(err.name==='TimeoutError'?'响应超时，请重试。':err.message);
      if(restore)retry.offer(request);
    }finally{
      if(turn.stopping){
        pending.classList.add('orb-interrupted');
        const info=pending.querySelector('.bc-thinking');
        info.classList.remove('orb-wait');
        info.textContent='已停止回答';
        const result=await turn.stopping;
        if(current()&&result?.stopped===false){
          // The model finished before the click. Show the saved reply without animating it.
          try{await reload()}catch(err){report(err)}
        }else{
          edits.delete(id);
          if(!turn.replace&&!input.value&&!reference&&wiki.hidden){
            if(ctx.wiki){wiki.hidden=false;storeDraft()}
            if(ref&&(!ref.editing||ref.editing.form.isConnected))setReference(ref);
          }
        }
      }else{
        if(welcome)welcome.hidden=false;
        pending.remove();
      }
      running=null;busy=false;
      if(current()){
        status();
        if(turn.replace&&input.value===turn.replace)form.requestSubmit();
        else if(turn.stopping)focus();
      }
    }
  }
  form.onsubmit=submit;
  input.oninput=()=>{retry.clear();storeDraft();if(running)composer()};
  input.onkeydown=e=>{
    if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){e.preventDefault();form.requestSubmit()}
  };
  async function attachFiles(files){
    if(!files.length || busy)return;
    const previous=reference,thread=active;
    const prior=previous?.data;
    const existing=prior?.images || (prior?.kind==='image'?[prior]:[]);
    const text=(prior?.kind==='text'||existing.length)?prior.text:'';
    const limit=maxImages-existing.length;
    if(!limit)return showError(`每次最多附 ${maxImages} 张图片，请先移除部分图片。`);
    if(files.length>maxImages)return showError(`每次最多选择 ${maxImages} 张图片，请减少后重试。`);
    try{
      const ref=await captureImages(files,signal,text,limit);
      if(!ref || active!==thread || previous!==reference || !current())return;
      if(!existing.length)return select(ref);
      if(visual(ref))select(imageReference([...existing,...(ref.data.images || [ref.data])],text));
    }catch(err){report(err)}
  }
  input.onpaste=e=>{
    const files=[...e.clipboardData.files].filter(f=>f.type.startsWith('image/'));
    if(!files.length||busy)return;
    e.preventDefault();e.stopPropagation();
    attachFiles(files);
  };
  $('#orb-file').onchange=e=>{
    const files=[...e.target.files];e.target.value='';
    attachFiles(files);
  };
  $('#orb-tools').onclick=toolMenu;
  $('#orb-back').onclick=()=>{
    if(historyOpen()){
      if(confirmTargets)return $('#orb-delete button:last-child').click();
      if(!titleForm.hidden)return titleForm.lastElementChild.click();
      if(selectedThreads)return $('#bc-multi').click();
    }
    showHistory(false);
  };
  $('#orb-pick').onclick=pick;
  $('#orb-network').onclick=e=>{
    retry.clear();
    network=!network;
    e.currentTarget.setAttribute('aria-pressed',String(network));
    e.currentTarget.title=network?'已允许搜索 Modrinth':'已关闭 Modrinth 搜索，本地 Wiki 仍可用，仍会连接模型';
  };
  $('#my-model-settings').onclick=$('#ai-model-name').onclick=e=>{usage.close(false);settings(e.currentTarget)};
  $('#orb-check').onclick=async()=>{
    try{await reload(false);if(!connected())toast('未检测到启用的模型')}
    catch(err){report(err)}
  };
  $('#ai-new').onclick=()=>{usage.close(false);change('new')};
  historyButton.onclick=()=>{usage.close(false);showHistory(!historyOpen())};
  threadSearch.oninput=historyList;
  $('#bc-multi').onclick=()=>{
    selectedThreads=selectedThreads?null:new Set();
    titleForm.hidden=true;
    historyList();
  };
  threadList.onchange=e=>{
    const box=e.target;
    if(!selectedThreads||!box.matches('input'))return;
    if(box.checked)selectedThreads.add(box.value);
    else selectedThreads.delete(box.value);
    historyControls();
  };
  selectAll.onchange=()=>{
    for(const box of threadList.querySelectorAll('input')){
      if(selectAll.checked)selectedThreads.add(box.value);
      else selectedThreads.delete(box.value);
    }
    historyControls();
  };
  $('#bc-clear').onclick=()=>{selectedThreads.clear();historyControls()};
  $('#bc-rename').onclick=()=>{
    titleForm.hidden=false;historyControls();
    titleForm.elements[0].value=threads[0].title;titleForm.elements[0].select();
  };
  titleForm.onsubmit=e=>{e.preventDefault();change('rename',{title:titleForm.elements[0].value})};
  titleForm.lastElementChild.onclick=()=>{titleForm.hidden=true;historyControls();$('#bc-rename').focus()};
  $('#bc-delete').onclick=()=>{
    confirmTargets=selectedThreads?[...selectedThreads]:[active];
    const what=selectedThreads?'选中的 '+confirmTargets.length+' 个会话'+(confirmTargets.includes(active)?'（含当前会话）':''):'当前会话';
    $('#orb-delete p').textContent='删除'+what+'？此操作无法撤销，整合包草稿会保留。';
    historyControls();
    $('#orb-delete button:last-child').focus();
  };
  $('#orb-delete button').onclick=()=>change('delete',{targets:confirmTargets});
  $('#orb-delete button:last-child').onclick=()=>{confirmTargets=null;historyControls();$('#bc-delete').focus()};
  async function replyAction(btn){
    const {copyReply,shareReply}=btn.dataset;
    const message=pack?.messages[copyReply??shareReply];
    if(!message)return;
    const text=replyText(message);
    btn.disabled=true;
    try{
      if(shareReply!==undefined){
        const {openShareReplyTo}=await import('../chat/chat.js');
        if(current())await openShareReplyTo(text);
      }else{
        await navigator.clipboard.writeText(text);
        toast('已复制回复');
      }
    }catch(err){
      if(current())toast(shareReply!==undefined?err.message:'复制失败，请允许访问剪贴板后再试');
    }finally{btn.disabled=false}
  }
  panel.addEventListener('change',e=>{
    if(!e.target.closest('.orb-jvm'))return;
    const group=e.target.closest('.orb-jvm');
    group.querySelector('button').disabled=!group.querySelector(':checked');
  });
  async function applyJvm(btn){
    if(busy)return;
    const group=btn.closest('.orb-jvm'),boxes=[...group.querySelectorAll('input')];
    const tokens=boxes.filter(el=>el.checked).map(el=>el.value);
    if(!tokens.length)return;
    busy=true;status();showError();
    for(const el of [btn,...boxes])el.disabled=true;
    try{
      const {applyAssistantJvm}=await import('../launch/launch.js');
      if(!current())return;
      const added=await applyAssistantJvm(api,tokens);
      if(!current())return;
      const message=added?'已添加 '+added+' 项':'所选参数已存在';
      group.querySelector('small').textContent=message;
      toast(message);
    }catch(err){report(err)}
    finally{
      busy=false;
      for(const el of [btn,...boxes])el.disabled=false;
      if(current())status();
    }
  }
  panel.addEventListener('click',e=>{
    const link=e.target.closest('a.orb-mod-link[href^="#mod/"]');
    if(link){
      // Keep an open post editor or log dialog intact. Else let the normal
      // hash router open the resource and leave the chat ready to resume.
      if(link.closest('dialog[open]')){
        link.target='_blank';
        link.rel='noopener';
      }else{
        link.removeAttribute('target');
        if(!e.ctrlKey&&!e.metaKey&&!e.shiftKey&&!e.altKey)shell.hide(false);
      }
      return;
    }
    const btn=e.target.closest('button');if(!btn||btn.disabled)return;
    const data=btn.dataset;
    if('copyReply' in data||'shareReply' in data)return replyAction(btn);
    if('applyJvm' in data)return applyJvm(btn);
    if(data.thread)return data.thread===active?returnToChat():change('switch',{target:data.thread});
    if('draft' in data){try{select(draftSelection())}catch(err){report(err)}return}
    if('diagnosis' in data)return attachLog();
    if('logPick' in data)return attachLog('pick');
    if('upload' in data){hideTools();$('#orb-file').click();return}
    if('wiki' in data&&!hasLog()){
      wiki.hidden=!wiki.hidden;hideTools();storeDraft();composer();showError();focus();return;
    }
    if(data.nextBatch){
      if(running||busy||logPicker)return;
      if(!network)return showError('请先开启联网，以便核验版本和依赖。');
      if(input.value.trim()||reference||!wiki.hidden)return showError('输入框还有内容或引用，请先发送或清空，再换一批。');
      return submit(e,data.nextBatch);
    }
    if(data.prompt){
      const text=[input.value.trim(),data.prompt].filter(Boolean).join('\n');
      if(text.length<=input.maxLength){
        input.value=text;storeDraft();composer();showError();
      }else showError('加入问题后会超过 400 字，请先精简输入。');
      hideTools();focus();
    }
    if(data.planUndo)return mutate('/assistant/decision',{id:data.planUndo,action:'undo'},true);
    if(data.apply||data.discard)return mutate('/assistant/decision',
      {id:data.apply||data.discard,action:data.apply?'apply':'discard'},!!data.apply);
    if(data.planAdd)return previewAdd(data.planAdd,data.name,data.kind);
    if(data.postPatch){
      if(busy)return;
      const edit=edits.get(data.postPatch),meta=pack.messages.find(m=>m[4]?.turn===data.postPatch)?.[4];
      try{
        editDraft(edit,meta.post,edit?.applied);
        edit.applied=!edit.applied;
        render(false);showError();
        toast(edit.applied?'已替换，尚未发布':'已恢复原文');
      }catch(err){report(err)}
    }
  });
  document.addEventListener('pointerdown',e=>{
    if(!tools.contains(e.target)&&!$('#orb-tools').contains(e.target))hideTools();
  },{signal});
  bindQuoteMenu({signal,compose,toast});
  // A game or another tab may change the shared active conversation. Avoid
  // replacing the composer or disturbing a reply while it is streaming.
  let checking=false;
  async function syncConversation(){
    if(checking||!loaded||panel.hidden||document.hidden||busy||logPicker||!current())return;
    checking=true;
    const id=loadId;
    try{
      const latest=await api('/pack/game-chat?brief=true');
      if(id!==loadId||busy||logPicker||!current()||panel.hidden)return;
      const turn=pack.messages.at(-1)?.[4]?.turn??null;
      if(turn!==latest.last||JSON.stringify(threads)!==JSON.stringify(latest.threads)||
          config.text.enabled!==latest.enabled||(latest.enabled&&config.text.model!==latest.model)){
        await reload(active!==latest.threads[0].id||feed.scrollHeight-feed.scrollTop-feed.clientHeight<65);
      }
    }catch{ /* A foreground action can surface a connection failure and retry. */ }
    finally{checking=false}
  }
  const syncTimer=setInterval(syncConversation,4000);
  signal.addEventListener('abort',()=>clearInterval(syncTimer),{once:true});
  window.addEventListener('focus',syncConversation,{signal});
  pageChanged();status();
  async function compose(text,ref){
    if(!ref||panel.hidden||!loaded)await shell.show(false);
    if(!current()||panel.hidden||!loaded)return;
    retry.clear();
    returnToChat();
    if(ref)select(ref);
    const message=[input.value,text].filter(Boolean).join('\n');
    input.value=message.slice(0,input.maxLength);
    storeDraft();composer();
    if(message.length>input.maxLength)showError('问题超出 400 字，已保留前 400 字，请核对后再发送。');
    focus();
  }
  return {pageChanged,compose,open(){shell.show()},
    destroy(){workspaceSize.disconnect();cancelPick?.();shell.destroy();drafts.clear();edits.clear()}};
}
