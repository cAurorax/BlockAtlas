# 举报与资源反馈维护

[文档目录](README.md) · [架构与模块](ARCHITECTURE.md) · [开发与验收](DEVELOPMENT.md)

## 路由与数据

- `atlas/social/feedback.py` 保留原安装入口。可安装资源的收藏记录在 `saved`，按发布 ID 提示更新。仅有项目信息时写入 `saved_projects`，避免污染可安装目录。实测按用户、资源和版本覆盖，提交时在写事务内核对版本并调用 `backend.core.policy.filter_text`。
- `atlas/admin/reports.py` 管理举报提交、列表、关闭、证据查询和人工裁决。反馈入口调用 `install`，管理员入口调用 `install_decisions`，保持路由注册顺序。请求类型 `Reason` 和 `Decision` 均在该模块定义。
- [管理概览](../atlas/admin/moderation.py)提供 `GET /api/admin/workspace`，只返回待处理举报数 `pending` 和资源实测数 `plays`。工单列表直接读取 `GET /api/admin/reports`。
- 首次启动自动执行数据库迁移。`community` 第 4 版为评论增加下架标记与 `visible_comments` 视图。`reports` 第 2 版保留旧工单编号、时间和结案状态，分开约束每个用户的帖子举报和评论举报。资源反馈表仍为第 1 版。

## 管理台范围

[运营概览](screenshots/admin-dashboard.png)有三张指标卡，分别进入用户管理、帖子管理和待处理举报。打开旧书签 `/admin#library` 会回到概览。玩家在资源库查看 Modrinth 项目和版本，管理台不提供手动导入和改写说明的入口。

[人工核查工单](screenshots/admin-review.png)展示举报理由、原帖标题和正文。点击「查看完整帖子」可核查媒体，返回工单时保留已选决定和填写的原因。核查不读取模型配置，也不向模型发送举报或原帖内容。

以下管理接口已移除，单机版和社区版均返回 404。

- `POST /api/admin/reports/{rid}/summary`
- `PUT /api/admin/resources/{slug}/description`

玩家使用的 `/api/library` 系列接口保持不变。已有工单、资源数据和操作日志保留。

## 审核约定

玩家可在动态下方、详情页和楼中楼举报他人的内容。每个目标独立记录待审状态。举报一条评论不会把原帖标为已举报。玩家不能举报自己的内容，也不能通过评论 ID 举报无权查看的帖子中的评论。

| 举报对象 | 接口 | 下架结果 |
| --- | --- | --- |
| 帖子 | `POST /api/posts/{pid}/report` | 帖子管理以「已下架」覆盖原可见范围，恢复后沿用原范围 |
| 评论或回复 | `POST /api/comments/{comment_id}/report` | 只隐藏被举报内容，同一条评论的其他待审工单同时结案。直接回复改挂到其上一级，没有上一级时成为独立楼层 |

两类接口都接收 `reason`，去除首尾空格后须为 1 至 250 字。待处理期间重试返回 `duplicate=true` 并保留原理由。保留内容并结案后，再次有效举报会复用原工单 ID。工单列表中的 `comment_id` 为空时指向帖子，有值时同时返回[被举报评论](screenshots/admin-comment-review.png)的作者、原文和下架标记。管理员可以在工单中核对原文。评论下架后不再计入玩家端列表、通知、互动统计或推荐，也不能再点赞和回复。

同一浏览器内的同源管理台标签页通过 `BroadcastChannel` 通知彼此重新读取数据。通知不含工单和用户内容。切回帖子管理页或再次点击当前标签也会核对状态。筛选框和已填写的工单内容在刷新期间保留。

人工裁决提交 `observed = 举报 stamp + "|" + 帖子 updated_at`。已结案或版本不符返回 409，应刷新证据。编辑时间与举报时间记录到微秒，减少同一秒内连续更新造成的误判。`keep` 保留当前可见性，`hide` 下架。裁决、结案与 `backend.core.policy.audit` 在同一写事务中提交。旧版 `close` 只结案并记录日志，不核对版本。

## 回归

在仓库根目录设置好浏览器路径后运行以下 PowerShell 命令。

```powershell
.\.venv\Scripts\python.exe -B -m tests.verify_all --only verify moderation comment_reports report_ui comments operations personal_ai studio studio_ui ui api_contract vanilla_ui --require-browser
```

`verify_moderation` 在内存中模拟旧表和两次启动。它用 SQLite 触发器拒绝审计写入，检查下架与结案同时回滚，再移除触发器，验证重试只产生一条裁决日志。
