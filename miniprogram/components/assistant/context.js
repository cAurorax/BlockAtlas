const pages={feed:'玩家广场',detail:'帖子详情',editor:'发布动态',library:'资源库',bench:'工作台',
  player:'玩家主页',profile:'账号设置',friends:'好友',release:'整合包版本'};
function owner(){const stack=getCurrentPages();return stack[stack.length-1]}
function scope(scene,data){
  let name=({detail:'post',profile:'settings',release:'post'})[scene]||scene;
  if(scene==='library')name=({draft:'libraryDraft',saved:'librarySaved'})[data.section]||name;
  if(scene==='feed')name=({mine:'mine',friends:'friendsFeed'})[data.scope]||name;
  const page={name};
  if(scene==='library')page.visible=(data.shown||[]).slice(0,12).map(x=>x.title.slice(0,120));
  if(scene==='bench')page.count=data.rows.length;
  if(scene==='feed')page.count=data.posts.length;
  return page;
}
function references(scene,host){
  const data=host.data,out=[];
  if(scene==='editor'){
    if(data.pendingTag&&!host.addTag())return out;
    const text=data.content,title=data.title,tags=data.tags;
    out.push({label:'动态草稿 · '+text.length+' 字',editing:{title,text,tags},
      ref:{kind:'draft',title,text,tags}});
  }else if(scene==='library'||scene==='bench'){
    for(const m of (data.shown||data.rows||[])){
      const title=(m.title||m.slug).slice(0,120);
      out.push({label:title,ref:{kind:'mod',title,slug:m.slug,
        version:(m.version||'').slice(0,120),description:(m.description||'').slice(0,800)}});
    }
  }else if(['feed','detail','player'].includes(scene)){
    for(const post of (data.post?[data.post]:data.posts||[])){
      const name=(post.title||post.content||'动态').slice(0,24);
      out.push({label:name,ref:{kind:'post',title:post.title||'',text:post.content||'',tags:post.tags||[]}});
      if(scene==='player')continue;
      for(const m of post.media||[]){
        if(m.kind!=='video')continue;
        out.push({label:'视频画面 · '+name,video:m});
      }
    }
  }
  return out;
}

// The authenticated URL is consumed only by WeChat's decoder, never by the model.
async function frame(component,host,media){
  if(!wx.createVideoDecoder)throw Error('当前微信版本不支持取帧，请使用画面检索上传截图。');
  wx.createVideoContext('clip-'+media.id,host).pause();
  const second=host.clipTimes?.[media.id]||0;
  const decoder=wx.createVideoDecoder();
  try{
    await decoder.start({source:media.src,mode:1,abortAudio:true});
    await decoder.seek(Math.round(second*1000));
    let raw;
    for(let i=0;i<80&&!raw?.data;i++){
      raw=decoder.getFrameData();
      if(!raw?.data)await new Promise(resolve=>setTimeout(resolve,35));
    }
    if(!raw?.data||raw.data.byteLength!==4*raw.width*raw.height||raw.width*raw.height>8388608)
      throw Error('无法读取画面，请使用画面检索上传截图。');
    const canvas=await new Promise(resolve=>wx.createSelectorQuery().in(component).select('#assistant-frame')
      .node(r=>resolve(r?.node)).exec());
    if(!canvas)throw Error('画面画布未就绪。');
    const {width,height}=raw,scale=Math.min(1,1280/Math.max(width,height));
    const src=wx.createOffscreenCanvas({type:'2d',width,height}),ctx=src.getContext('2d');
    const pixels=ctx.createImageData(width,height);pixels.data.set(new Uint8ClampedArray(raw.data));
    ctx.putImageData(pixels,0,0);
    canvas.width=Math.round(width*scale);canvas.height=Math.round(height*scale);
    canvas.getContext('2d').drawImage(src,0,0,canvas.width,canvas.height);
    const image=canvas.toDataURL('image/jpeg',.85);
    canvas.width=canvas.height=1;
    if(!image.startsWith('data:image/jpeg;base64,')||image.length>2500000)throw Error('当前画面过大。');
    return {label:'视频画面 · '+second.toFixed(1)+' 秒',
      ref:{kind:'frame',image,second}};
  }finally{await decoder.remove().catch(()=>{})}
}
module.exports={pages,scope,owner,references,frame};
