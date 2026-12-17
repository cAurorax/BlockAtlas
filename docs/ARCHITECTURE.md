# 代码结构与设计模式

[文档目录](README.md) · [后端部署与接口](SERVICES.md) · [开发与验收](DEVELOPMENT.md) · [项目首页](../README.md)

项目按**社区业务、本机游戏、客户端**分工。改登录、发帖和可见性规则先看 `backend/`，改整合包、助手和游戏能力先看 `atlas/`，改页面只需要相应客户端。三种运行模式复用同一组业务模块。

## 运行边界

开发机默认以 `standalone` 运行，便于离线演示。部署到不同电脑时，在服务器上运行 `cloud`，在玩家电脑上运行 `local`。浏览器打开本地服务，社区请求由它转发，游戏目录、Java 和进程操作留在本机。小程序直接使用社区接口。启动命令、服务契约与部署限制见[后端部署与接口](SERVICES.md)。

```mermaid
flowchart LR
    Desktop[desktop 与 frontend] --> Local[本地网关 atlas.gateway]
    Local --> Game[游戏实例与文件系统]
    GameChat[游戏内助手] -->|临时令牌和本机地址| Local
    Local --> DeviceDB[(任务、配置与快照)]
    Local -->|会话认证、读草稿、发布截图、发送脱敏证据| Cloud[社区服务 backend 与 atlas]
    Mini[小程序与社区网页] --> Cloud
    Cloud --> Pack[整合包与版本 atlas.packs]
    Cloud --> Social[社区与好友 backend.posts 与 backend.friends]
    Cloud --> Chat[AI 会话与工具 atlas.ai]
    Pack --> Store[(社区 SQLite)]
    Social --> Store
    Chat --> Store
    Chat --> Model[模型服务]
    Chat --> Wiki[内置的本地 Wiki 索引]
    Pack --> Provider[Modrinth]
```

## 入口与依赖

旧文件名与新模块的对应关系见[目录迁移指南](PROJECT_LAYOUT.md)。

[ASGI 入口](../atlas/server.py)把环境变量交给 [create_application](../atlas/application.py)。单元测试直接向工厂传入临时目录。只导入工厂可以安全地检查模块，导入 `atlas.server` 则会创建默认应用和数据目录。

| 入口 | 负责装配 | 保持的边界 |
| --- | --- | --- |
| [社区核心](../backend/main.py) | [认证](../backend/auth/routes.py)、[媒体](../backend/media/routes.py)、[帖子](../backend/posts/routes.py)、[讨论](../backend/posts/discussion_routes.py)、好友和管理 | 核心可以独立创建，依靠[共享策略](../backend/core/policy.py)判断可见性、过滤内容和写审计。核心不导入 `atlas` |
| [社区扩展](../atlas/application.py) | `install` 初始化工作台数据、资源目录、聊天、助手、举报、监控与网页 | 仅 `cloud` 提供设备读取整合包的接口。仅 `standalone` 将游戏操作和社区数据放进同一个应用 |
| [本机网关](../atlas/gateway/local.py) | 调用 `register_local` 安装启动、联机、世界管理，提供本机缓存和页面 | 每次向社区核验当前用户。通用转发路由最后注册，本机路径不能误发到远程。无需导入模型配置和社区应用 |
| [Web 资源](../atlas/core/ui_assets.py) | 按内容摘要发布 HTML、JS 和 CSS，玩家、管理台、取包页各有启动模块 | 重启提供页面的服务后生效。玩家页通过 [player-client.js](../frontend/js/app/player-client.js) 共享请求和会话，视图切换时独立保留助手。详见 [Web 入口](WEB_SHELL.md) |

### 社区如何关联整合包

核心识别帖子和媒体。个人资料、整合包版本由扩展维护。装配时传入冻结的 [CommunityFeatures](../backend/core/contracts.py)，绑定 Cookie 名、媒体请求的凭据优先级、会话补充字段、保存与批量读取关联内容的函数，以及“只看整合包”筛选表达式。表达式只能来自受信任的装配代码。

1. [帖子写入](../backend/posts/service.py)开启事务，检查作者、媒体归属及是否已被其他帖子占用。
2. [关联处理](../atlas/social/post_links.py)使用调用方传入的同一连接写入版本信息。它不自行提交。失败时由调用方整体回滚，原媒体仍可用。
3. 列表先选出当前玩家能看的帖子，再按本页 ID 批量读取关联内容。请求体和查询参数不能决定授权范围。

### 防止模块重新耦合

