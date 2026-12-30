import {recommendationMarkup, resourceSources, shareResources} from './recommendations.js';
import {item as sprite} from '../shared/items.js';

// Launcher filenames use UTC. The full filename stays available on hover.
export function quoteLabel(label){
  return label.replace(/^启动日志 · blockatlas-launch-(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})-\d+\.log$/,
    (_,y,m,d,h,i,s)=>{
      const date=new Date(Date.UTC(+y,+m-1,+d,+h,+i,+s));
      return '启动日志 · '+date.toLocaleString('zh-CN',{month:'short',day:'numeric',hour:'2-digit',
        minute:'2-digit',second:'2-digit',hour12:false});
    });
}

// Render a small, escaped subset of chat formatting. Links come only from
// validated tool results, never from HTML or URLs supplied by the model.
function formatAnswer(text,esc){
  const inline=value=>esc(value)
    .replace(/\*\*([^*\n]+)\*\*/g,'<strong>$1</strong>')
    .replace(/`([^`\n]+)`/g,'<code>$1</code>');
  const lines=text.split(/\r?\n/),out=[];
  const cells=row=>row.trim().replace(/^\||\|$/g,'').split('|').map(x=>x.trim());
  const row=(parts,tag)=>`<tr>${parts.map(p=>`<${tag}>${inline(p)}</${tag}>`).join('')}</tr>`;
  for(let i=0;i<lines.length;i++){
    const line=lines[i];
    if(line.includes('|')&&lines[i+1]?.includes('|')){
      const names=cells(line),rule=cells(lines[i+1]);
      if(names.length>1&&names.length===rule.length&&rule.every(v=>/^:?-{2,}:?$/.test(v))){
        const rows=[];
        i++;
        while(lines[i+1]?.includes('|')&&cells(lines[i+1]).length===names.length)rows.push(row(cells(lines[++i]),'td'));
        out.push(`<div class="orb-table"><table><thead>${row(names,'th')}</thead><tbody>${rows.join('')}</tbody></table></div>`);
        continue;
      }
    }
    out.push(inline(line).replace(/^#{1,4}\s+(.+)$/,'<strong>$1</strong>'));
  }
  return out.join('\n');
}

const wikiUrl=title=>'https://zh.minecraft.wiki/w/'+encodeURIComponent(title);
const wikiLabel=s=>s.source==='recipe'?'Java 1.20.1 配方 · '+s.title:'Wiki · '+s.title.replace(/^Tutorial:/,'教程/');
function wikiSources(sources,esc){
  if(!sources?.length)return '';
  const entries=sources.map(s=>s.source==='recipe'?
    `<details><summary>${esc(wikiLabel(s))}</summary><div>${esc(s.pattern||'')}</div></details>`:
    `<a title="在中文 Minecraft Wiki 查看" href="${wikiUrl(s.title)}" rel="noopener noreferrer" target="_blank">${esc(wikiLabel(s))} ↗</a>`);
  return `<div class="orb-sources orb-wiki-sources">${entries.join('')}</div>`;
}

// Share only the selected answer and its visible suggestions, never the
// question, quoted draft, tool inputs or other messages in the thread.
export function replyText([,answer,,,meta={}]) {
  return [answer, ...meta.jvm||[], ...meta.plan?.changes||[],
    ...shareResources(meta.sources),
    ...(meta.wiki_sources||[]).map(s=>wikiLabel(s)+(s.source==='recipe'?'':' '+wikiUrl(s.title)))].join('\n');
}

export function conversationMarkup(s, esc, asset, fmtDownloads, edits) {
  const latest = s.messages.map(m=>m[2]).lastIndexOf('recommendations');
  const cards = recommendationMarkup(s,esc,asset,fmtDownloads);
  if(!s.messages.length)return `<div class="bc-welcome">${sprite('ai',36)}<h3>需要什么帮助？</h3><div class="orb-ideas"></div></div>`;
  return s.messages.map(([q,a,,steps,meta={}],i)=>{
    const ref=meta.reference;
    const reference=ref?`<small class="orb-quote" title="${esc(ref.label)}">${sprite(({draft:'edit',excerpt:'edit',text:'book',log:'console',frame:'video',image:'shot',images:'shot',post:'mine',shader:'shaders'})[ref.kind]||'mod',15)}${esc(quoteLabel(ref.label))}</small>`:'';
    const sources=cards && i===latest?'':resourceSources(meta.sources,esc);
    const add=ref?.slug&&ref.slug!=='fabric-api'&&!s.mods.includes(ref.slug)&&!meta.plan?`<button class="small ghost" data-plan-add="${esc(ref.slug)}" data-name="${esc(ref.label)}">预览加入草稿</button>`:'';
    const edit=edits.get(meta.turn);
    const fields=meta.post?[meta.post.title&&'标题',meta.post.text&&(edit?.part?'选区':'正文'),meta.post.tags.length&&'标签'].filter(Boolean):[];
    const post=meta.post&&edit?`<div class="orb-post-suggest"><details><summary>查看原文</summary><p>${esc(edit.part?edit.before.slice(edit.start,edit.end):[edit.title,edit.before,edit.tags].filter(Boolean).join('\n'))||'（空）'}</p></details>
      <button type="button" class="small ghost" data-post-patch="${esc(meta.turn)}">${edit.applied?'撤销替换':'替换'+fields.join('、')}</button></div>`:'';
    const jvm=meta.jvm?.length?`<div class="orb-jvm" role="group" aria-label="待添加的 JVM 参数">
      ${meta.jvm.map(arg=>`<label><input type="checkbox" checked value="${esc(arg)}"><code>${esc(arg)}</code></label>`).join('')}
      <div><button type="button" data-apply-jvm>添加所选参数</button><small role="status">下次启动生效</small></div>
      </div>`:'';
    const plan=meta.plan;
    const preview=plan?`<div class="orb-plan" data-state="${esc(plan.state)}">${plan.changes.map(x=>`<div>${esc(x)}</div>`).join('')}
      ${plan.state==='pending'?`<div class="bc-line"><button class="small" data-apply="${esc(plan.id)}">确认修改</button>
      <button class="small ghost" data-discard="${esc(plan.id)}">放弃</button></div>`:plan.state==='applied'?`<button class="small ghost" data-plan-undo="${esc(plan.id)}">撤销这次修改</button>`:''}</div>`:'';
    const log=steps?.length ? `<details class="bc-trace"><summary>工具记录（${steps.length}） · ${esc(steps.at(-1).label)}</summary>
      ${steps.map(step=>`<div data-tool="${esc(step.tool||'')}"><b>${esc(step.label)}</b><small>${step.items.map(esc).join(' · ')}</small></div>`).join('')}</details>` : '';
    const recommended = cards && i===latest;
    const body = recommended ? cards : `<div class="bc-text">${meta.post?esc(a):formatAnswer(a,esc)}</div>`;
    const actions=`<div class="orb-reply-actions">
      ${i===s.messages.length-1 && meta.more_candidates?`<button class="ghost" type="button" data-next-batch="${esc(meta.more_candidates)}">换一批</button>`:''}
      <button class="ghost" type="button" data-copy-reply="${i}">${sprite('chat',15)}复制</button>
      <button class="ghost" type="button" data-share-reply="${i}">${sprite('link',15)}分享给好友</button>
      </div>`;
    return `<div class="bc-question">${reference}${esc(q)}</div><div class="bc-answer">${log}${body}${sources}${wikiSources(meta.wiki_sources,esc)}${add}${post}${preview}${jvm}${actions}</div>`;
  }).join('');
}

const TURN_TIMEOUT_MS = 8 * 60 * 1000;

export async function streamTurn(turn,status,answer){
  const {request}=turn;
  const response=await fetch('/api/pack/chat-stream',{
    method:'POST',signal:AbortSignal.any([turn.signal,AbortSignal.timeout(TURN_TIMEOUT_MS)]),headers:{'Content-Type':'application/json'},body:JSON.stringify(request)
  });
  if(!response.ok){
    const reason=await response.json().catch(()=>({}));
    throw Error(response.status===401?'请重新登录':typeof reason.detail==='string'?reason.detail:'消息或引用无效，请检查后重试。');
  }
  const trace=document.createElement('div');
  trace.className='bc-trace bc-live';
  trace.hidden=true;
  status.after(trace);
  const reader=response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer='',complete=false,queue=[],phase=status.textContent;
  const paint=()=>{
    if(!queue.length)return;
    const {feed}=turn;
    const follow=feed.scrollHeight-feed.scrollTop-feed.clientHeight<65;
    answer.append(queue.splice(0,Math.max(1,Math.ceil(queue.length/12))).join(''));
    if(follow)feed.scrollTop=feed.scrollHeight;
  };
  const timer=setInterval(paint,24);
  try{
    while(true){
      const {value,done}=await reader.read();
      if(done)break;
      const lines=(buffer+value).split('\n');
      buffer=lines.pop();
      for(const line of lines){
        if(!line)continue;
        const event=JSON.parse(line);
        turn.signal.throwIfAborted();
        if(event.stopped)throw Error('回答已停止。');
        if(event.error)throw Error(event.error);
        if(event.waiting_seconds){
          if(status.classList.contains('orb-wait'))status.textContent=phase+' · 已等待 '+event.waiting_seconds+' 秒';
          continue;
        }
        if(event.reset||event.progress||event.status)status.classList.add('orb-wait');
        if(event.reset){queue=[];answer.textContent=''}
        if(event.status)status.textContent=phase=event.status;
        if(event.progress){
          const {feed}=turn;
          const follow=feed.scrollHeight-feed.scrollTop-feed.clientHeight<90;
          trace.hidden=false;
          status.textContent=phase=event.progress.label||'正在调用工具…';
          const row=document.createElement('div'), title=document.createElement('b');
          if(event.progress.tool)row.dataset.tool=event.progress.tool;
          title.textContent=event.progress.label;
          row.append(title);
          const names=event.progress.items;
          if(names.length){
            const list=document.createElement('small');
            list.textContent=names.slice(0,5).join(' · ');
            row.append(list);
            if(names.length>5){
              const more=document.createElement('details'), summary=document.createElement('summary');
              summary.textContent='另有 '+(names.length-5)+' 个候选';
              more.append(summary,names.slice(5).join(' · '));
              row.append(more);
            }
          }
          trace.append(row);
          if(follow)feed.scrollTop=feed.scrollHeight;
        }
        if(event.delta){
          status.classList.remove('orb-wait');
          status.textContent='工坊助手';
          queue.push(...event.delta);
        }
        if(event.done)complete=true;
      }
    }
    if(!complete)throw Error('连接中断，请重试');
    while(queue.length && !document.hidden){
      turn.signal.throwIfAborted();
      await new Promise(resolve=>setTimeout(resolve,25));
    }
    turn.signal.throwIfAborted();
  }finally{clearInterval(timer);reader.releaseLock()}
}
