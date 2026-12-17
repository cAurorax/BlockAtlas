const api = require("../../utils/api");

const kinds={mod:"Mod",shader:"光影",lock:"锁定",tag:"标签"};
function changes(items){
  return items.map((c,index)=>({index,
    title:(!c.before?"新增":!c.after?"移除":"修改")+" · "+kinds[c.kind]+" · "+c.title,
    version:c.kind==="tag"?"":[c.before,c.after].filter(Boolean).join(" → ")
  }));
}

function tagChoices(radar) {
  const tags = [...new Set([...radar.suggested,...radar.axes.map(a=>a.label),"水槽",...radar.pack_tags])];
  return tags.map(tag=>({tag,selected:radar.pack_tags.includes(tag),suggested:radar.suggested.includes(tag)}));
}

// The chart uses the same six axes, percentages and rounded scale as the website.
function paintRadar(node, width, height, radar) {
  const ratio=wx.getWindowInfo().pixelRatio || 1;
  node.width=width*ratio;
  node.height=height*ratio;
  const ctx=node.getContext("2d");
  const scale=ratio*Math.min(width/364,height/242);
  ctx.translate(node.width/2,node.height/2);
  ctx.scale(scale,scale);
  const {axes,extent}=radar;
  const point=(index,r)=>{
    const angle=index*2*Math.PI/axes.length-Math.PI/2;
    return [Math.cos(angle)*r,Math.sin(angle)*r];
  };
  const polygon=r=>{
    ctx.beginPath();
    axes.forEach((axis,i)=>{
      const [x,y]=point(i,r || 85*axis.percent/extent);
      if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);
    });
    ctx.closePath();
    if(!r)ctx.fill();
    ctx.stroke();
  };
  ctx.strokeStyle="#506556";
  [0.25,0.5,0.75,1].forEach(r=>polygon(85*r));
  for(let i=0;i<axes.length;i++) {
    ctx.beginPath();ctx.moveTo(0,0);ctx.lineTo(...point(i,85));ctx.stroke();
  }
  ctx.strokeStyle="#ade77c";ctx.lineWidth=2;ctx.fillStyle="rgba(163,222,111,0.26)";
  polygon();
  ctx.font="14px sans-serif";
  axes.forEach((axis,i)=>{
    if(axis.percent) {
      const [x,y]=point(i,85*axis.percent/extent);
      ctx.beginPath();ctx.moveTo(0,0);ctx.lineTo(x,y);ctx.stroke();
      ctx.fillStyle="#ade77c";ctx.fillRect(x-3,y-3,6,6);
    }
    const [tx,ty]=point(i,102);
    ctx.textAlign=Math.abs(tx)<1?"center":tx>0?"left":"right";
    ctx.fillStyle=axis.percent?"#c7ff93":"#b9c5bb";
    ctx.fillText(axis.label+" "+axis.percent+"%",tx,ty+5);
  });
}

