const api = require("../../utils/api");
const topics = require("../../utils/topics");
const hotbar = require("../../utils/hotbar");
const reportPost = require("../../utils/report");
Page({
  addTag(){return topics.addTag(this)},
  removeTag(e){topics.removeTag(this,e.currentTarget.dataset.tag)},
  clipTime(e) {
    if (!this.clipTimes) this.clipTimes = {};
    this.clipTimes[e.currentTarget.dataset.media] = e.detail.currentTime;
  },
  authorHome(e){wx.navigateTo({url:'/pages/player/player?uid='+e.currentTarget.dataset.uid})},
  data: {
    spinAngle:0,compass:"16", scopes:[{key:"all",label:"全部"},{key:"friends",label:"好友"},{key:"mine",label:"我的发布"}],
    filterOpen: false, hasFilter: false, applied: {},
    posts: [],
    scope: "all",
    q: "",
    tags: [],pendingTag: "",
    start: "",
    end: "",
    page: 1,
    total: 0,
    busy: false,
  },
  onLoad() {
    this.setData({portrait:Math.abs(Number(getApp().globalData.user?.id)||0)%3});
  },
  onShow() {
    const app = getApp();
    this.setData({viewerId:app.globalData.user?.id || 0});
    const scope = app.globalData.feedScope;
    delete app.globalData.feedScope;
    if (scope && scope !== this.data.scope) return this.showScope(scope);
    this.load(true);
  },
  onTabItemTap() { this.spin(); },
  spin(){hotbar.spin(this,true)},
  onUnload(){clearInterval(this.spinTimer)},
  scopeTap(e) { this.showScope(e.currentTarget.dataset.scope); },
  showScope(scope) {
    if (scope === this.data.scope || !this.data.scopes.some(item=>item.key===scope)) return;
    this.filters = this.filters || {};
    this.filters[this.data.scope] = this.data.applied;
    const applied = this.filters[scope] || {};
    this.setData({scope,applied,hasFilter:Object.values(applied).some(Boolean),filterOpen:false,
      posts:[],total:0,page:1,accountOpen:false});
    this.load(true);
  },
  onPullDownRefresh() {
    this.load(true).finally(() => wx.stopPullDownRefresh());
  },
  onReachBottom() {
    if (this.data.posts.length < this.data.total && !this.data.busy)
      this.load(false);
  },
  async load(reset) {
    if (!reset && this.data.busy) return;
    const stamp = (this.requestStamp || 0) + 1;
    this.requestStamp = stamp;
    this.setData({ busy: true });
    try {
      const page = reset ? 1 : this.data.page + 1;
      const args = { scope: this.data.scope, ...this.data.applied };
      const query = Object.keys(args).filter(k => args[k])
        .map(k => [].concat(args[k]).map(v=>k+"="+encodeURIComponent(v)).join("&")).join("&");
      const r = await api.request("/posts?" + query + "&page=" + page);
      if (this.requestStamp !== stamp) return;
      this.setData({
        posts: reset
          ? r.items.map(api.decorate)
          : this.data.posts.concat(r.items.map(api.decorate)),
        total: r.total,
        page,
      });
    } catch (e) {
      if (this.requestStamp === stamp) api.error(e);
    } finally {
      if (this.requestStamp === stamp) this.setData({ busy: false });
    }
  },
  input(e) {
    this.setData({ [e.currentTarget.dataset.key]: e.detail.value });
  },
  toggleFilter() {
    const {q = "", tag = [], start = "", end = ""} = this.data.applied;
    this.setData({filterOpen: !this.data.filterOpen, q, tags:tag, pendingTag:"", start, end});
  },
  search() {
    if(!this.addTag())return;
    const {q, tags, start, end} = this.data;
    if (start && end && start > end) return api.error(new Error("开始日期不能晚于结束日期"));
    const applied = {q: q.trim(), start, end};
    if(tags.length)applied.tag=tags;
    this.setData({applied, hasFilter: Object.values(applied).some(Boolean), filterOpen:false});
    this.load(true);
  },
  reset() {
    this.setData({ q: "", tags: [], pendingTag:"",start: "", end: "", applied: {}, hasFilter: false, filterOpen: false });
    this.load(true);
  },
  report(e) {
    const id = Number(e.currentTarget.dataset.id);
    reportPost(this.data.posts.find(post => post.id === id), () => {
      const i = this.data.posts.findIndex(post => post.id === id);
      if (i >= 0) this.setData({[`posts[${i}].my_report_pending`]:true});
    });
  },
  toggleComments(e) {
    const i = this.data.posts.findIndex(p => p.id === e.currentTarget.dataset.id);
    if (i >= 0) this.setData({[`posts[${i}].commentOpen`]:!this.data.posts[i].commentOpen});
  },
  commentCount(e) {
    const i = this.data.posts.findIndex(p => p.id === e.currentTarget.dataset.id);
    if (i >= 0) this.setData({[`posts[${i}].comment_count`]:e.detail.total});
  },
  detail(e) {
    wx.navigateTo({
      url: "/pages/detail/detail?id=" + e.currentTarget.dataset.id,
    });
  },
  publish() {
    wx.navigateTo({ url: "/pages/editor/editor" });
  },
  profile() { this.setData({accountOpen:!this.data.accountOpen}); },
  onHide() { clearInterval(this.spinTimer);this.setData({accountOpen:false,compass:"16",spinAngle:0}); },
  myAccount(){this.setData({accountOpen:false});wx.navigateTo({url:'/pages/profile/profile'})},
  async signOut() {
    this.setData({ accountOpen: false });
    try {
      await api.logout();
    } catch (e) {
      api.error(e);
    }
  },
  preview(e) {
    wx.previewImage({ urls: [e.currentTarget.dataset.src] });
  },
});
