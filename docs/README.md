# 方块工坊文档目录

[项目首页](../README.md) · [启动和演示账号](../README.md#快速开始) · [开发与验收](DEVELOPMENT.md)

## 使用与演示

| 我想做什么 | 从这里开始 |
| --- | --- |
| 浏览广场、理解热度和排序 | [推荐算法与浏览统计](FEED_RECOMMENDATIONS.md)说明推荐信号、冷启动和分批加载 |
| 发布图片和视频 | [媒体压缩](MEDIA_COMPRESSION.md)说明画质、压缩条件和 FFmpeg 配置 |
| 从选文、视频、资源或日志向助手提问 | [工坊助手](assistant.md)介绍[模型设置](assistant.md#模型配置)、[右键引用](assistant.md#引用网页里的文字)、联网工具和修改确认 |
| 查找 Mod、搭配 Iris 与光影 | [资源与光影](SHADER_RESOURCES.md)说明兼容版本、元数据和导出 |
| 控制资源库的磁盘用量 | [分级缓存](SHADER_RESOURCES.md#资源库缓存)说明容量、清理和 Edge 实测结果 |
| 修复版本冲突和缺失前置 | [Fabric 依赖解析与修复](dependency-resolution.md)说明锁定、修复预览、缓存与校验 |
| 核对下载文件与依赖 | [安装前版本核验](install-verification.md)说明下载前的联网检查和失败处理 |
| 保存可用版本，试验不同玩法 | [整合包项目](PACK_PROJECTS.md)演示提交、分支、合并、恢复和分享 |
| 安装、同步目录或定位启动失败 | [启动游戏](GAME_LAUNCH.md)说明安装、Java、内存、备份和日志 |
| 对照网页和小程序演示 | [界面验收](vanilla-ui.md)列出场景、截图和复测步骤 |

## 模块维护

| 负责范围 | 设计说明与复测入口 |
| --- | --- |
| 页面、跳转和登录状态 | [Web 入口](WEB_SHELL.md)讲解玩家端、管理台和取包页的边界 |
| 动态图片和截图画廊 | [图片预览](PHOTO_PREVIEW.md)说明缩放、平移、切图和接入方式 |
| 私聊、群聊、分享和已读 | [好友与聊天](CHAT.md)说明权限、未读数和跨会话更新 |
| 举报、审核与资源评价 | [审核与反馈](MODERATION.md)说明工单处理、审计和并发限制 |
| 资源、草稿与发布版本 | [资源和整合包维护](PACK_RESOURCES.md)说明目录、写入事务和版本选择 |
| 邀请好友加入单人世界 | [联机大厅](COOP.md)说明 Radmin 管理、对局域网开放和直接连接 |
| 世界存档与截图 | [存档和画廊](WORLDS.md)说明路径、快照和跨服务发布 |
| AI 工具与原版知识 | [助手](assistant.md) · [工具调度](ASSISTANT_TOOLS.md) · [分页与筛选](AI_RECOMMENDATIONS.md) · [会话记忆](AI_MEMORY.md) · [推荐与重试](AI_INTERACTIONS.md) · [本地 Wiki](WIKI.md) · [游戏内聊天组件](../game-assistant/README.md) |
| 其他客户端 | [微信小程序](MINIPROGRAM.md) · [Windows 桌面端](DESKTOP.md) |

## 开发与课程交付

| 资料 | 内容 |
| --- | --- |
| [项目目录与迁移指南](PROJECT_LAYOUT.md) | 查找旧文件的新位置、选择开发入口、核对导入规则，查看[本轮验证](PROJECT_LAYOUT.md#本轮验证) |
| [后端部署与接口](SERVICES.md) | 单机与双服务启动、工作台与会话、实例、任务和故障处理 |
| [架构与设计模式](ARCHITECTURE.md) | 进程边界、模块职责、数据目录与一次分页请求的流程 |
| [开发与验收](DEVELOPMENT.md) | 环境、测试选择、代码与文档约定、合并前检查 |
| [上轮集成记录](VERIFICATION.md) | 重构前后的验证、独立环境复测、接口比较和人工检查边界 |
| [界面设计](DESIGN.md) · [贴图来源](../frontend/vanilla/README.md) | 视觉规范、动画、键盘操作和素材使用说明 |
| [用户故事](user-stories/README.md) · [可执行清单](user-stories/stories.json) | 课程需求、接口断言、执行顺序和验收报告 |