[依赖检查](../tests/integration/quality/verify_architecture.py)解析生产 Python 模块的静态导入，包括函数内的延迟导入，检查环路、反向依赖及误引测试工具。动态导入和运行时状态由[分模式检查](../tests/integration/quality/verify_api_contract.py)与[双服务测试](../tests/integration/clients/verify_services.py)覆盖关键路径。[网页检查](../tests/integration/quality/verify_web_modules.py)在 Node 中链接三个入口及其依赖，检查导出和样式文件，再用无头浏览器验证交互。

## 设计选择

| 场景 | 项目采用的做法 | 修改时关注什么 |
| --- | --- | --- |
| 组装应用 | 工厂函数与依赖注入。模块提供 `register_*` 或已有的 `install` 函数 | 在装配入口注册一次。保留路由匹配顺序和授权依赖，避免子模块反向导入应用实例 |
| 资源服务 | [CatalogService 与 ModProvider](../atlas/resources/providers.py) 分离目录业务和上游实现。测试可注入固定响应 | 兼容性筛选先于分页。保持查询条件、偏移量、总数一致 |
| 工作台操作 | [路由](../atlas/workbench/routes.py) 接受请求，[操作处理](../atlas/workbench/actions.py) 协调预览、依赖和写入，[领域服务](../atlas/packs/service.py) 统一操作组件、版本、锁定与标签 | 保持请求重放、并发校验与事务提交的相对顺序。草稿、命名方案和项目提交分别保存 |
| 前端页面 | 显式传入共享视图依赖。页面模块持有局部状态，[分页组件](../frontend/js/resources/resource-pager.js) 由 Mod 和光影包共用 | 更新列表时保留搜索条件、输入与焦点。异步请求返回前先确认页面仍挂载且请求仍有效 |
| 助手修改 | [工具分派](../atlas/ai/tools/assistant.py) 根据页面提供上下文，[方案校验](../atlas/ai/tools/plans.py) 检查归属和版本 | 只传选中内容和必要信息。需要确认的操作先展示预览，过期草稿必须重新检查 |
| 工坊指南和推荐 | [指南工具](../atlas/ai/tools/guide/tool.py) 检索操作步骤，[推荐包](../atlas/ai/recommendations/) 排序并核验资源，[工作台](../atlas/workbench/recommendations.py) 维护卡片和来源 | 指南结果只供模型使用。推荐不写入草稿。详见[工具维护手册](ASSISTANT_TOOLS.md) |
| 本机安装 | [下载包](../atlas/launch/downloads/) 生成安装计划，[任务控制](../atlas/launch/runtime.py) 执行最后的取消检查 | 普通文件禁止覆盖。数字资源索引在依赖就绪后单独备份并更新，详见[重装流程](GAME_LAUNCH.md#重装与索引更新) |

## 按功能定位

| 要改的内容 | 客户端 | 服务端 |
| --- | --- | --- |
| 动态、楼中楼、好友及后台 | [评论](../frontend/js/social/comments.js)、[聊天](../frontend/js/chat/chat.js)、[管理视图](../frontend/js/admin.js) | [讨论接口](../backend/posts/discussion_routes.py)、[好友接口](../backend/friends/routes.py)、[后台接口](../backend/admin/routes.py)、[举报审核](../atlas/admin/reports.py)、[聊天分享](../atlas/chat/shares.py) |
| 资源与光影 | [资源库](../frontend/js/resources/library-view.js)、[光影](../frontend/js/resources/shader-library.js) | [资源接口](../atlas/resources/library_routes.py)、[元数据更新](../atlas/packs/catalog.py)、[光影目录](../atlas/resources/shaders.py)、[光影草稿](../atlas/packs/shaderpacks.py) |
| 整合包 | [工作台](../frontend/js/packs/bench-view.js)、[版本树](../frontend/js/packs/pack-projects.js) | [依赖与冲突](../atlas/packs/rules.py)、[项目](../atlas/packs/projects.py)、[三方合并](../atlas/packs/merge.py)、[导出](../atlas/packs/bundle_routes.py)、[广场版本](../atlas/social/postpacks.py) |
| 助手与模型 | [聊天交互](../frontend/js/assistant/ai-workshop.js)、[选取](../frontend/js/assistant/assistant-picker.js) | [会话与流式请求](../atlas/workbench/threads.py)、[模型配置](../atlas/ai/settings.py)、[模型通信](../atlas/ai/providers/transport.py)、[工具协议](../atlas/ai/tools/protocol.py)、[画面分析](../atlas/ai/vision.py) |
| 安装、运行、联机与存档 | [启动页](../frontend/js/launch/launch.js)、[安装和状态面板](../frontend/js/launch/launch-panels.js)、[日志弹窗](../frontend/js/launch/launch-diagnostics.js)、[目录同步](../frontend/js/packs/directory-sync.js) | [启动编排](../atlas/launch/startup.py)、[日志解析](../atlas/launch/log_parser.py)、[联机](../atlas/coop/server.py)、[世界存档](../atlas/worlds/routes.py) |
| 游戏内聊天与知识库 | [Fabric 客户端](../game-assistant/README.md) | [本机授权](../atlas/launch/game_chat.py)、[Wiki 检索](../atlas/wiki/)、[可选索引](WIKI.md) |
| 其他客户端 | [小程序页面](../miniprogram/pages/)、[共享组件](../miniprogram/components/)、[桌面壳](../desktop/Player.cs) | [小程序请求封装](../miniprogram/utils/api.js) 调用同一 API。桌面服务由 [service_entry.py](../desktop/service_entry.py) 启动 |

## 数据在哪里

[核心库](../backend/database/connection.py)与[工作台存储](../atlas/core/storage.py)分别管理各自的表和迁移版本。首次初始化资源表时，[版本清单](../mc-demo/catalog.js) 提供内置 Mod 的版本、依赖和文件元数据，[展示信息](../atlas/resources/sources.json) 补充图标与说明。两份文件都随源码分发，打包服务时要保留各自的相对路径。

| 数据 | 默认位置与生命周期 |
| --- | --- |
| 源码运行的社区数据 | `atlas/data/` 下的 `shiguang.db` 和 `uploads/`。用 `ATLAS_DATA` 覆盖根目录。拆分模式使用各自的数据根目录，详见[部署说明](SERVICES.md) |
| 设备和任务 | `local` 的设备库 `device.sqlite3` 按社区地址隔离。任务记录由[任务管理器](../atlas/launch/tasks.py)写入 `local-runtime.sqlite3` |
| 可重建缓存与统计 | `resource-cache.sqlite3` 保存资源缓存，`operations.sqlite3` 保存社区运行聚合数据。设置页清缓存不会删除草稿或游戏 |
| 桌面版社区数据 | `%LOCALAPPDATA%\BlockAtlas\StudioRelease\data`。源码与桌面版默认使用不同目录 |
| 启动设置和安装位置 | [spec.py](../atlas/launch/spec.py) 读取 `ATLAS_MVP_ROOT`，默认用本机应用数据目录下的 `BlockAtlas/mvp`。玩家可另选安装目录。详见[目录同步](GAME_LAUNCH.md#目录同步) |
| 导出文件 | `.mrpack` 包含版本索引、文件地址和校验信息。接收方安装时需要联网下载对应文件 |
| 模型配置 | 个人配置、社区默认值和测试进程的临时配置由服务端解析。详见[助手](assistant.md)和[日志配置](GAME_LAUNCH.md#模型配置优先级) |

### 演示数据

[命令入口](../scripts/seed.py)创建默认应用，再调用[演示数据函数](../atlas/core/demo_data.py)。测试直接传入临时应用，避免为准备样例而连接开发库。写入时在事务内判断用户表是否为空。演示版本只关联本次新建的帖子，服务重启不会重新添加已移除的示例整合包。独立本机网关不能初始化社区账号。

### 数据库启动顺序

在开启写事务之前，[数据库工具](../backend/database/migrations.py)配置 WAL。两个进程首次打开同一目录时，切换日志模式可能遇到短暂锁冲突，仅对此步骤的忙或锁定错误做有限重试。随后以模块名和版本记录迁移，每次先取得写锁，再判断是否已应用。检查旧列、补列、回填和登记版本在同一事务完成。业务写入失败交由调用者决定是否重试。

新增模块可用 `schema` 执行多条建表语句，带条件的数据变更使用 `migration`。避免在迁移事务中调用可能提前提交的 `executescript`。示例和复测见[存储测试](../tests/unit/test_storage.py)。

## 跟踪一次修改

例如，玩家在资源库输入第 12 页。分页组件先校验页码，Mod 视图将其转换成从 0 开始的偏移量 `132`，光影视图直接发送 `page=12`。两者都请求 12 项。服务返回后，仅当前请求可以替换结果列表。点击 Mod 详情前保存筛选和滚动位置，返回时重建原列表。相关回归见 [verify_online_search.py](../tests/integration/resources/verify_online_search.py) 和 [vanilla.cjs](../tests/browser/clients/vanilla.cjs)。
