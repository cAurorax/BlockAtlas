const api=require('../../utils/api');

Page({
  data:{v:null,note:'',choices:['成功','异常','未启动'],idx:0,evidence:'',busy:false,tree:[],loading:true,error:'',
    collapsed:false,forking:false,projectName:""},
  onLoad(o){
    this.notes=new Map();
    this.pid=Number(o.pid);
    this.vid=Number(o.vid);
  },
  onShow(){return this.load()},
  path(pid=this.pid,vid=this.vid){return '/posts/'+pid+'/packs/'+vid},
  load(){return this.showVersion(this.pid,this.vid)},
  async showVersion(pid,vid){
    const seq=this.seq=(this.seq||0)+1;
    const path=this.path(pid,vid);
    this.setData({loading:true,error:''});
    try{
      const [v,tree]=await Promise.all([api.request(path),api.request(path+'/tree')]);
      if(seq!==this.seq)return;
      v.trials=v.trials.map(t=>({...t,media:(t.evidence?.media||[]).map(m=>({...m,src:api.mediaUrl(m.url)}))}));
      const {note,idx,evidence}=this.data;
      if(this.data.v)this.notes.set(this.vid,{note,idx,evidence});
      this.pid=pid;
      this.vid=vid;
      this.setData({v,...(this.notes.get(vid)||{note:'',idx:0,evidence:''}),forking:false,
        projectName:Array.from(v.title).slice(0,40).join(''),
        tree:tree.nodes.map(n=>({...n,indent:Math.min(n.depth,7)*20,current:n.id===v.id}))});
    }catch(e){
      if(seq!==this.seq)return;
      if(this.data.v)api.error(e);
      else this.setData({error:e.message});
    }
    finally{if(seq===this.seq)this.setData({loading:false})}
  },
  collapseTree(){this.setData({collapsed:!this.data.collapsed})},
  openNode(e){
    if(this.data.busy)return;
    const {pid,vid}=e.currentTarget.dataset;
    if(vid!==this.vid||this.data.loading)return this.showVersion(Number(pid),Number(vid));
  },
  toggleFork(){if(!this.data.busy&&!this.data.loading)this.setData({forking:!this.data.forking})},
  async fork(){
    if(this.data.busy||this.data.loading)return;
    const name=this.data.projectName.trim();
    if(!name)return api.error(new Error('请输入项目名称'));
    this.setData({busy:true});
    try{
      await api.request('/pack/projects/fork','POST',{name,post_id:this.pid,version_id:this.vid});
      api.tab('bench');
    }catch(e){api.error(e)}
    finally{this.setData({busy:false})}
  },
  update(){
    if(this.data.busy||this.data.loading)return;
    if(this.data.v?.can_update)wx.navigateTo({url:'/pages/editor/editor?id='+this.pid+'&attach=1'});
  },
  input(e){this.setData({[e.currentTarget.dataset.key]:e.detail.value})},
  async copyPreset(){
    if(this.data.busy||this.data.loading||this.data.v?.saved)return;
    this.setData({busy:true});
    try{
      const copy=await api.request(this.path()+'/preset','POST');
      this.setData({'v.saved':copy.name});
      wx.showToast({title:'已添加到方案'});
    }catch(e){api.error(e)}
    finally{this.setData({busy:false})}
  },
  async submit(){
    if(this.data.busy||this.data.loading)return;
    this.setData({busy:true});
    try{
      await api.request(this.path()+'/trials','POST',{outcome:this.data.choices[this.data.idx],note:this.data.note,
        evidence_post_id:this.data.evidence?Number(this.data.evidence):null});
      this.setData({note:'',evidence:''});
      await this.load();
    }catch(e){api.error(e)}
    finally{this.setData({busy:false})}
  }
});
