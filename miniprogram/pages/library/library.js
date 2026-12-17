const api = require("../../utils/api");
Page({
  data: {
    items: [], shown: [], saved: [], mods: [], section:"all",
    q:"", link:"", found:null, busy:false, importing:false, loading:true, failure:"",
    active:"", notes:[], note:"", outcome:0, outcomes:["成功","异常","未启动"],
  },
  onShow() {
    const app = getApp();
    if (app.globalData.findMod) {
      this.setData({section:"all", q:app.globalData.findMod});
      delete app.globalData.findMod;
    }
    this.load();
  },
  async load() {
    const version = this.version = (this.version || 0) + 1;
    this.setData({loading:true,failure:""});
    try {
      const [items,cards,pack] = await Promise.all(
        ["/library","/bookmarks?details=true","/pack"].map(path=>api.request(path)));
      if (version !== this.version) return;
      this.setData({items,saved:cards.map(x=>x.slug),projects:cards.filter(x=>x.project_only),mods:pack.mods});
      this.filter();
    } catch(e) { if (version === this.version) this.setData({failure:e.message}); }
    finally { if (version === this.version) this.setData({loading:false}); }
  },
  filter() {
    const {section,q,items,saved,mods} = this.data;
    const query = q.trim().toLowerCase();
    const rows = section === "saved" ? items.concat(this.data.projects || []) : items;
    const shown = rows.map(x=>({...x,saved:saved.includes(x.slug),added:mods.includes(x.slug)}))
      .filter(x=>section === "saved" ? x.saved : section === "draft" ? x.added : true)
      .filter(x=>[x.title,x.slug,x.description].join(" ").toLowerCase().includes(query));
    this.setData({shown});
  },
  select(e) {
    const section = e.currentTarget.dataset.section;
    this.queries = this.queries || {};
    this.queries[this.data.section] = this.data.q;
    this.setData({section,q:this.queries[section] || ""});
    this.filter();
  },
  input(e) {
    const k = e.currentTarget.dataset.key;
    this.setData({[k]:e.detail.value,...(k === "link" ? {found:null} : {})});
    if (k === "q") this.filter();
  },
  importer() { this.setData({importing:!this.data.importing}); },
  async lookup(e) {
    if (this.data.busy || !this.data.link.trim()) return;
    const commit = e.currentTarget.dataset.op === "import";
    this.setData({busy:true});
    try {
      const result = await api.request("/library/" + (commit?"import":"preview"),"POST",{link:this.data.link.trim()});
      if (!commit) return this.setData({found:result});
      this.setData({link:"",found:null,importing:false,section:"all",q:this.data.found.slug || ""});
      await this.load();
      wx.showToast({title:"已导入",icon:"none"});
    } catch(e) { api.error(e); }
    finally { this.setData({busy:false}); }
  },
  async readNotes(slug) {
    const result = await api.request("/library/"+encodeURIComponent(slug)+"/notes");
    if (this.data.active === slug) this.setData({notes:result.notes,reading:false});
  },
  async notes(e) {
    const slug = e.currentTarget.dataset.slug;
    if (this.data.active === slug) return this.setData({active:""});
    const item = this.data.items.find(x=>x.slug === slug);
    this.setData({active:slug,version:item.version,notes:[],note:"",outcome:0,reading:true});
    try { await this.readNotes(slug); }
    catch(e) { if (this.data.active === slug) this.setData({active:""});api.error(e); }
  },
  async update(e) {
    if (this.data.busy || this.data.loading) return;
    const {slug,op} = e.currentTarget.dataset;
    this.setData({busy:true});
    try {
      if (op === "bookmark") {
        const result = await api.request("/library/"+encodeURIComponent(slug)+"/bookmark","PUT");
        const saved = this.data.saved.filter(k=>k !== slug);
        if (result.saved) saved.push(slug);
        this.setData({saved});
      } else if (op === "note") {
        const {note,outcome,outcomes,version} = this.data;
        await api.request("/library/"+encodeURIComponent(slug)+"/notes","POST",{version,note,result:outcomes[outcome]});
        this.setData({note:""});
        await this.readNotes(slug);
        wx.showToast({title:"已保存实测",icon:"none"});
      } else if (op === "add") {
        const project = this.data.shown.find(x=>x.slug===slug && x.project_only);
        const pack = project ? await api.request("/library/quick-add","POST",{slug})
          : await api.request("/pack/action","POST",{op,value:slug,request_id:api.requestId()});
        if (project) await this.load();
        this.setData({mods:pack.mods});
        wx.showToast({title:"已加入草稿",icon:"none"});
      }
      this.filter();
    } catch(e) { api.error(e); }
    finally { this.setData({busy:false}); }
  },
  bench() { api.tab("bench"); },
});
