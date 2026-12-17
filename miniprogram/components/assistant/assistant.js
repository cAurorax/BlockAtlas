const api = require("../../utils/api");

const {pages,scope,owner,references,frame}=require('./context');
const {recommendationView,sourceUrl}=require('./recommendations');
const {streamTurn} = require("../../utils/chat-stream");

const MODEL_PATH = "/me/ai/text";
const IMAGE_UNSUPPORTED = "当前模型不支持图片模态，请在模型设置中启用支持图片和视频画面的模型。";
const GO_MODEL = "deepseek-v4.1-flash";
const GO_URL = "https://opencode.ai/zen/go/v1/chat/completions";

function describeStep(step,id) {
  return {id,label:step.label,details:(step.items || []).join(" · ")};
}
function sameDraft(data,expected){
  return !data.pendingTag&&data.title===expected.title&&data.content===expected.text&&
    JSON.stringify(data.tags)===JSON.stringify(expected.tags);
}
function history(pack,edits) {
  const choices = pack.recommendations || (pack.recommendation ? [pack.recommendation] : []);
  const latest = pack.messages.map(m=>m[2]).lastIndexOf("recommendations");
  return pack.messages.map(([question,answer,kind,trace,meta={}],i)=>({
    id:i,question,answer,meta,canEdit:!!meta.post&&edits.has(meta.turn),undo:!!edits.get(meta.turn)?.applied,steps:(trace || []).map(describeStep),expanded:false,
    ...recommendationView(pack,i === latest ? choices : [],i === pack.messages.length-1 && meta.more_candidates),
  }));
}
const URLS = {
  "OpenCode Go": GO_URL,
  "Google Gemini": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
  DeepSeek: "https://api.deepseek.com/chat/completions",
  "阿里云百炼（北京）": "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
  OpenAI: "https://api.openai.com/v1/chat/completions",
};
function draft(cfg) {
  const personal = cfg.has_personal;
  const providers = [...Object.keys(URLS), "自定义接口"];
  const url = personal && cfg.url || GO_URL;
  const index = providers.findIndex(name => URLS[name] === url);
  return {
    url, model: personal ? cfg.model : GO_MODEL, key: "", enabled: personal ? cfg.enabled : true,
    supports_images: personal ? !!cfg.supports_images : true,
    hasKey: personal && cfg.has_key, originalUrl: personal ? cfg.url : "",
    providers, index: index < 0 ? providers.length - 1 : index,
    authTypes: ["Bearer Token", "X-API-Key"], authIndex: cfg.auth_type === "x-api-key" ? 1 : 0,
    extra_body: cfg.extra_body && Object.keys(cfg.extra_body).length ? JSON.stringify(cfg.extra_body) : "",
    response_path: cfg.response_path || "choices.0.message.content",
    stream_path: cfg.stream_path || "choices.0.delta.content",
    advanced: false,
  };
}

