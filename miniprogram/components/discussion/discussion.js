const api = require("../../utils/api");
const reportItem = require("../../utils/report");

function group({id, floor, replies, ...comment}) {
  return {id, floor, rows:[{id, ...comment}, ...replies.items], left:replies.remaining};
}

Component({
  options: {styleIsolation: "apply-shared"},
  properties: {pid:Number, owner:Number, locked:Boolean, inline:Boolean},
  data: {
    groups:[], total:0, left:0, busy:false, collapsed:false,
    content:"", reply:null, focused:false, user:null, initial:true,
  },
  lifetimes: {
    attached() {
      this.setData({user:getApp().globalData.user});
      this.load();
    },
  },
  methods: {
    count(total) {
      this.setData({total});
      if (this.data.inline) this.triggerEvent("count", {total});
    },
    async run(action) {
      if (this.data.busy) return;
      this.setData({busy:true});
      try { await action(); }
      catch (e) { api.error(e); }
      finally { this.setData({busy:false}); }
    },
    async page(index = -1, reset = false) {
      const {pid, groups, inline} = this.data;
      const thread = groups[index];
      let path = "/posts/" + pid + "/discussion?limit=" + (inline ? 3 : 5);
      if (thread) path += "&root=" + thread.id;
      const rows = thread ? thread.rows : groups;
      if (!reset && rows.length > (thread ? 1 : 0)) path += "&before=" + rows[rows.length - 1].id;
      const data = await api.request(path);
      const prior = reset ? rows.slice(0, thread ? 1 : 0) : rows;
      if (thread) {
        this.setData({[`groups[${index}]`]: {...thread, rows:prior.concat(data.items), left:data.remaining}});
      } else {
        this.setData({groups:prior.concat(data.items.map(group)), left:data.remaining, initial:false, collapsed:false});
      }
      this.count(data.total);
    },
    load(e) {
      const index = e?.currentTarget.dataset.index;
      return this.run(() => this.page(index, this.data.collapsed));
    },
    fold() {
      if (this.data.busy) return;
      if (this.data.inline) return this.triggerEvent("fold");
      if (this.data.collapsed) return this.load();
      this.setData({collapsed:true,reply:null});
    },
    foldReplies(e) {
      if (this.data.busy) return;
      const i = e.currentTarget.dataset.index;
      const f = this.data.groups[i];
      this.setData({[`groups[${i}]`]: {...f, rows:[f.rows[0]], left:f.left + f.rows.length - 1}});
      if (this.data.reply?.i === i) this.cancelReply();
    },
    input(e) { this.setData({content:e.detail.value}); },
    blur() { this.setData({focused:false}); },
    reply(e) {
      if (this.data.busy) return;
      const {i,j} = e.currentTarget.dataset;
      const {nickname,id} = this.data.groups[i].rows[j];
      this.setData({reply:{i,id,nickname},focused:true});
    },
    cancelReply() { this.setData({reply:null}); },
    send() {
      const {pid,content,reply,groups} = this.data;
      if (!content.trim()) return;
      return this.run(async () => {
        const data = await api.request("/posts/" + pid + "/comments", "POST", {content,parent_id:reply?.id || null});
        const patch = {content:"",reply:null,collapsed:false};
        if (reply) {
          const [head,...replies] = groups[reply.i].rows;
          patch[`groups[${reply.i}].rows`] = [head,data.comment,...replies];
        } else {
          patch.groups = [{id:data.id,floor:data.floors,rows:[data.comment],left:0}, ...groups];
        }
        this.setData(patch);
        this.count(data.total);
      });
    },
    updateRow(id, patch) {
      for (const [i, group] of this.data.groups.entries()) {
        const j = group.rows.findIndex(row => row.id === id);
        if (j < 0) continue;
        this.setData({[`groups[${i}].rows[${j}]`]:{...group.rows[j], ...patch}});
        return;
      }
    },
    report(e) {
      const {i,j} = e.currentTarget.dataset;
      const row = this.data.groups[i].rows[j];
      reportItem(row, () => this.updateRow(row.id, {my_report_pending:true}), true);
    },
    async like(e) {
      const {i,j} = e.currentTarget.dataset;
      const row = this.data.groups[i].rows[j];
      if (!this.liking) this.liking = new Set();
      if (this.liking.has(row.id)) return;
      this.liking.add(row.id);
      try {
        const data = await api.request("/comments/" + row.id + "/like","PUT",{enabled:!row.liked});
        this.updateRow(row.id, data);
      } catch (e) { api.error(e); }
      finally { this.liking.delete(row.id); }
    },
    remove(e) {
      const {i,j} = e.currentTarget.dataset;
      const row = this.data.groups[i].rows[j];
      return this.run(async () => {
        if (!(await api.confirm("删除此评论及其回复？"))) return;
        const data = await api.request("/comments/" + row.id,"DELETE");
        this.count(data.total);
        this.cancelReply();
        await this.page(j > 0 ? i : -1, true);
      });
    }
  },
});
