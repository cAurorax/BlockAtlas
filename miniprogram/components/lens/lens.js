const api = require("../../utils/api");
Component({
  options:{styleIsolation:"apply-shared"},
  properties:{
    configured:{type:Boolean,value:false},
    enabled:{type:Boolean,value:false,observer(value){if(!value)this.setData({result:null})}},
  },
  data:{src:"",query:"",busy:false,rect:null,box:[0,0,1,1],result:null},
  methods:{
    choose() {
      if (this.data.busy) return;
      wx.chooseMedia({count:1,mediaType:["image"],success:r=>{
        const file = r.tempFiles[0];
        if (file.size > 8*1024*1024) return api.error(new Error("图片不能超过 8 MB"));
        this.setData({src:file.tempFilePath});
        this.reset();
      }});
    },
    measure() {
      wx.createSelectorQuery().in(this).select("#picture").boundingClientRect(r=>{this.frame=r;}).exec();
    },
    start(e) {
      if (this.data.busy) return;
      this.measure();
      const point = e.touches[0];
      this.anchor = [point.clientX,point.clientY];
    },
    move(e) {
      const f = this.frame;
      if (!f || !f.width || !f.height || !this.anchor || this.data.busy) return;
      const p = e.touches[0];
      const span = (a,b,offset,size)=>[a,b].map(v=>Math.max(0,Math.min(1,(v-offset)/size))).sort((x,y)=>x-y);
      const [l,r] = span(this.anchor[0],p.clientX,f.left,f.width);
      const [t,b] = span(this.anchor[1],p.clientY,f.top,f.height);
      this.setData({result:null,box:[l,t,r,b],
        rect:`left:${l*100}%;top:${t*100}%;width:${(r-l)*100}%;height:${(b-t)*100}%`});
    },
    end() { this.anchor = null; },
    reset() { this.setData({rect:null,box:[0,0,1,1],result:null}); },
    input(e) { this.setData({query:e.detail.value,result:null}); },
    models() { this.triggerEvent("configure"); },
    async submit() {
      if (!this.data.src || this.data.busy) return;
      if (!this.data.enabled)
        return api.error(new Error(this.data.configured?"当前模型不支持图片模态":"请先配置并启用模型"));
      const [l,t,r,b] = this.data.box;
      if (r-l < .01 || b-t < .01) return api.error(new Error("选区太小，请重新框选或使用全图"));
      this.setData({busy:true,result:null});
      try {
        const result = await api.searchImage(this.data.src, {
          box: JSON.stringify(this.data.box), query: this.data.query, online: "true",
        });
        if (this.data.enabled) this.setData({result});
      } catch (e) {
        api.error(e);
      } finally {
        this.setData({busy:false});
      }
    },
    add(e) {
      this.triggerEvent("preview",e.currentTarget.dataset);
    },
    bench() { api.tab("bench"); },
  },
});
