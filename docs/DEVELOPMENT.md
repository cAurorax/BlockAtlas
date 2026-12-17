# 开发与验收

[文档目录](README.md) · [架构与模块定位](ARCHITECTURE.md) · [界面规范](DESIGN.md)

## 搭建环境

以下命令在仓库根目录的 PowerShell 中执行。当前固定的 FastAPI 和 Pillow 依赖要求 Python 3.11 或更高版本。开发依赖文件已经包含运行依赖。只运行应用时按[快速开始](../README.md#快速开始)安装即可。前端采用浏览器原生 ES 模块，不需要打包。

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm.cmd ci
```

`npm ci` 根据 [package-lock.json](../package-lock.json) 安装测试用 Playwright。建议使用 Node.js 20 或更高版本运行浏览器、小程序和模块链接检查。Windows 会查找已安装的 Edge 和 Chrome。也可以指定现有浏览器的可执行文件，例如在当前终端中设置 Edge 路径。

```powershell
$env:CHROME_PATH = 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
```

如果使用 Playwright 自带的 Chromium，先清除无效的 `CHROME_PATH`，再运行 `npx playwright install chromium`。macOS 和 Linux 可将下文的 Python 路径替换为 `.venv/bin/python`，使用 `npm ci`。浏览器测试均为无头模式。

## 选择要运行的检查

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m pip check
.\.venv\Scripts\ruff.exe check atlas backend desktop scripts game-assistant tests
& $python -m pytest -q
& $python -m tests.verify_all --list
& $python -m tests.verify_all --group ai packs
& $python -m tests.verify_all --only architecture api_contract web_modules unit community
& $python -m tests.verify_all --only docs stories
& $python -m tests.verify_all --only online_search vanilla_ui --require-browser
& $python -m tests.integration.quality.verify_stories --strict
& $python -m tests.verify_all --require-browser --jobs 3 --report test-results/verification.json
```

[验证入口](../tests/verify_all.py)为每组测试创建独立进程和临时目录。它清除继承的部署和模型配置，指定临时数据、游戏和 Wiki 目录。[浏览器用例](../tests/support/browser.py)在回环地址的随机端口启动[临时服务](../tests/support/server.py)。无需手动打开玩家端或提供真实模型凭据。测试生成的 `.verify-tmp/`、`test-results/` 和 `docs/user-stories/last-report.json` 均由 Git 忽略。

日常开发先跑相关模块。完整回归已经包含 `unit` 和 `stories`，其中 `unit` 执行 [pytest 用例](../tests/unit/)。单独运行 `python -m tests.integration.quality.verify_stories --strict` 还会拒绝没有验收条件的故事。Ruff 检查基础语法、未使用的导入与导入顺序，读取 [pyproject.toml](../pyproject.toml)，与完整回归分别运行。

- `--list` 列出各套件所属领域。用 `--group ai packs` 一起运行助手和整合包两个领域。按领域选择和按套件选择互斥，同一命令中只能使用 `--group` 或 `--only` 之一。
- `--only` 接受完整模块名或省略 `verify_` 的简称。名称拼错或没有提供名称时会报错。
- `--jobs 3` 将并发上限设为 3，默认串行。各浏览器套件之间始终串行，以减少 CPU 争用。
- `--report test-results/verification.json` 记录各套件名称、所属领域、状态、耗时和汇总。错误详情只显示在终端。报告中的 `failed` 含超时。
- `--timeout 300` 把每个脚本的时限调为 300 秒。定位失败时可单独运行模块查看完整堆栈，例如 `& $python -m tests.integration.clients.verify_vanilla_ui`。
- 缺少 Node 或浏览器环境的用例会标为跳过。`--require-browser` 在所选用例出现跳过时返回非零退出码，适合交付前使用。
- `verify_docs` 离线检查项目文档里的相对链接、截图和 Markdown 章节。它不会访问外部站点，也无法证明截图仍与当前版本一致。

| 改动范围 | 可从这些套件开始 | 需要另行确认 |
| --- | --- | --- |
| 模块和接口边界 | `architecture`、`api_contract`、`web_modules`、`services`、`services_ui` | 公开接口变更需同时核对请求字段、响应、访问角色和旧客户端 |
| 社区、权限与管理台 | `verify`、`community`、`stories`、`moderation`、`comment_reports`、`report_ui`、`chat_boundaries`、`comments`、`social`、`ui` | 两个用户的可见性与管理员操作 |
| [监控与举报](SERVICES.md#管理监控与举报) | `operations`、`ops_sources`、`ai_usage`、`operations_ui`、`report_ui` | 上游模型是否提供用量字段，桌面端和社区端的任务边界 |
| 搜索、光影与工作台 | `online_search`、`modpreview`、`resource_cache`、`shaderpacks`、`pack_resources`、`release_resolution`、`vanilla_ui` | 上游结果随时间变化，真实分页要核对首末页和筛选条件 |
| 版本与分享 | `pack_projects`、`pack_merge`、`projects_ui`、`packdiff`、`chat` | 两条分支同时修改相同组件时的选择与恢复 |
| 助手与日志 | `assistant`、`assistant_protocol`、`assistant_ui`、`personal_ai`、`workbench_threads`、`diagnosis_ui`、`logs`、`log_boundaries` | 自动化使用固定模型响应，真实服务配置见[助手复测](assistant.md#在本机复测) |
| 原版知识库与游戏内聊天 | `wiki`、`wiki_ui`、`game_chat` | 默认使用样例库。另见[本地索引复测](WIKI.md#验证)与 [JAR 构建](../game-assistant/README.md) |
| 启动与目录同步 | `launch`、`launch_contracts`、`downloads`、`install_ui`、`directory_sync`、`worlds`、`world_boundaries`、`coop` | 在独立游戏目录验证 Java、启动和存档，避免使用主存档做实验 |
| 切页、登录、桌面服务 | `web_shell`、`desktop` | 原生 WinForms 播放器另做[隐藏窗口验证](DESKTOP.md#从源码验证播放器) |
| 微信小程序 | `miniprogram`、`vanilla_ui` | 静态检查与模拟微信接口不覆盖真机解码、系统文件选择或原生布局 |

### 浏览器专项检查

浏览器用例通过 Python 入口创建临时服务并传入测试地址。不要把浏览器脚本直接指向日常使用的数据库。以下命令只使用演示账号和模拟模型。

```powershell
.\.venv\Scripts\python.exe -m tests.verify_all --only navigation_ui responsive_ui community_ui studio_ui pack_ui --require-browser
```

| 套件 | 主要场景 |
| --- | --- |
| [navigation_ui](../tests/integration/clients/verify_navigation_ui.py) | 账号菜单、键盘操作、减弱动画偏好与旧资源缓存升级 |
| [responsive_ui](../tests/integration/clients/verify_responsive_ui.py) | 六种视口中的七个主页面，检查可用宽度和当前导航状态 |
| [community_ui](../tests/integration/community/verify_community_ui.py) | 社区浏览、操作与管理流程 |
| [studio_ui](../tests/integration/ai/verify_studio_ui.py) | 图片附件、方案复制、撤销、管理台和移动端 |
| [pack_ui](../tests/integration/packs/verify_pack_ui.py) | 延迟添加资源时切页、确认 AI 多项修改、匿名取包与撤销 |

新增 `.cjs` 文件时，在对应套件中写出相对 `tests/browser/` 的完整入口字符串，或由其他脚本通过相对 `require` 引用。[web_modules](../tests/integration/quality/verify_web_modules.py) 会检查遗漏的脚本、ES 模块依赖、样式表和静态贴图。

### 统计服务端覆盖率

在仓库根目录运行下面这组命令。每个验证组都会启动独立的 Python 进程，覆盖率工具按[项目配置](../pyproject.toml)收集这些进程的执行记录，最后合并。开始前确认上一轮统计已经结束。第一条命令只清理上次覆盖率原始记录。

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m coverage erase
& $python -B -m coverage run -m tests.verify_all --require-browser --jobs 3 --report test-results/verification.json
& $python -m coverage combine
& $python -m coverage report --skip-covered
& $python -m coverage html
```

先看验证命令的退出码，再看覆盖率。主进程仅负责编排，不加载服务时可能显示 `No data was collected`。服务代码在子进程内执行，需运行 `coverage combine` 后再检查 `atlas/` 与 `backend/` 是否都有实际执行记录。若两者之一为零，先排查测试环境和子进程采集设置。打开 `test-results/coverage/index.html` 查看未执行的语句。统计范围以 [coverage.run](../pyproject.toml) 的 source 设置为准，排除运行数据。不统计浏览器脚本、Java、微信原生界面或 C#。单独运行 `pytest --cov` 只覆盖 pytest 调用的路径，不能和全量结果直接比较。

### 新增回归用例

1. 纯规则和边界条件放在 `tests/unit/test_*.py`。集成流程放在 `tests/integration/<领域>/verify_*.py`，脚本失败时返回非零状态。共用临时服务、样例库或假模型的辅助模块放在 `tests/support/`，避免入口互相导入。
2. 页面交互放在 `tests/browser/<领域>/`，由 `verify_业务名_ui.py` 调用。使用 `run_browser` 时，`prepare` 在启动服务前接收临时应用。仅需 Node 的脚本在 Python 模块顶层声明 `REQUIRES_NODE = True`。使用 `--list` 确认自动发现与分类。
3. 覆盖正常操作、失败后未写入、换账号或切页后的过期响应。异步回归可控制响应返回顺序，断言页面节点、焦点及服务端数据，避免依靠额外的固定等待时间掩盖竞态。
4. 需要真实服务、账号、游戏或可选大文件的复测单独提供显式开关，在文档标明费用和读写范围。默认回归只使用测试数据。

## 代码约定

按[项目目录](PROJECT_LAYOUT.md)和[架构说明](ARCHITECTURE.md)选择现有模块。只涉及一个业务的逻辑留在该业务内。多个入口需要相同规则时，优先复用已有函数、组件或服务。

- **Python**　模块和函数用 `snake_case`，类用 `PascalCase`，缩进 4 个空格。路由声明请求模型、权限和响应，数据写入保持在明确的事务边界内。新增迁移要测试空库与上一受支持版本，旧实验数据的范围见[部署边界](SERVICES.md#数据库与部署边界)。
- **网页**　文件用连字符分词，函数用 `camelCase`，缩进 2 个空格。页面通过参数取得依赖。局部操作只更新所属控件，跨页请求在写 DOM 前检查页面和请求是否仍有效。用户内容优先用 `textContent`，模板插值先转义。
- **小程序**　页面协调导航和生命周期，复用界面放在 `components`，请求和通用逻辑放在 `utils`。异步操作注意页面卸载、会话切换和重复点击。
- **兼容性**　重构保留路由、响应、权限、取包格式与旧存档。涉及修改请求时，先写清重试、撤销和并发场景，再改实现。避免在无关提交中批量改行尾或二进制资源。
- **本机配置**　不要提交模型密钥、账号会话、CLI 导出、数据库、游戏实例或个人日志。截图用演示账号，检查模型设置页和通知栏是否含私人信息。

## 文档约定

| 内容 | 放在哪里 |
| --- | --- |
| 面向第一次使用的同学 | 根 README 只保留启动、演示、限制与索引 |
| 业务操作和边界 | 在对应专题写清入口、操作、结果、数据位置和复测方式。新专题加入[目录](README.md) |
| 设计与实现 | [架构](ARCHITECTURE.md)记录职责和依赖，[界面规范](DESIGN.md)记录交互约定 |
| 课程需求与验收 | 维护[用户故事清单](user-stories/stories.json)，报告由脚本生成 |
| 历史问题 | 旧报告保留基线提交、环境和结论。新复测说明对应版本，避免把旧数字写成当前结果 |

使用 UTF-8、相对链接和有意义的图片替代文字。命令注明工作目录和环境。配置示例只写变量名或占位符。将真实网络、模拟响应、无头浏览器和真机验证分开记录。移动章节时检查已有锚点。

## 准备合并

1. 运行 `git status --short` 和 `git diff --check`，检查改动范围、未跟踪文件和冲突标记。
2. 在干净环境安装依赖，运行完整回归并检查通过、失败、超时和跳过数量。用 `python -m tests.integration.quality.verify_stories --strict` 检查没有验收条件的需求。
3. 对照[界面验收](vanilla-ui.md)检查宽屏、窄屏、跨页状态和错误恢复。涉及导入或同步时先备份测试数据。验证虚拟局域网启停、邀请地址和游戏内连接时，参考[联机复测](COOP.md#复测)。
4. 提交前用 `git diff --cached --stat` 和 `git diff --cached --check` 查看暂存内容。发布说明写清可见变化、兼容性、验证范围和仍需实机确认的内容。
