const api=require('../../utils/api');
Page({data:{pack:null,rows:[],text:'',busy:false,code:''},onShow(){this.load()},async load(){try{const [pack,mods]=await Promise.all([api.request('/pack'),api.request('/library')]);this.setData({pack,latestList:pack.messages.map(message=>message[2]).lastIndexOf('recommendations'),choices:(pack.recommendations||(pack.recommendation?[pack.recommendation]:[])).map(item=>({...item,added:pack.mods.includes(item.slug)})),rows:pack.mods.map(k=>({...mods.find(m=>m.slug===k),locked:pack.locks.includes(k)}))})}catch(e){api.error(e)}},
 input(e){this.setData({text:e.detail.value})},async act(e){if(this.data.busy)return;const {op,k}=e.currentTarget.dataset;this.setData({busy:true});try{const value=op==='chat'?this.data.text:k||'';
 if(!this.pending || this.pending.op!==op || this.pending.value!==value){
   this.pending={op,value,request_id:Date.now().toString(36)+'-'+Math.random().toString(36).slice(2)};
 }
 await api.request('/pack/action','POST',this.pending);
 this.pending=null;
 this.setData({code:'',text:''});await this.load()}catch(e){api.error(e)}finally{this.setData({busy:false})}},
 async exportPack(){try{const r=await api.request('/pack/export','POST');this.setData({code:r.code})}catch(e){api.error(e)}},copy(){wx.setClipboardData({data:this.data.code})},library(){wx.navigateTo({url:'/pages/library/library'})}
});
