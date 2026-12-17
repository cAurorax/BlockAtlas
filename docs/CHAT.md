# 好友私聊、群聊与通知

[文档目录](README.md) · [架构与模块](ARCHITECTURE.md) · [开发与验收](DEVELOPMENT.md)

## 好友申请

[好友接口](../backend/friends/routes.py)区分自己、未添加、收到申请、已发送申请和已成为好友。双方同时发起时只保留一条申请。接收方接受或拒绝时，数据库在同一条语句中核对申请编号、接收人和待处理状态。多个页面同时处理时，只有一个请求能成功。关系变化后重新读取好友列表。相关回归见[社区角色测试](../tests/unit/test_community_roles.py)。

## 修改入口

- `atlas/chat/routes.py` 注册路由。私聊用 `guard` 检查好友关系，收到的邀请和分享用 `incoming` 同时约束发送者、接收者与消息类型。置顶支持双向消息。群聊用 `room_of` 检查成员或群主，操作单条群消息用 `room_message` 同时约束群号与消息号。群聊列表已按成员过滤，列表和历史才需要加载成员详情。
- POST 用 `write()` 在同一 SQLite 写事务内鉴权、检查状态并提交。并发处理同一邀请时仅首次成功，其余返回 409。耗时的外部调用应放在事务外。表结构由 `backend.database.migrations.schema` 分别跟踪 `chat` 和 `notifications`，升级请追加版本。
- `atlas/chat/shares.py` 生成公开卡片与服务端快照，并处理比较、选择补齐和冲突导入。群卡片隐藏预设名称和备注。发送时消息和 `pack_shares` 同事务落库。领取由 `atlas.packs.presets.receive_share` 按接收人记录回执，重复领取复用预设。仅好友可继承原预设信息。领取保留当前草稿，补齐和冲突导入会改动草稿。
- `frontend/js/chat/chat.js` 控制抽屉。刷新先校验会话对象，再丢弃早于已渲染请求的响应。切换会话后，旧的比较结果不会打开弹窗。

## 未读规则

私聊和群聊历史各返回最近 80 条，按本次读取的最大消息 ID 确认已读。私聊返回读取前的未读标记，群聊按成员维护只增不减的 `room_reads.last_read`。群消息计数排除本人。

`atlas/social/notifications.py` 独立汇集好友请求、私聊与邀请、群聊、评论、整包实测。各来源依次最多取 20、25、15 个群、20、20 条。`counts` 在汇总裁剪前统计，群聊按消息数计入 chat。`unread_count` 只统计排序后前 40 项中的未读项。`read-all` 仅推进评论和实测的时间标记，申请和待处理邀请持续显示到处理完成。

## 本地回归

在仓库根目录运行，浏览器依赖沿用项目的 Playwright 与 Edge 配置。

```powershell
.\.venv\Scripts\python.exe -B -m tests.verify_all --only chat chat_boundaries conflicts shader_chat social --require-browser
```

`chat_boundaries` 使用临时种子库和两个登录会话，覆盖并发邀请决策、卡片类型错误、跨群操作、退群权限和通知消退。