Component({
  options:{styleIsolation:"apply-shared"},
  properties:{scene:{type:String,value:"feed"}},
  lifetimes:{
    attached(){
      const shared=getApp().globalData,uid=shared.user?.id;
      if(!shared.assistant||shared.assistant.uid!==uid)shared.assistant={uid,drafts:new Map(),references:new Map()};
      this.shared=shared.assistant;
      this.shared.visible=this;
      this.syncBook();
      this.drafts=shared.assistant.drafts;
      this.references=shared.assistant.references;
      this.edits=new Map();
      this.setData({pageName:pages[this.data.scene]});
    },
    detached(){
      if(this.shared.visible===this)this.shared.visible=null;
      this.disposed=true;clearInterval(this.timer);this.turn?.abort?.()}
  },
  pageLifetimes:{
    hide(){
      if(this.shared.visible===this)this.shared.visible=null;
      this.collapse();
    },
    show(){
      this.shared.visible=this;
      this.syncBook();
      if(this.data.open&&!this.data.busy)this.refresh();
    },
    resize(){this.syncBook()}
  },
  data: {
    open:false,unread:false,bookStyle:"",panelStyle:"",network:true,selection:"",options:[],picking:false,pageName:"",
    mode:"chat",busy:false,loading:true,error:"",modelConfig:null,form:null,notice:"",invalid:false,
    threads:[],active:"",editing:false,title:"",threadChoices:[],checkedCount:0,
    messages:[],online:false,supportsImages:false,count:0,recipients:[],sharing:false,
    question:"",sending:false,stopping:false,status:"",liveQuestion:"",reply:"",steps:[],anchor:"",
    prompts:["分析当前草稿的依赖关系和冲突","找一个轻量小地图","低配电脑怎么提高帧率？"],
  },
  methods:{
  syncBook(){
    const info=wx.getWindowInfo?.();
    const patch={unread:!!this.shared.unread};
    if(info){
      const {windowWidth:w,windowHeight:h}=info;
      const size=w*110/750;
      this.bounds={
        book:{width:w-size,height:h-size},
        panel:{width:w-Math.min(w*.96,460),height:h*.15},
      };
      for(const name of ["book","panel"]){
        const pos=this.shared[name];
        if(pos)patch[name+"Style"]=this.moveStyle(name,pos);
      }
    }
    this.setData(patch);
  },
  moveStyle(name,pos){
    const {width,height}=this.bounds[name];
    return "left:"+Math.round(pos.x*width)+"px;top:"+Math.round(pos.y*height)+"px;bottom:auto;right:auto";
  },
  moveStart(e){
    const name=e.currentTarget.dataset.move, point=e.touches[0];
    if(!point||!this.bounds)return;
    const {windowWidth:w,safeArea,screenHeight}=wx.getWindowInfo();
    const {width,height}=this.bounds[name];
    const bottom=safeArea?Math.max(0,screenHeight-safeArea.bottom):0;
    const origin=this.shared[name] || (name==="book"
      ?{x:1-w*26/750/width,y:1-(w*40/750+bottom)/height}:{x:.5,y:1});
    this.skipTap=false;
    this.drag={name,origin,x:point.clientX,y:point.clientY};
  },
  moveStep(e){
    const d=this.drag,point=e.touches[0];
    if(!d||!point)return;
    const dx=point.clientX-d.x,dy=point.clientY-d.y;
    if(!d.pos&&Math.hypot(dx,dy)<5)return;
    const {width,height}=this.bounds[d.name];
    const clamp=v=>Math.min(1,Math.max(0,v));
    d.pos={x:clamp(d.origin.x+dx/width),y:clamp(d.origin.y+dy/height)};
    this.setData({[d.name+"Style"]:this.moveStyle(d.name,d.pos)});
  },
  moveEnd(e){
    const d=this.drag;
    this.drag=null;
    if(!d?.pos)return;
    this.skipTap=d.name==="book";
    if(e.type==="touchcancel")this.setData({[d.name+"Style"]:this.moveStyle(d.name,d.origin)});
    else this.shared[d.name]=d.pos;
  },
  async show(){
    if(this.skipTap){this.skipTap=false;return}
    this.shared.unread=false;
    this.setData({open:true,unread:false});
    this.host=owner();
    if(!this.data.busy)await this.refresh();
  },
  collapse(){this.closeShare();this.setData({open:false,form:null,picking:false,notice:""})},
  network(){this.pending=null;this.setData({network:!this.data.network})},
  pick(){
    this.available=references(this.data.scene,this.host);
    if(!this.available.length)return this.say("当前页面没有可选的资源或动态",true);
    this.setData({picking:true,options:this.available.map((x,i)=>({id:i,label:x.label}))});
  },
  closePicker(){this.setData({picking:false})},
  async choose(e){
    const row=this.available[e.currentTarget.dataset.index];
    if(!row||this.data.busy)return;
    if(row.video&&!this.data.supportsImages)
      return this.say(this.data.online?IMAGE_UNSUPPORTED:"请先配置并启用模型。",true);
    this.setData({busy:true,notice:""});
    try{
      const choice=row.video?await frame(this,this.host,row.video):row;
      this.attach(choice);this.closePicker();
    }catch(err){this.say(err.message||"无法读取视频画面",true)}
    finally{this.setData({busy:false})}
  },
  attach(row){
    this.selected=row;
    if(row&&!row.editing&&!row.ref.image)this.references.set(this.data.active,row);
    else this.references.delete(this.data.active);
    this.pending=null;
    this.setData({selection:row?.label||"",thumb:row?.ref.image||""});
  },
  clear(){this.attach(null)},
  context(){
    return {page:scope(this.data.scene,this.host.data),online:this.data.network,reference:this.selected?.ref||null};
  },
  async decide(e){
    if(this.data.busy)return;
    const {id,action}=e.currentTarget.dataset;
    this.setData({busy:true,notice:""});
    try{
      await api.request("/assistant/decision","POST",{id,action});
      await this.refresh();
      if(action!=="discard")this.refreshHost();
    }catch(err){this.say(err.message,true)}
    finally{this.setData({busy:false})}
  },
  refreshHost(){
    if(this.data.scene==="bench"||this.data.scene==="library")this.host.load();
  },
  patch(e){
    const {meta}=this.data.messages[e.currentTarget.dataset.index],saved=this.edits.get(meta.turn);
    if(!saved||this.data.scene!=="editor"||this.host!==owner())return;
    const next={title:meta.post.title||saved.title,text:meta.post.text||saved.text,
      tags:meta.post.tags.length?meta.post.tags:saved.tags};
    if(!sameDraft(this.host.data,saved.applied?next:saved))
      return this.say("草稿已更改，请重新选取",true);
    const replacement=saved.applied?saved:next;
    this.host.setData({title:replacement.title,content:replacement.text,tags:replacement.tags});
    saved.applied=!saved.applied;
    this.setData({["messages["+e.currentTarget.dataset.index+"].undo"]:saved.applied});
    this.say(saved.applied?"已替换，尚未发布":"已恢复原文");
  },
  source(e){
    const {turn,index}=e.currentTarget.dataset;
    const source=this.data.messages[turn].meta.sources[index];
    wx.setClipboardData({data:sourceUrl(source)});
  },
  async replyAction(e){
    const {index,action}=e.currentTarget.dataset;
    const {answer,meta}=this.data.messages[index];
    const text=[answer,...(meta.jvm||[]),...(meta.plan?.changes||[]),
      ...(meta.sources||[]).map(s=>s.title+" "+sourceUrl(s))].join("\n");
    if(action==="copy")return wx.setClipboardData({data:text});
    if(this.data.sharing)return;
    this.setData({sharing:true,notice:""});
    try{
      const friends=(await api.request("/friends")).filter(f=>f.status==="accepted");
      if(this.disposed||!this.data.open)return;
      if(!friends.length)return this.say("请先添加好友");
      this.shareBody=text;
      this.setData({recipients:friends});
    }catch(error){this.say(error.message,true)}
    finally{if(!this.disposed)this.setData({sharing:false})}
  },
  closeShare(){this.shareBody="";this.setData({recipients:[]})},
  async shareTo(e){
    if(!this.shareBody||this.data.sharing)return;
    const friend=this.data.recipients[e.currentTarget.dataset.index];
    if(!friend)return;
    this.setData({sharing:true});
    try{
      await api.request("/chat/"+friend.other_id,"POST",{body:this.shareBody});
      this.closeShare();
      this.say("已发送给 "+friend.nickname);
    }catch(error){this.say(error.message,true)}
    finally{if(!this.disposed)this.setData({sharing:false})}
  },
  bottom() {
    this.setData({anchor:this.data.anchor === "end-a" ? "end-b" : "end-a"});
  },
  async refresh() {
    const version = this.version = (this.version || 0) + 1;
    this.setData({loading:true,error:""});
    try {
      const [cfg,pack,threads] = await Promise.all(
        ["/me/ai","/pack","/pack/threads"].map(path=>api.request(path)));
      if (this.disposed || version !== this.version) return false;
      const active = threads[0].id;
      if (active !== (pack.thread_id || "main")) throw Error("对话已在另一端切换，请重试");
      const ids=new Set(threads.map(t=>t.id));
      for(const store of [this.drafts,this.references]){
        for(const id of store.keys())if(!ids.has(id))store.delete(id);
      }
      for(const [turn,edit] of this.edits)if(!ids.has(edit.thread))this.edits.delete(turn);
      const question = this.drafts.get(active) || "";
      if(this.data.active!==active){
        this.pending=null;
        this.selected=this.references.get(active);
        this.setData({selection:this.selected?.label||"",thumb:""});
      }
      this.setData({
        active,threads,messages:history(pack,this.edits),count:pack.mods.length,online:pack.online,
        modelConfig:cfg.text,supportsImages:!!(cfg.text.enabled&&cfg.text.supports_images),
        question,editing:false,threadChoices:[],checkedCount:0,
      });
      this.bottom();
      return true;
    } catch (e) {
      if (!this.disposed && version === this.version) this.setData({error:e.message || "读取工坊失败"});
      return false;
    } finally {
      if (!this.disposed && version === this.version) this.setData({loading:false});
    }
  },
  async select(e) {
    const mode = e.currentTarget.dataset.mode;
    if (this.data.busy || mode === this.data.mode) return;
    if (this.data.form && !(await api.confirm("放弃未保存的模型设置？"))) return;
    this.setData({mode,form:null,editing:false,notice:""});
    if (mode === "chat") this.bottom();
  },
  models() { this.select({currentTarget:{dataset:{mode:"models"}}}); },
  preview(e) {
    this.setData({mode:"chat"});
    return this.add({currentTarget:{dataset:e.detail}});
  },
  enter(e) {
    const question = e.detail.value;
    if (question) this.drafts.set(this.data.active,question);
    else this.drafts.delete(this.data.active);
    this.setData({question});
  },
  suggest(e) { this.enter({detail:{value:e.currentTarget.dataset.text}}); },
  expand(e) {
    const i = e.currentTarget.dataset.index;
    this.setData({["messages["+i+"].expanded"]:!this.data.messages[i].expanded});
  },
  manageThreads() {
    this.setData({editing:!this.data.editing,title:this.data.threads[0].title,
      threadChoices:this.data.threads,checkedCount:0,notice:""});
  },
  checkThreads(e) {
    if(this.data.busy||this.data.loading)return;
    const checked=new Set(e.detail.value);
    this.setData({threadChoices:this.data.threads.map(t=>({...t,checked:checked.has(t.id)})),
      checkedCount:checked.size});
  },
  selectAllThreads(e) {
    this.checkThreads({detail:{value:e.currentTarget.dataset.clear?[]:this.data.threads.map(t=>t.id)}});
  },
  titleInput(e) { this.setData({title:e.detail.value}); },
  async thread(e) {
    if (this.data.busy || this.data.loading) return;
    const {active,threads,title} = this.data;
    const op = e.currentTarget.dataset.op;
    if(op==="new"&&!this.data.messages.length)return;
    const target = op === "switch" ? threads[Number(e.detail.value)].id : "";
    if (op === "switch" && target === active) return;
    if (op === "rename" && !title.trim()) return this.say("请输入会话名称",true);
    const targets=this.data.threadChoices.filter(t=>t.checked).map(t=>t.id);
    if(op==="delete"&&!targets.length)return;
    this.setData({busy:true});
    try {
      const body={op,active};
      if(op==="delete"){
        const hint=targets.includes(active)?"（含当前会话）":"";
        if(!(await api.confirm("删除选中的 "+targets.length+" 个会话"+hint+"？此操作无法撤销，整合包草稿会保留。")))return;
        body.targets=targets;
      }else if(op==="rename")body.title=title.trim();
      else if(op==="switch")body.target=target;
      await api.request("/pack/threads","POST",body);
      this.setData({notice:""});
      if(await this.refresh()&&op==="delete")this.say("已删除 "+targets.length+" 个会话");
    } catch(e) {
      if(op==="delete")await this.refresh();
      this.say(e.message,true);
    }
    finally { this.setData({busy:false}); }
  },
  async add(e) {
    if (this.data.busy || this.data.loading) return;
    this.setData({busy:true,notice:""});
    try {
      const {slug,title,kind="mod"}=e.currentTarget.dataset;
      await api.request("/pack/action","POST",{op:"preview_add",value:slug,
        context:{...this.context(),reference:{kind,title:title||slug,slug}},
        thread_id:this.data.active,request_id:api.requestId()});
      await this.refresh();
    } catch(e) { this.say(e.message,true); }
    finally { this.setData({busy:false}); }
  },
  async summarize(turn){
    if(this.data.messages.length>2)return;
    const target=this.data.threads.find(t=>t.id===turn.thread_id);
    if(!target)return;
    const previous=target.title;
    try{
      const {title}=await api.request("/pack/threads/summary","POST",
        {thread_id:turn.thread_id,request_id:turn.request_id});
      if(this.disposed||!title||title===previous)return;
      const i=this.data.threads.findIndex(t=>t.id===turn.thread_id&&t.title===previous);
      if(i>=0)this.setData({["threads["+i+"].title"]:title});
    }catch{ /* Keep the immediate title on network failure. */ }
  },
  stopTurn(replace=false) {
    const turn=this.turn;
    if(!turn||turn.stopping)return;
    turn.replace=replace?this.data.question:"";
    this.setData({stopping:true});
    turn.stopping=api.request("/pack/chat-stop","POST",{thread_id:turn.thread_id,request_id:turn.request_id})
      .catch(()=>{if(!this.disposed)this.say("未收到服务端确认。",true)});
    turn.abort?.();
  },
  stop(){this.stopTurn()},
  nextBatch(event) {
    if(this.data.busy||this.data.loading)return;
    if(!this.data.network)return this.say("请先开启联网，以便核验版本和依赖。",true);
    if(this.data.question.trim()||this.selected)return this.say("请先发送或清空输入框和引用，再换一批。",true);
    return this.send(null,event.currentTarget.dataset.kind);
  },
  async send(event,nextBatch) {
    const {busy,loading,online,question,active} = this.data;
    if(this.turn)return this.stopTurn(!!question.trim());
    if (busy || loading || !active) return;
    if (!online) return this.models();
    const value = nextBatch ? "换一批，保留之前的要求" : question.trim();
    if (!value) return this.say("请写下问题",true);
    const selection=this.selected;
    if (selection?.ref?.image && !this.data.supportsImages) return this.say(IMAGE_UNSUPPORTED,true);
    if(selection?.editing&&!sameDraft(this.host.data,selection.editing))
      return this.say("动态草稿已改变，请重新引用。",true);
    const context={...this.context(),...(nextBatch?{next_batch:nextBatch}:{})};
    if (this.pending?.value !== value || this.pending.thread_id !== active ||
        JSON.stringify(this.pending.context) !== JSON.stringify(context))
      this.pending = {value,thread_id:active,request_id:api.requestId(),context};
    if(selection?.editing)this.edits.set(this.pending.request_id,{...selection.editing,thread:active});
    const turn=this.turn={thread_id:active,request_id:this.pending.request_id};
    this.enter({detail:{value:""}});
    this.setData({sending:true,stopping:false,busy:true,notice:"",status:"正在处理…",liveQuestion:value,steps:[],reply:""});
    this.bottom();
    let queue = [], reply = "";
    this.timer = setInterval(()=>{
      if (!queue.length) return;
      reply += queue.splice(0,Math.max(1,Math.ceil(queue.length/24))).join("");
      this.setData({reply});
      this.bottom();
    },32);
    try {
      await streamTurn(this.pending,event=>{
        if (this.disposed) return;
        if (event.reset) { queue=[];reply="";this.setData({reply}); }
        if (event.status) this.setData({status:event.status});
        if (event.progress) {
          this.setData({["steps["+this.data.steps.length+"]"]:describeStep(event.progress,this.data.steps.length),status:""});
          this.bottom();
        }
        if (event.delta) { queue.push(...event.delta); if(this.data.status)this.setData({status:""}); }
      },turn);
      if (this.disposed||turn.stopping) return;
      this.turn=null;
      this.clear();
      const visible=this.shared.visible;
      if(!visible?.data.open){
        this.shared.unread=true;
        visible?.setData({unread:true});
      }else if(visible!==this&&!visible.data.busy)visible.refresh();
      if(await this.refresh())this.summarize(turn);
    } catch(e) {
      if (this.disposed||turn.stopping) return;
      if (!this.data.question) this.enter({detail:{value:question}});
      else this.clear();
      if (/启用(?:对话|文本)?模型/.test(e.message)) this.setData({online:false,supportsImages:false});
      this.say(e.message,true);
    } finally {
      clearInterval(this.timer);
      const stopped=turn.stopping&&await turn.stopping;
      this.turn=null;
      if (!this.disposed) {
        if(turn.stopping){
          this.pending=null;
          if(stopped?.stopped===false){
            this.clear();
            await this.refresh();
          }else{
            this.edits.delete(turn.request_id);
            if(stopped)this.say("已停止回答");
            if(turn.replace||this.data.question)this.clear();
          }
        }
        this.setData({sending:false,stopping:false,busy:false,reply:"",steps:[],liveQuestion:"",status:""});
        this.bottom();
        if(turn.replace&&this.data.question===turn.replace)await this.send();
      }
    }
  },
  say(text, invalid = false) { this.setData({ notice: text, invalid }); },
  edit() {
    if (this.data.busy || !this.data.modelConfig) return;
    this.setData({form:draft(this.data.modelConfig), notice:""});
  },
  cancel() { this.setData({ form: null, notice: "" }); },
  change(e) {
    const field = e.currentTarget.dataset.field;
    if (this.data.busy || !["url","model","key","extra_body","response_path","stream_path"].includes(field)) return;
    const updates = { ["form."+field]: e.detail.value, notice: "" };
    if (field === "url") {
      const f = this.data.form;
      const i = f.providers.findIndex((v) => URLS[v] === e.detail.value.trim());
      updates["form.index"] = i < 0 ? f.providers.length-1 : i;
      updates["form.key"] = "";
    }
    this.setData(updates);
  },
  provider(e) {
    const index = Number(e.detail.value), name = this.data.form.providers[index];
    if (index === this.data.form.index) return;
    const url = URLS[name] || "";
    this.setData({ "form.index":index, "form.url":url, "form.key":"", "form.authIndex":0,
      "form.model":url === GO_URL ? GO_MODEL : "", "form.supports_images":url === GO_URL, notice:"" });
  },
  chooseAuth(e) { this.setData({"form.authIndex":Number(e.detail.value),notice:""}); },
  imageSupport(e) { this.setData({"form.supports_images":e.detail.value.includes("images"),notice:""}); },
  advanced() { this.setData({"form.advanced":!this.data.form.advanced}); },
  toggle() { this.setData({ "form.enabled": !this.data.form.enabled, notice: "" }); },
  async save() {
    const f = this.data.form;
    if (!f || this.data.busy) return;
    let extra_body;
    try {
      extra_body = JSON.parse(f.extra_body.trim() || "{}");
      if (!extra_body || typeof extra_body !== "object" || Array.isArray(extra_body)) throw new Error();
    } catch {
      this.setData({"form.advanced":true});
      return this.say("额外请求参数须为 JSON 对象。", true);
    }
    const body = {
      enabled:f.enabled, url:f.url.trim(), model:f.model.trim(), key:f.key.trim(),
      supports_images:f.supports_images, auth_type:f.authIndex ? "x-api-key" : "bearer",
      extra_body, response_path:f.response_path.trim(), stream_path:f.stream_path.trim(),
    };
    const retaining = f.hasKey && body.url === f.originalUrl;
    if (body.enabled && (!body.url || !body.model || (!body.key && !retaining)))
      return this.say("启用模型需填写地址、模型 ID 和个人密钥。", true);
    if (f.hasKey && body.url !== f.originalUrl && !body.key)
      return this.say("切换服务地址需重新输入对应的个人密钥。", true);
    this.setData({busy:true});
    try {
      await api.request(MODEL_PATH,"POST",body);
      this.setData({ form:null });
      await this.refresh(); this.say(body.enabled ? "已保存个人模型设置" : "已停用此模型。");
    } catch(e) { this.say(e.message, true); }
    finally { this.setData({busy:false}); }
  },
  async test() {
    if (this.data.busy) return;
    this.setData({busy:true});
    try {
      if (!(await api.confirm("将使用已保存的模型测试连接，启用图片时也会测试识图。服务商可能计费，继续吗？"))) return;
      const r = await api.request(MODEL_PATH+"/test","POST");
      this.say(r.message || "连接测试通过");
    } catch(e) { this.say(e.message,true); }
    finally { this.setData({busy:false}); }
  },
  async restore() {
    if (this.data.busy) return;
    this.setData({busy:true});
    try {
      if (!(await api.confirm("移除个人模型和密钥，恢复社区默认配置？"))) return;
      await api.request(MODEL_PATH,"DELETE");
      this.setData({form:null});
      await this.refresh(); this.say("已恢复使用社区默认设置。");
    } catch(e) { this.say(e.message,true); }
    finally { this.setData({busy:false}); }
  },
  }
});
