const api = require("../../utils/api");
const reportPost = require("../../utils/report");
Page({
  clipTime(e) {
    if (!this.clipTimes) this.clipTimes = {};
    this.clipTimes[e.currentTarget.dataset.media] = e.detail.currentTime;
  },
  authorHome(e){wx.navigateTo({url:'/pages/player/player?uid='+e.currentTarget.dataset.uid})},
 release(){wx.navigateTo({url:"/pages/release/release?pid="+this.data.id+"&vid="+this.data.post.pack.id})},
  report() {
    reportPost(this.data.post, () => this.setData({"post.my_report_pending":true}));
  },
  data: {
    id: 0,
    post: null,
    user: null,
    scores: ["1 星", "2 星", "3 星", "4 星", "5 星"],
  },
  onLoad(options) {
    this.setData({ id: Number(options.id), user: getApp().globalData.user });
  },
  onShow() {
    this.load();
  },
  async load() {
    try {
      const p = await api.request("/posts/" + this.data.id);
      this.setData({post: {...api.decorate(p),hasClip:p.media.some(x=>x.kind === "video")}});
    } catch (e) {
      api.error(e);
    }
  },
  async rate(e) {
    try {
      await api.request("/posts/" + this.data.id + "/rating", "PUT", {
        score: Number(e.detail.value) + 1,
      });
      await this.load();
      wx.showToast({ title: "评分已保存" });
    } catch (e) {
      api.error(e);
    }
  },
  edit() {
    wx.navigateTo({ url: "/pages/editor/editor?id=" + this.data.id });
  },
  async remove() {
    if (!(await api.confirm("删除动态及其评论、评分和媒体？此操作不可恢复。")))
      return;
    try {
      await api.request("/posts/" + this.data.id, "DELETE");
      wx.navigateBack();
    } catch (e) {
      api.error(e);
    }
  },
  preview(e) {
    wx.previewImage({ urls: [e.currentTarget.dataset.src] });
  },
});
