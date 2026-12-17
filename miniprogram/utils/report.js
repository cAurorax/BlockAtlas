const api = require("./api");

function report(post, onPending, isComment = false) {
  if (!post || post.my_report_pending || post.user_id === getApp().globalData.user?.id) return;
  wx.showModal({
    title: isComment ? "举报评论" : "举报帖子",
    editable: true,
    placeholderText: "请填写举报理由，最多 250 字",
    confirmText: "提交举报",
    async success(result) {
      if (!result.confirm) return;
      const reason = (result.content || "").trim();
      if (!reason || Array.from(reason).length > 250) {
        wx.showToast({title:"请填写 1 至 250 字的理由", icon:"none"});
        return;
      }
      try {
        const saved = await api.request((isComment ? "/comments/" : "/posts/") + post.id + "/report", "POST", {reason});
        onPending();
        wx.showToast({title:saved.duplicate ? "已在审核中" : "举报已提交", icon:"none"});
      } catch (error) {
        api.error(error);
      }
    },
  });
}

module.exports = report;
