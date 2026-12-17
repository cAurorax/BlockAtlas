const api = require("../../utils/api");
const topics = require("../../utils/topics");
Page({
  addTag(){return topics.addTag(this)},
  removeTag(e){topics.removeTag(this,e.currentTarget.dataset.tag)},
  togglePack() { if(!this.data.commit)this.setData({attach:!this.data.attach}); },
  data: {
    id: null, commit:null, failure:"",
    content: "",
    title: "", attach:false,tags: [],pendingTag:"",
    visibilityIndex: 0,
    visibilities: ["公开", "好友可见", "仅自己"],
    media: [],
    busy: false,
  },
  async onLoad(options) {
    if(!options.id&&!options.commit)return;
    this.setData({busy:true});
    try {
      if(options.commit){
        const state=await api.request("/pack/projects");
        const commit=state.commits.find(c=>c.id===Number(options.commit));
        if(!commit||state.project?.id!==Number(options.project))
          throw new Error("项目已切换，请回到工作台重新选择版本");
        this.setData({commit:{...commit,project:state.project.name},attach:true,
          title:state.project.name,content:commit.message});
      }
      if (options.id) {
        const p = await api.request("/posts/" + options.id);
        this.setData({
          id: p.id,
          attach: !!this.data.commit || (options.attach==="1" && !!p.pack),
          title: p.title||"",
          content: p.content,
          tags: p.tags,
          visibilityIndex: ["public", "friends", "private"].indexOf(
            p.visibility,
          ),
          media: p.media.map((m) => ({ ...m, src: api.mediaUrl(m.url) })),
        });
        wx.setNavigationBarTitle({ title: "编辑动态" });
      }
    } catch(e) {
      this.setData({failure:e.message});
    } finally {this.setData({busy:false})}
  },
  input(e) {
    this.setData({ [e.currentTarget.dataset.key]: e.detail.value });
  },
  visibility(e) {
    this.setData({ visibilityIndex: Number(e.detail.value) });
  },
  choose() {
    if (this.data.busy) return;
    const count = 9 - this.data.media.length;
    if (count <= 0) {
      api.error(new Error("最多添加 9 个媒体"));
      return;
    }
    wx.chooseMedia({
      count,
      mediaType: ["image", "video"],
      sourceType: ["album", "camera"],
      maxDuration: 60,
      success: async (result) => {
        this.setData({ busy: true });
        wx.showLoading({ title: "正在上传" });
        try {
          for (const file of result.tempFiles) {
            if (file.size > 50 * 1024 * 1024)
              throw new Error("单个文件不能超过 50 MB");
            const m = await api.upload(file.tempFilePath);
            this.setData({
              media: this.data.media.concat({ ...m, src: api.mediaUrl(m.url) }),
            });
          }
        } catch (e) {
          api.error(e);
        } finally {
          wx.hideLoading();
          this.setData({ busy: false });
        }
      },
    });
  },
  remove(e) {
    if (this.data.busy) return;
    this.setData({
      media: this.data.media.filter((m) => m.id !== e.currentTarget.dataset.id),
    });
  },
  async submit() {
    if (this.data.busy || this.data.failure || !this.addTag()) return;
    this.setData({ busy: true });
    try {
      const d = this.data;
      await api.request(
        "/posts" + (d.id ? "/" + d.id : ""),
        d.id ? "PUT" : "POST",
        {
          title: d.title, content: d.content,
          attach_pack:d.attach,pack_commit_id:d.commit?.id,tags: d.tags,
          visibility: ["public", "friends", "private"][d.visibilityIndex],
          media_ids: d.media.map((m) => m.id),
        },
      );
      wx.showToast({ title: "已保存" });
      wx.navigateBack();
    } catch (e) {
      api.error(e);
    } finally {
      this.setData({ busy: false });
    }
  },
});
