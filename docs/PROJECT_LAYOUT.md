# 项目目录与迁移指南

[文档目录](README.md) · [请求流程与模块定位](ARCHITECTURE.md) · [开发与验收](DEVELOPMENT.md)

## 从仓库根目录启动

首次运行按[快速开始](../README.md#快速开始)准备 Python 环境。Windows 可双击 [start.cmd](../start.cmd)。已激活虚拟环境时，以下命令会在用户表为空时创建演示账号，再启动单机服务。

```bash
python -m scripts.seed
python -m uvicorn atlas.server:app --host 127.0.0.1 --port 18182
```

打开 [玩家端](http://127.0.0.1:18182/)。要分开运行社区和本机网关，请按[部署说明](SERVICES.md)分别执行 `python -m scripts.dev_server` 并传入对应模式和数据目录。根目录启动脚本的默认数据目录仍为 `atlas/data/`，无需随代码搬迁数据库或上传文件。

### 更换端口

迁移前已启动的服务仍可能保留旧模块和静态资源路径。要使用新版，请关闭自己启动的旧服务再重开，或在仓库根目录新开一个 PowerShell 窗口，指定未占用的端口。

```powershell
$env:UVICORN_PORT = '18190'
.\start.cmd
```

这样启动的网页在 [http://127.0.0.1:18190/](http://127.0.0.1:18190/)。端口设置只对这个终端及其子进程生效。源码版桌面播放器固定连接 18182。更换端口不会更换数据库，需隔离数据时另设 `ATLAS_DATA`。

## 目录概览

```text
BlockAtlas/
├── start.cmd             Windows 网页启动入口
├── atlas/                应用装配、业务模块和本机游戏功能
│   ├── server.py         ASGI 入口
│   ├── application.py    三种模式的应用工厂
│   ├── core/             路径、存储、HTTP 契约和静态资源服务
│   ├── gateway/          设备接口与本机网关
│   ├── ai/               模型接入、会话、工具和资源推荐
│   │   ├── tools/guide/  内部指南、检索索引和工具适配
│   │   └── recommendations/  搜索、排序、Mod 与光影核验
│   ├── wiki/             可选的原版游戏知识库
│   ├── resources/  packs/  workbench/
│   ├── social/  chat/  admin/
│   ├── launch/downloads/ 游戏清单、校验下载、资源索引更新
│   └── worlds/  coop/
├── backend/              社区核心，独立于 atlas
├── frontend/             Web 入口，JS 和 CSS 按业务分组
├── desktop/              Windows 播放器与发行服务入口
├── miniprogram/          微信小程序
├── game-assistant/       游戏内 Fabric 客户端
├── mc-demo/              内置资源清单与演示媒体
├── scripts/              演示数据、开发服务、日志工具、桌面验证
├── tests/                集成、单元、浏览器测试和测试辅助模块
└── docs/                 使用说明、设计、课程验收和历史记录
```

## 从旧路径查找文件

下表中的路径相对仓库根目录。Python 内部模块按职责重新分组，依赖旧导入路径的脚本需要同步修改。原有 `atlas/data/` 不参与源码搬迁，开发脚本的目录选项见[部署说明](SERVICES.md)。HTTP 调用仍使用[服务契约](SERVICES.md)中的公开地址。

| 原位置 | 当前位置与分工 |
| --- | --- |
| `backend/*_routes.py`、`backend/posts.py` | [社区核心](../backend/)按 auth、posts、friends、media、admin 划分。帖子路由在 [posts/routes.py](../backend/posts/routes.py)，写入在 [posts/service.py](../backend/posts/service.py) |
| `backend/db.py`、`backend/policy.py` | [database](../backend/database/) 管理连接与迁移，[core](../backend/core/) 放共享模型、契约和权限策略 |
| `atlas/local_gateway.py`、`atlas/ui_assets.py` | [gateway](../atlas/gateway/) 处理设备和转发，[core](../atlas/core/) 提供路径、页面资源、存储与演示数据 |
| `atlas/pack_*.py`、`atlas/workbench_*.py` | [packs](../atlas/packs/) 管理草稿、项目、合并和导出。[workbench](../atlas/workbench/) 处理页面请求和会话。例如 `atlas.pack_service` 改为 `atlas.packs.service` |
| `atlas/resources.py`、`atlas/providers.py` | [resources/releases.py](../atlas/resources/releases.py) 选择可用版本，同目录管理上游目录、缓存、光影及 `sources.json` |
| `atlas/ai_*.py`、`atlas/assistant*.py`、`atlas/vanilla_wiki/` | [ai](../atlas/ai/) 下的 providers、conversations、tools 分别处理模型接入、对话、工具调用。[wiki](../atlas/wiki/) 管理可选知识库 |
| 工坊助手的工具与会话 | [工具调度](ASSISTANT_TOOLS.md)分离场景权限、调用协议、只读查询和推荐计划。[会话层](../atlas/ai/conversations/)管理预算、记忆、意图和持久化 |
| `atlas/ai/tools/guide.py` 与相邻 Markdown | [guide 包](../atlas/ai/tools/guide/) 保留 `lookup` 入口。检索和模型调用分开维护，见[内部指南](ASSISTANT_TOOLS.md#维护内部指南) |
| `atlas/resources/recommendations.py` | 选择逻辑迁入 [ai/recommendations](../atlas/ai/recommendations/)，从 `mods`、`shaders` 分别导入 `select_mods`、`select_shaders`。[多类查询协调](../atlas/workbench/assistant_search.py)分别暂存候选队列，[卡片生成](../atlas/workbench/recommendations.py)管理展示字段 |
| `atlas/launch/downloads.py` | [downloads 包](../atlas/launch/downloads/) 保留 `download_runtime` 入口。见[安装与索引更新](GAME_LAUNCH.md#重装与索引更新) |
| `atlas/post_links.py`、`atlas/chat.py`、`atlas/reports.py` | [social](../atlas/social/) 关联帖子和版本，[chat](../atlas/chat/) 管理玩家聊天与分享，[admin](../atlas/admin/) 处理举报和监控 |
| `atlas/launcher.py`、`atlas/log_analysis.py` | 直接导入 [atlas.launch](../atlas/launch/) 和 [atlas.launch.log_analysis](../atlas/launch/log_analysis.py)，旧转发模块已移除 |
| `atlas/world*.py`、`atlas/coop.py` | [worlds](../atlas/worlds/) 管理世界、快照和截图，[coop/server.py](../atlas/coop/server.py) 管理联机 |
| `atlas/web/` | [frontend](../frontend/) 保留三个 HTML 入口。[js](../frontend/js/) 与 [css](../frontend/css/) 按功能分组，例如 `js/resources/library-view.js` |
| `atlas/desktop/`、`atlas/miniprogram/` | [desktop](../desktop/) 与 [miniprogram](../miniprogram/) 位于根目录，与 [游戏内 Fabric 客户端](../game-assistant/) 并列。发行服务入口改为 [desktop/service_entry.py](../desktop/service_entry.py) |
| `atlas/seed.py`、`atlas/tools/` | [scripts](../scripts/) 存放开发命令。验证入口在 [tests/verify_all.py](../tests/verify_all.py)，验证套件在 [integration](../tests/integration/)，辅助代码在 [support](../tests/support/) |
| `tests/test_*.py`、`atlas/tools/browser/` | [unit](../tests/unit/) 存放 pytest 用例，[browser](../tests/browser/) 存放浏览器与 Node 脚本 |

## 维护导入边界

- [应用工厂](../atlas/application.py)负责选择运行模式、装配模块。服务内部避免导入 `atlas.server`，该模块加载时就会创建默认应用。测试直接向工厂传入临时目录。
- 社区核心 `backend` 不导入 `atlas`。需要帖子关联、媒体授权等扩展时，通过 [CommunityFeatures](../backend/core/contracts.py) 注入。业务模块避免循环依赖，生产代码不导入测试或开发脚本。
- 页面通过 ES 模块相对路径导入共享组件。跨视图动作由入口传入，避免视图反向导入入口。移动模块时同步检查 HTML、CSS 相对资源和[页面启动流程](WEB_SHELL.md)。
- 运行命令使用模块名。日志工具为 `python -m scripts.log_tui`，桌面检查为 `python -m scripts.desktop_smoke --sdk <SDK目录>`，环境要求见[桌面端](DESKTOP.md)。

## 按领域查找测试

`tests/integration/<领域>/` 存放 Python 验证入口，`tests/browser/<领域>/` 存放浏览器或 Node 脚本。部分领域只有 Python 用例。运行 `python -m tests.verify_all --list` 查看各套件的所属领域。

| 领域 | 复测范围 |
| --- | --- |
| `quality` | 架构、接口、文档、用户故事、单元测试和 Web 模块 |
| `community`、`admin` | 社区、好友与聊天，以及举报、审核和监控 |
| `resources`、`packs` | 上游搜索与缓存，以及整合包依赖、版本和合并 |
| `ai` | 助手、模型、会话与知识库 |
| `launch`、`worlds` | 安装、同步、联机和诊断，以及世界存档 |
| `clients` | 网页、桌面端、小程序和双服务交互 |

例如，改动助手与整合包之间的交互时，运行 `python -m tests.verify_all --group ai packs`。只复测单个套件可用 `python -m tests.verify_all --only assistant`。两个选择参数互斥。

## 检查一次目录变更

安装[开发依赖](DEVELOPMENT.md#搭建环境)后，先核对导入、接口、前端模块和文档链接，再执行受影响的业务套件。用户故事使用独立的严格检查。

```bash
python -m tests.verify_all --only architecture api_contract web_modules docs
python -m tests.integration.quality.verify_stories --strict
```

## 接口兼容性

目录迁移完成后，管理台又[移除了两个接口](MODERATION.md#管理台范围)。随后新增[评论举报](MODERATION.md#审核约定)。当前单机版有 223 个公开操作，社区版有 162 个，本机网关有 65 个。

以下对照仅记录目录迁移本身。当时按[接口导出步骤](SERVICES.md#导出接口定义)对照迁移前后的三份 OpenAPI 定义。三者的方法、路径和字段都保持一致。本机网关的定义完全相同。其他两种模式下，FastAPI 为重名类型生成的组件标识会随模块移动而变化。直接引用这些标识的 SDK 需要同步更新。

| 旧组件 | 新组件 | 模式 |
| --- | --- | --- |
| `atlas__assistant_plans__Decision` | `atlas__ai__tools__plans__Decision` | 单机、社区 |
| `atlas__reports__Decision` | `atlas__admin__reports__Decision` | 单机、社区 |
| `atlas__chat__Text` | `atlas__chat__routes__Text` | 单机、社区 |
| `atlas__workbench_models__Text` | `atlas__workbench__models__Text` | 单机、社区 |
| `atlas__ai_settings__DirectoryInput` | `atlas__ai__settings__DirectoryInput` | 单机 |

## 本轮验证

2026-12-17 在 `experiment/vanilla-ui` 分支上验证。对照基线包含 `c4aeab4` 之后已有的未提交修改。以迁移前的工作区为准，584 条旧路径均能找到对应文件或合并后的入口，215 个搬迁的二进制文件逐字节一致。

| Windows x64 测试环境 | 通过 | 失败 | 跳过 | 耗时 |
| --- | ---: | ---: | ---: | ---: |
| Python 3.11.9，独立源码副本，开启覆盖率采集 | 82 | 0 | 0 | 356.2 秒 |
| Python 3.13.5，原工作区，使用隔离数据目录 | 82 | 0 | 0 | 305.9 秒 |

完整回归使用 `python -m tests.verify_all --require-browser --jobs 3`。每次包含 24 组无头 Edge 测试、2 组独立 Node.js 测试，另有 56 组 Python 验证，其中包含 103 项单元测试。严格模式另行核对 16 个用户故事，80 条验收条件全部通过。

- **模块与接口**　检查了 140 个 Python 模块和 397 条内部导入关系，未发现循环依赖或违反上文边界的导入。两套环境导出的三份接口定义逐一相同，与迁移前的差异见[接口兼容性](#接口兼容性)。
- **前端**　按新位置换算相对引用后，3 个 HTML 入口、59 个 JavaScript 模块和 29 张样式表与原内容一致。补入统一入口的 5 组浏览器测试覆盖导航、响应式布局、社区、工作台和管理台操作。
- **覆盖率**　合并子进程采集结果后，`atlas/` 的语句覆盖率为 90.7%，`backend/` 为 96.1%，合计执行 10,888 / 11,949 条语句，覆盖率 91.1%。统计范围仅包含这两个 Python 包，复测步骤见[开发与验收](DEVELOPMENT.md)。
- **启动与资源**　用临时目录保存测试数据，从仓库外调用 `start.cmd`，确认创建 4 个演示账号。玩家端、管理台和取包页的 39 处页面资源引用全部可读。独立源码副本在回归后未生成默认数据目录。
- **桌面与知识库**　从源码编译 Windows 桌面端，在隐藏的 WebView2 窗口渲染登录页。另外使用[本地 Wiki 索引](WIKI.md#验证)与固定模型响应检查检索和来源链接。

本轮未调用真实付费模型、启动 Minecraft、运行微信真机或验证跨机器联机。上述耗时仅代表这台电脑上的一次完整回归。