Page({
  previewId:0,
  data:{loading:true,panel:"",text:"",customTag:"", failure:"", name:"", rows:[], shaders:[], last:"", canUndo:false, busy:false, code:""},
  async onShow() {
    if(this.tagSave)await this.tagSave;
    return this.load();
  },
  async load(state) {
    const version = this.version = (this.version || 0) + 1;
    this.setData({loading:true,failure:""});
    try {
      const [pack, catalog] = await Promise.all([
        api.request("/pack"),api.request("/library")
      ]);
      if (version !== this.version) return;
      this.catalog = catalog;
      await this.render(pack,state?.revision?state:null);
    } catch(e) { if (version === this.version) this.setData({failure:e.message}); }
    finally { if (version === this.version) this.setData({loading:false}); }
  },
  async render(pack,state) {
    const rows = pack.mods.map(slug=>{
      const item = pack.pins?.[slug] || this.catalog.find(x=>x.slug === slug);
      return {slug,title:item?.title || slug,version:item?.version || "",locked:pack.locks.includes(slug)};
    });
    const shaders = (pack.shaders || []).map(slug=>pack.shader_pins?.[slug]?.title || slug);
    const stamp = JSON.stringify([rows,shaders]);
    this.setData({rows,shaders,name:pack.origin?.label || "我的整合包",last:pack.last,
      canUndo:!!pack.history.length,code:stamp === this.snapshot ? this.data.code : ""});
    this.snapshot = stamp;
    const request = this.radarRequest = (this.radarRequest || 0)+1;
    const [radar,workspace]=await Promise.all([api.request("/pack/radar"),state||api.request("/pack/projects")]);
    if(request!==this.radarRequest)return;
    this.syncProjects(workspace);
    radar.extent=radar.classified?Math.ceil(Math.max(...radar.axes.map(a=>a.percent))/10)*10:100;
    this.setData({radar,packChoices:tagChoices(radar),customTag:""},()=>this.drawRadar());
  },
  syncProjects(state,reset=true) {
    this.workspace=state;
    const {project,branch,branches,commits,dirty,presets}=state;
    const projects=[{id:0,name:"独立草稿"}, ...state.projects];
    const versions=new Map(commits.map(c=>[c.id,(c.version_name||"v"+c.rev)]));
    const history=commits.map(c=>({...c,label:(c.version_name||"v"+c.rev)+" · "+c.branch+" · "+c.message,
      from:c.parents.map(id=>versions.get(id)).join(" + "),
      heads:branches.filter(b=>b.head===c.id).map(b=>b.name).join("、")}));
    const names=branches.map(b=>({...b,label:b.name+" · "+versions.get(b.head)+(b.dirty?" · 未提交":"")}));
    const updated={
      project,branch,projects,presets,dirty,history,branches:names,
      projectAt:projects.findIndex(p=>p.id===(project?.id||0)),
      branchAt:Math.max(0,names.findIndex(b=>b.id===branch?.id)),
      headAt:Math.max(0,history.findIndex(c=>c.id===branch?.head)),
      sources:["当前草稿","空白项目", ...presets.map(p=>"方案 · "+p.name)],
      mergeSources:names.filter(b=>b.id!==branch?.id), edits:changes(state.changes)
    };
    if(reset||this.data.panel==="merge"){
      this.previewId++;
      updated.panel="";
    }
    this.setData(updated);
  },
  projectRequest(action,body){
    return api.request("/pack/projects/"+action,"POST",{revision:this.workspace.revision,...body});
  },
  async projectWrite(action,body){
    const active=this.data.branch?.id;
    if(this.tagSave)await this.tagSave;
    if(this.data.busy||this.data.loading||active!==this.data.branch?.id)return;
    this.setData({busy:true});
    try{
      const state=await this.projectRequest(action,body);
      this.pending=null;
      this.setData({panel:""});
      await this.load(state);
    }catch(e){
      api.error(e);
      if(e.message.includes("已经变化"))await this.load();
    }finally{this.setData({busy:false})}
  },
  switchProject(e){
    const item=this.data.projects[Number(e.detail.value)];
    return this.projectWrite("switch",{project_id:item.id});
  },
  switchBranch(e){
    const item=this.data.branches[Number(e.detail.value)];
    return this.projectWrite("switch",{project_id:this.data.project.id,branch_id:item.id});
  },
  projectInput(e){
    const key=e.currentTarget.dataset.key;
    this.setData({[key]:key==="text"||key==="versionName"?e.detail.value:Number(e.detail.value)});
  },
  async projectOpen(e){
    if(this.tagSave)await this.tagSave;
    if(this.data.busy||this.data.loading)return;
    const {mode,index}=e.currentTarget.dataset;
    const panel=mode===this.data.panel?"":mode;
    const {headAt,dirty,mergeSources}=this.data;
    if(panel==="merge"&&(dirty||!mergeSources.length))
      return api.error(new Error(dirty?"请先提交当前分支的修改":"请先创建其他分支并提交修改"));
    this.previewId++;
    this.setData({panel,text:"",versionName:"",sourceAt:0,versionAt:index==null?headAt:Number(index),diff:[],warning:"",ready:false,previewing:false,
      treeAnchor:panel==="tree"?"commit-"+this.data.branch.head:""});
    if(panel==="tree")return this.selectVersion(headAt);
    if(panel==="merge")return this.mergeSource();
  },
  pickVersion(e) {
    const index=Number(e.currentTarget.dataset.index??e.detail.value);
    if(this.data.panel==="tree")return this.selectVersion(index);
    this.setData({versionAt:index});
  },
  selectVersion(index){
    const {history}=this.data,selected=history[index];
    const compareList=history.filter(c=>c.id!==selected.id);
    const compareAt=Math.max(0,compareList.findIndex(c=>c.id===selected.parents[0]));
    const releases=[{pid:0,name:"新动态"}];
    const seen=new Set();
    for(const c of history){
      if(c.branch_id!==selected.branch_id)continue;
      for(const r of c.releases){
        if(seen.has(r.pid))continue;
        seen.add(r.pid);
        releases.push({pid:r.pid,name:"更新 · "+(r.title||"动态 #"+r.pid)+" · 广场 "+(r.version_name||"v"+r.rev)});
      }
    }
    this.setData({versionAt:index,selected,compareList,compareAt,releases,targetAt:0});
    if(compareList.length)return this.compareVersion();
  },
  async compareVersion(e){
    const {selected,compareList}=this.data;
    const compareAt=e?Number(e.detail.value):this.data.compareAt;
    this.setData({compareAt});
    return this.preview("diff",{before:compareList[compareAt].id,after:selected.id});
  },
  mergeSource(e){
    const sourceAt=e?Number(e.detail.value):0;
    this.setData({sourceAt,conflicts:[],text:"合并 "+this.data.mergeSources[sourceAt].name});
    return this.preview("merge",this.mergeBody());
  },
  mergeBody(){
    const {mergeSources,sourceAt,conflicts}=this.data,choices={};
    for(const c of conflicts)if(c.choice)choices[c.key]=c.choice;
    return {branch_id:mergeSources[sourceAt].id,choices};
  },
  chooseSide(e){
    const {index,side}=e.currentTarget.dataset;
    this.setData({["conflicts["+index+"].choice"]:side});
    return this.preview("merge",this.mergeBody());
  },
  async preview(action,body){
    const ticket=++this.previewId;
    this.setData({previewing:true,ready:false,warning:""});
    try{
      const plan=await this.projectRequest(action,body);
      if(ticket!==this.previewId)return;
      const patch={diff:changes(plan.changes),ready:true};
      if(action==="merge"){
        const choices=new Map(this.data.conflicts.map(c=>[c.key,c]));
        for(const c of plan.conflicts)choices.set(c.key,c);
        patch.conflicts=[...choices.values()];
        patch.warning=plan.errors.join("、")||(plan.conflicts.length?"请选择冲突项要保留的版本":"");
        patch.ready=!patch.warning;
      }
      this.setData(patch);
    }catch(e){
      if(ticket===this.previewId)this.setData({warning:e.message,diff:[]});
    }finally{if(ticket===this.previewId)this.setData({previewing:false})}
  },
  async saveProject(){
    const {panel,text,sourceAt,presets,versionAt,history,ready}=this.data;
    const value=text.trim(), version_name=this.data.versionName||"";
    if(!value)return api.error(new Error(panel==="commit"||panel==="merge"?"请填写说明":"请填写名称"));
    if(panel==="create"){
      const from=sourceAt<2?{from_draft:sourceAt===0}:{preset_id:presets[sourceAt-2].id};
      return this.projectWrite("create",{name:value,version_name,...from});
    }
    if(panel==="branch")return this.projectWrite("branch",{name:value,commit_id:history[versionAt].id});
    if(panel==="commit")return this.projectWrite("commit",{message:value,version_name});
    if(panel==="merge"&&ready&&!this.tagSave)return this.projectWrite("merge",{...this.mergeBody(),message:value,version_name,apply:true});
  },
  async restoreVersion(){
    const {selected,branch}=this.data;
    if(await api.confirm("用 "+(selected.version_name||"v"+selected.rev)+" 替换「"+branch.name+"」的当前草稿？可撤销，分支历史不变。"))
      return this.projectWrite("restore",{commit_id:selected.id});
  },
  publishVersion(){
    const {project,selected,releases,targetAt}=this.data;
    const pid=releases[targetAt].pid;
    wx.navigateTo({url:"/pages/editor/editor?project="+project.id+"&commit="+selected.id+(pid?"&id="+pid:"")});
  },
  drawRadar(){
    const radar=this.data.radar;
    if(!radar||!this.createSelectorQuery)return;
    this.createSelectorQuery().select("#pack-radar").fields({node:true,size:true}).exec(res=>{
      const canvas=res[0];
      if(canvas?.node && radar===this.data.radar)paintRadar(canvas.node,canvas.width,canvas.height,radar);
    });
  },
  onResize(){this.drawRadar()},
  typePackTag(e){this.setData({customTag:e.detail.value})},
  async togglePackTag(e){
    if(this.data.busy||this.data.loading)return;
    const {radar,customTag}=this.data;
    const selected=e.currentTarget.dataset.tag;
    const tag=selected||customTag.trim().replace(/^#+/,"").trim();
    if(!tag)return;
    const tags=radar.pack_tags;
    if(!selected&&tags.includes(tag))return this.setData({customTag:""});
    const pack_tags=tags.includes(tag)?tags.filter(t=>t!==tag):[...tags,tag];
    if(pack_tags.length>5)return api.error(new Error("最多选择 5 个整合包标签"));
    // Keep the other controls and the canvas stable during rapid tag changes.
    this.desired=pack_tags;
    this.setData({"radar.pack_tags":pack_tags,packChoices:tagChoices({...radar,pack_tags}),customTag:selected?customTag:""});
    if(!this.tagSave){
      this.tagSave=this.flushTags().finally(()=>{this.tagSave=null});
    }
    return this.tagSave;
  },
  async flushTags(){
    try{
      do{
        while(this.desired){
          const pack_tags=this.desired;
          this.desired=null;
          const saved=await api.request("/pack/tags","PUT",{pack_tags,revision:this.data.radar.revision});
          this.setData({"radar.revision":saved.revision});
          if(!this.desired)this.setData({"radar.pack_tags":saved.pack_tags,
            packChoices:tagChoices({...this.data.radar,...saved})});
        }
        const state=await api.request("/pack/projects");
        if(!this.desired)this.syncProjects(state,false);
      }while(this.desired);
    }catch(error){
      this.desired=null;
      api.error(error);
      await this.load();
    }
  },
  async loadPreset(e) {
    if(this.tagSave)await this.tagSave;
    const preset=this.data.presets[Number(e.detail.value)];
    if (!preset||this.data.busy||this.data.loading) return;
    if (!await api.confirm("载入「"+preset.name+"」并切换当前草稿？可在工作台撤销。")) return;
    this.setData({busy:true});
    try {
      const next=await api.request("/pack/presets/"+preset.id+"/load","POST");
      await this.render(next);
    } catch(error){api.error(error)}
    finally{this.setData({busy:false})}
  },
  async act(e) {
    if(this.tagSave)await this.tagSave;
    if (this.data.busy || this.data.loading) return;
    const {op,k} = e.currentTarget.dataset;
    const value = k || "";
    this.setData({busy:true});
    try {
      if (!this.pending || this.pending.op !== op || this.pending.value !== value)
        this.pending = {op,value,request_id:api.requestId()};
      const pack = await api.request("/pack/action","POST",this.pending);
      this.pending = null;
      await this.render(pack);
    } catch(e) { api.error(e); }
    finally { this.setData({busy:false}); }
  },
  async exportPack() {
    if(this.tagSave)await this.tagSave;
    if (this.data.busy || this.data.loading) return;
    this.setData({busy:true});
    try {
      const r = await api.request("/pack/export","POST");
      this.setData({code:r.code});
    } catch(e) { api.error(e); }
    finally { this.setData({busy:false}); }
  },
  copy() { wx.setClipboardData({data:this.data.code}); },
  link() { wx.setClipboardData({data:getApp().globalData.baseUrl+"/download/"+encodeURIComponent(this.data.code)}); },
  library() { api.tab("library"); },
});
