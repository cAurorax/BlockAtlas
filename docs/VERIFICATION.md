# 2026-12-17 项目集成与验证记录

> 本文记录目录重构前的验证结果，数字和命令仅适用于当时的工作区。源码链接指向现有位置。目录重构后的结果见[本轮验证](PROJECT_LAYOUT.md#本轮验证)，当前复测方法见[开发与验收](DEVELOPMENT.md)。

[文档目录](README.md) · [模块分工](ARCHITECTURE.md) · [复测命令](DEVELOPMENT.md#选择要运行的检查)

本轮以 `experiment/vanilla-ui` 上开始整理时的完整工作区为基线。分支当时指向 `c4aeab4`，另有多次开发留下的未提交功能。对照副本包含这些源码和资源，未带入账号、数据库、模型凭据、个人游戏目录或浏览器配置。

## 验收结果

**77 组验证全部通过，失败 0 组，跳过 0 组。** 其中 19 组使用无头 Edge，2 组单独使用 Node.js，其余 56 组包含 pytest 测试和用户故事。当时有 91 项单元测试，16 个用户故事共 80 条验收条件。

| Windows x64 环境 | 通过组数 | 耗时 | 说明 |
| --- | ---: | ---: | --- |
| Python 3.11.9 独立副本 | 77 / 77 | 262.7 秒 | 按最低支持版本安装开发依赖，采集覆盖率 |
| Python 3.13.5 独立副本 | 77 / 77 | 254.4 秒 | 补充包入口和文件选择器 4 项单元测试之前，语句覆盖率 90.8% |
| Python 3.13.5 原工作区 | 77 / 77 | 229.9 秒 | 关闭覆盖率采集，回归使用独立数据目录 |

下面是 Python 3.11.9 独立副本的语句覆盖率。两个新建环境在 FastAPI 0.163.1 导入 `opentelemetry._logs` 时各出现 1 条弃用警告。三种运行模式导出的 OpenAPI 文件在两个 Python 版本上逐字节相同。

| Python 范围 | 执行语句数 / 可执行语句数 | 语句覆盖率 |
| --- | ---: | ---: |
| 社区核心 `backend/` | 868 / 903 | 96.1% |
| 应用与本机服务 `atlas/` | 9,970 / 11,011 | 90.5% |
| 合计 | 10,838 / 11,914 | 91.0% |

[覆盖率命令](DEVELOPMENT.md#统计服务端覆盖率)默认生成 `test-results/coverage/index.html`。统计包含桌面服务的 Python 入口，排除了 `atlas/tools/` 和运行数据。它只统计 Python 语句，未计算分支覆盖率，也未计入网页、小程序、C# 和 Java 代码。窗口选择器使用模拟对话框，完整向量索引另行复测。

## 验证环境

两个 Python 版本均使用 Node.js 24.15.0、Playwright 1.62.1 和无头 Microsoft Edge 159.0.4402.55。独立副本只复制 Git 管理的文件与未被忽略的新源码、素材，在空虚拟环境安装 [开发依赖](../requirements-dev.txt)，通过 `npm ci` 还原浏览器依赖。副本没有安装可选 Wiki 索引。

```powershell
$python = '.\.venv\Scripts\python.exe'
$env:CHROME_PATH = 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
& $python -m pip check
.\.venv\Scripts\ruff.exe check atlas backend game-assistant tests
& $python -B -m atlas.tools.verify_stories --strict
& $python -B -m atlas.tools.verify_all --require-browser --jobs 3 --report test-results/verification.json
```

每次全量运行将各组耗时和通过、失败、跳过状态写入本机的 `test-results/verification.json`。用户故事另存 `docs/user-stories/last-report.json`。两个文件均由 Git 忽略。汇总按验证组计数，组内的单元测试和用户故事不会重复计入总数。

## 专项检查

| 检查内容 | 观察结果 |
| --- | --- |
| Python 模块依赖 | 114 个生产模块，未发现静态导入环或从社区核心指向产品层的导入 |
| Web 模块 | 3 个页面入口、59 个 ES 模块、29 份样式表。导入、导出、样式引用检查通过 |
| 课程验收 | 16 个用户故事，80 条验收条件全部通过，严格模式无空故事 |
| 浏览器缓存 | 模拟每次上游请求耗时 180 毫秒。带图标的搜索从 563 毫秒降至 119 毫秒，含预览图的详情从 917 毫秒降至 420 毫秒。再次访问未新增上游缓存未命中 |
| 启动和存储 | 20 轮并发初始化、数据库锁重试、重复升级和演示数据边界分别验证 |

缓存时间取自Python 3.11.9 独立副本启用覆盖率采集的受控运行，机器负载会影响耗时。[缓存测试](../tests/integration/resources/verify_resource_cache.py)同时检查缓存命中、容量、清理和版本复核。

## 发现与修复

原工作区的 61 组验证中，59 组通过。失败的两组分别依赖过时的错误提示和仓库外的 Wiki 数据。集成时又复现了工作台异步刷新替换控件的问题。

| 场景 | 处理和验证 |
| --- | --- |
| 模型返回无法识别的操作 | 更新 [US-010.A7](user-stories/stories.json) 的提示文字断言，保留 HTTP 502 和失败后草稿不变的检查 |
| 缺少完整 Wiki 数据 | [默认测试](../tests/integration/ai/verify_wiki_ui.py)构造临时 SQLite 全文索引。完整索引使用显式参数单独复测 |
| 版本栏比雷达图先加载 | [浏览器测试](../tests/browser/packs/projects.cjs)控制响应返回顺序。雷达图内容相同时复用图表和标签，保留输入文字和焦点。该流程连续单独运行 4 次通过 |
| 两个进程同时首次启动 | [存储测试](../tests/unit/test_storage.py)复现了重复添加模型设置列和 WAL 初始化锁冲突。迁移在写锁内检查列，日志模式只在短暂忙或锁定时重试。修复后 20 轮双进程启动全部通过 |
| 重新启动或升级数据库 | 检查重复应用迁移后原有正文、标记、模型名和发布版本仍可读。删除演示关联后重新启动，确认不会按作者和正文重新挂载 |
| 切换账号后收到旧请求的响应 | [网页会话测试](../tests/browser/clients/web-shell.cjs)分别延迟旧账号的成功响应和 401，检查当前页面和登录身份。小程序另用[会话测试](../tests/browser/clients/mini-session.cjs)检查 |
| 同一媒体请求同时带有会话 Cookie 和链接令牌 | 核心服务优先 Cookie，方块工坊允许原生媒体组件使用链接令牌。显式 Bearer 头优先，两种配置均覆盖令牌失效和跨账号场景 |
| 两个帖子争用同一上传文件 | [社区验证](../tests/integration/community/verify_community.py)并发提交并检查归属。模拟关联写入失败，确认帖子、标签和媒体关联一起回滚 |
| 光影库搜索与文件选择 | [光影测试](../tests/unit/test_shaders.py)验证按字面搜索 `%` 和 `_`、跳过非法文件记录、拒绝无效主文件、下载校验失败不入库 |
| 本机与联机 | [平台测试](../tests/unit/test_platform.py)区分安装目录和同名前缀的备份目录，覆盖文件选择取消、超时回收、中文路径与起始目录回退。[联机测试](../tests/unit/test_coop.py)检查虚拟局域网启停、权限、网络状态与本机访问限制 |
| 目录元数据更新 | [资源验证](../tests/integration/packs/verify_pack_resources.py)覆盖同批重复资源、固定版本和事务回滚，保护已有草稿与方案 |

## 接口兼容性

在独立目录分别创建重构前后的三种应用，按 HTTP 方法和路径对照 `app.openapi()`。[导出接口定义](SERVICES.md#导出接口定义)可用于今后复查。数字只含公开操作，本机转发的社区请求在社区服务中统计。

| 模式 | 路径数 | 操作数 | 比对结果 |
| --- | ---: | ---: | --- |
| 单机 `standalone` | 199 | 224 | 两个自动生成的组件名变化 |
| 社区 `cloud` | 143 | 163 | 同上 |
| 本机 `local` | 58 | 65 | 完全一致 |

变动为 `atlas__assistant__Text` → `atlas__workbench_models__Text` 和 `atlas__admin_extra__Decision` → `atlas__reports__Decision`。替换这两个组件名及其引用后，三份 OpenAPI 定义与基线逐项相同。直接引用组件名的代码生成工具需要更新引用。接口比对只描述公开结构，事务、权限和流式交互另有行为测试。

## 独立检查和验证边界

- **数据查询**　[广场查询测试](../tests/integration/community/verify_feed_queries.py)使用 420 条混合动态，验证可见性、推荐排序与分页稳定性。取 1、12、50 条时，记录的 SQL 读取次数均为 15。
- **可选 Wiki**　在装有完整索引的开发环境执行 `python -m atlas.tools.verify_wiki_ui --local-index`，验证火把配方、物品栏检索、来源和历史。检索使用本地资料，聊天模型使用固定响应。未启用付费的真实对话。
- **桌面播放器**　使用系统 Framework64 C# 编译器和项目指定的 WebView2 SDK 1.0.4314.35 编译 x64 播放器。指定随机回环端口、临时服务和独立配置，隐藏运行 `--smoke-test`，确认 WebView2 成功加载和渲染登录页。流程说明见[桌面端](DESKTOP.md)。
- **游戏内组件**　使用本机 JDK 17 和已缓存的游戏构建依赖，在临时目录重建 [Fabric 聊天组件](../game-assistant/README.md)。输出 JAR 共 16 项，与仓库文件逐字节一致。测试覆盖本机授权、停止回复和注销。
- **仍需实机确认**　未运行真实游戏、登录真实模型服务、使用微信真机或安装已发布的桌面压缩包。默认上游响应和受控延迟用于验证代码行为，不能据此推断公网延迟、模型回答质量或不同显卡的兼容性。
