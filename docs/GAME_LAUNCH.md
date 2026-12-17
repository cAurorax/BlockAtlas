# 安装与启动游戏

[文档索引](README.md) · [光影资源](SHADER_RESOURCES.md) · [整合包项目](PACK_PROJECTS.md) · [工坊助手](assistant.md)

「启动游戏」使用固定的 Minecraft Java 1.20.1 和 Fabric Loader 0.19.4。先安装本体，再到工作台[同步草稿](#目录同步)，最后回到启动页确认 Java 和内存设置。只使用基础组件时可以跳过同步。

需要在游戏里继续对话时，启动前勾选[游戏内助手](assistant.md#游戏内助手)，进入世界按 **G**。启动器只为本次启动加载随附的客户端组件，无需手动复制到整合包。

## 目录布局

**同一本机服务的所有账号共享游戏目录和已安装内容。** 默认根目录为 `%LOCALAPPDATA%\BlockAtlas\mvp`，可用 `ATLAS_MVP_ROOT` 指定。普通 `dev_server` 在未指定根目录时使用仓库下的 `.mc-dev`。用 `--game-root` 可单独指定测试目录。

```text
<root>/                              # 默认 %LOCALAPPDATA%\BlockAtlas\mvp
└── .minecraft/
    ├── versions/
    │   ├── 1.20.1/                        # 原版
    │   └── fabric-loader-0.19.4-1.20.1/   # Fabric 档案（启动版本）
    ├── libraries/  assets/  runtime/       # 共享库、资源与 Mojang Java
    └── logs/blockatlas-launch-*.log        # 每次启动的命令与游戏输出
```

首次启动使用默认目录。可在「启动游戏」点「选择目录」，或手填绝对路径后点「应用目录」。如果已安装，先展开「安装目录」。选择 `.minecraft` 本身时，启动器会识别它的父目录。自选路径保存在默认目录的 `.blockatlas-install-root` 文件中，所有玩家账号共用。切换或恢复默认目录会保留原目录及文件。

系统对话框会在运行服务的 Windows 桌面置顶显示。8 秒内未出现会提示重试，已打开的窗口可保留 10 分钟。点击取消或退出当前页面会结束等待，原路径保持不变。缺少 Tcl/Tk 时可手填目录。

## 安装游戏本体

1. 确认下载目录后点「安装游戏本体」。后台读取 Mojang 和 Fabric 的公开版本清单，准备 Minecraft 1.20.1、资源、依赖、Java 运行时和 Fabric 0.19.4。
2. 具有来源校验值的文件优先走 [BMCLAPI 国内镜像](https://bmclapidoc.bangbang93.com/)。下载失败或校验不符时重试官方地址。文件通过 SHA-1 校验后才写入最终位置。点击「重装」会复用校验通过的文件。若 Mojang 更新了同名资源索引，启动器会先补齐资源，在 `.minecraft/assets/indexes/` 下备份旧索引为 `5.json.<旧文件的 SHA-1>.bak`，再切换到新索引。取消或下载失败会保留原索引。其他同名文件若校验不符，仍保留原文件并提示先备份或更换目录。
3. 进度按已完成校验的文件字节数计算。读取清单时从 0% 开始，游戏档案就绪后才显示 100%。同一个大文件未传完时，百分比可能短暂保持不变。
4. 安装由本地服务执行。暂停、继续、取消都作用于同一个任务。浏览器刷新或切页后将重新读取任务状态。取消会清理未完成的临时文件，再次安装时可复用已校验的文件。退出服务会停止后台任务，下次启动需要重新点安装。
5. 未安装时，游戏目录、世界存档、打开文件夹、日志、工作台同步和启动联机等操作会提示先安装。仍可编辑启动配置、检查[联机网络](COOP.md)和准备整合包。

![暂停后刷新页面，保持下载进度](screenshots/launch-paused.png)

### 重装与索引更新

Minecraft 1.20.1 的资源索引可能在版本号不变的情况下更新。如果「重装」提示已有 `5.json` 校验不符，先检查本机服务是否已更新，退出游戏后再点「重装」。无需手动删除索引或清空游戏目录。

1. [清单解析](../atlas/launch/downloads/manifest.py)读取游戏、Java 和 Fabric 的清单，返回 `InstallPlan`。计划显式携带已校验的索引原始字节和普通下载文件列表。重新序列化 JSON 会改变摘要。
2. [安装流程](../atlas/launch/downloads/installer.py)记录当前索引内容，调度普通文件下载并检查 Fabric API。索引和普通文件都计入字节进度。
3. [任务控制](../atlas/launch/runtime.py)在最后一次取消检查后调用发布函数。[索引更新](../atlas/launch/downloads/asset_index.py)只处理数字命名的资源索引。同内容跳过，旧内容先备份并核对，再用同目录临时文件原子替换。若安装过程中索引被其他程序改写，或已有备份内容冲突，会停止并保留现场。
4. 最后检查游戏和 Fabric 档案。原子替换只覆盖单个索引文件。取消或失败时，已完成的资源文件可以留待下次复用。现有同版本档案中的启动器定制内容会保留。

单独验证此流程可运行 `python -B -m tests.verify_all --only unit downloads install_ui --require-browser`。测试使用临时目录，覆盖更新、重复安装、并发改写、备份冲突和普通文件保护。

### Fabric API

安装本体时自动将 Fabric API 放入当前实例的 `.minecraft/mods/`。启动前会再次检查，缺失或默认文件校验失败时会联网补齐，下载失败则提示原因并停止启动。这个步骤不清理其他 Mod 或光影。已有相同内容的改名文件可以直接复用，启动时也会识别清单中标明适配 1.20.1 的其他 Fabric API 版本。

Fabric API 可查看、收藏，无需加入草稿。旧草稿中的该项和锁定标记会自动忽略。整合包雷达和前置检查不把它算成玩家选择的 Mod，导出 `.mrpack` 时会自动写入对应文件，供其他启动器使用。

### 目录同步

关闭游戏，在「工作台 → 草稿组件」中点「目录同步」。Mod 和光影包各有独立的滚动与折叠区域。同步以当前草稿为准，包括筛选时未显示的组件。

- 只处理 `.minecraft/mods/` 顶层的 `.jar` 和 `.minecraft/shaderpacks/` 顶层的 `.zip`、`.shaderpack`。子目录、配置文件和其他类型的文件保留。
- 即使文件由玩家手动放入，也会纳入对比。文件与草稿一致时跳过下载。需要替换或移除时，请先核对列表再确认。**Mod 草稿为空时只保留 Fabric API。光影草稿为空时移出所有受管理的光影文件。** 完整同步会核对内置 Fabric API 版本，替换其他版本前会要求确认。
- 本地服务显示总进度和当前文件进度，刷新页面或切换标签不会中断任务。下载文件先暂存，校验通过后再次核对草稿和目录。若内容已变更，需要重新预览。
- 原文件移到 `.minecraft/.blockatlas-backups/<时间戳及随机后缀>/` 下的同名子目录。写入失败时自动回滚。要手动恢复，可在游戏关闭后移出不需要的新文件，再将备份放回对应目录。备份会占用磁盘空间。

![目录同步期间查看两个清单](screenshots/directory-sync.png)

预览通过 `GET /api/launch/sync/plan` 获取。`POST /api/launch/sync` 需要提交预览的 `revision`，涉及替换或删除还需要 `confirm_removal=true`。任务状态可通过 `GET /api/launch/sync` 查询。

## 启动配置

| 项 | 说明 |
| --- | --- |
| **内存** | 自动值从 2048 MB 起算，按已安装和草稿 Mod 数中的较大值每个加 60 MB。通常上限为物理内存的 60%，超过当前可用内存时再按可用量的 80% 收缩。手填上限按物理内存的 70% 估算。推荐值和上限按 256 MB 向下取整，限制在 1024–32768 MB |
| **窗口尺寸** | 宽 640–7680，高 480–7680，默认 1280 × 720 |
| **Java** | 扫描本机运行时（Mojang 运行时、`PATH`、`JAVA_HOME`、Oracle / Adoptium / Microsoft / Corretto / Zulu / BellSoft 等常见目录），逐个执行 `-XshowSettings:properties -version` 读取版本、发行方、架构后入库。列表可单选，也可手动填路径 |
| **自定义 JVM 参数** | 输入 JVM 选项（合计最多 2000 字符）后回车或点「添加」，已添加项以胶囊列出并可单个移除。值含空格时自动加引号。`-Xms` / `-Xmx` / `-Xmn` 由上面的「内存」统一管理，填写会被拒绝。`-cp` / `-classpath` / `-jar` / 模块参数等启动器保留选项同样拒绝。参数追加在 `-Xms512M -Xmx<内存>M` 之后 |
| **离线用户名** | 1–16 位字母/数字/下划线，离线 UUID 用 `OfflinePlayer:<name>` 的 MD5 改位生成，与主流启动器一致 |

设置按账号保存在 `launch_settings`，本机 Java 列表保存在 `java_runtimes`。合法输入停止变化约 400 毫秒后自动保存。切换页面、刷新或启动前会立即提交待保存的修改。输入无效时，字段旁显示原因，保留上一次保存的值。

「已安装内容」按 Mod 和光影包分别折叠，点击文件数量可展开列表。[运行状态](screenshots/launch-status.png)的「本次启动」一行显示实际内存、窗口分辨率和自定义 JVM 参数数量。下方「JVM 参数」可以直接增删参数，也可在工坊助手里点 **+ → 添加 JVM 参数** 请求建议。勾选后点「添加所选参数」才会生效。相同项去重，同一参数取值不同或垃圾回收器互斥时会提示先移除冲突项。

页面展示 Java 版本，允许手选运行时。遇到 `UnsupportedClassVersionError` 时，先检查所选 Java 与游戏和 Mod 的版本要求。

## 启动与停止

`POST /api/launch/start` 用 `minecraft-launcher-lib` 的 `get_minecraft_command()` 组装命令，
`subprocess.Popen` 拉起，日志重定向到 `logs/blockatlas-launch-<时间戳>-<微秒>.log`，每次启动使用独立文件。

- 安装、同步、启动等操作默认仅允许本机回环请求。`ATLAS_ALLOW_REMOTE_LAUNCH=1` 仅供开发。
- 同一时间只允许一个游戏进程。安装期间不允许启动，启动期间不允许安装。
- 点击停止后调用 `terminate()` 后等待 10 秒，超时改用 `kill()`。仅结束直接启动的进程，第三方脚本拉起的子进程可能仍在运行。

## 日志

在 **启动游戏 → 运行状态 → 查看日志** 打开弹窗。首次显示当前进程日志的最后 500 行。没有当前进程时，尝试读取最近一次启动器日志。点「回到最新」可继续跟随新内容。

### 引用选中的行

要问连续几行，可以直接在日志弹窗里拖选文字，右键点「引用日志行」。助手会附上选区所涉及的完整日志行，发送前会脱敏。要逐行挑选或组合不相邻的行，使用下面的「选取」工具。

1. 打开日志弹窗里的悬浮书本，点输入框旁的 **选取**。
2. 点击一行可选中或取消。拖动鼠标可选取连续几行，也可以点起始行后按住 Shift 点结束行。多次点选可组合不相邻的行。键盘可用上下方向键移动，空格选中，Enter 确认，Esc 取消。
3. 点「引用所选」，检查[对话中的日志附件](screenshots/log-excerpt.png)，补充问题后发送。一次最多选 80 行、12 KB。关闭日志弹窗后仍可在本次对话中发送附件。

选取时暂停追加。确认后，浏览器将文件名、行号和所选内容的 SHA-256 发给本机服务。服务自行定位当前日志，核对内容后仅缓存所选行的脱敏文本及原始行号。若内容被替换，刷新后重新选取。确认选取不会调用模型。

`GET /api/launch/logs?offset=<byte>` 按字节位置返回新增内容。首批提供起始行号和游标，进程运行中只返回完整行。弹窗最多保留最近 2000 行，向上翻阅时不自动跳到底部。

## 日志诊断

### 在工坊助手中诊断

安装后打开[工坊助手](assistant.md#诊断启动日志)，点 **+ → 诊断启动日志**。服务依次尝试当前进程的日志、最近的启动器日志、`logs/latest.log` 和失败副本。点「换日志」手动选择一份不超过 4 MB 的 `.log` 或 `.txt`。原生选择器不可用时可用浏览器选择。

发送时[当前聊天模型](assistant.md#模型配置)会收到问题和脱敏摘要。工具记录显示行数、错误组数和文件 SHA-256 的前 12 位。后续新增的行不会自动发送，需重新附加。**启动页的「日志导出」会另存原始文件，分享前请自行检查。**

### 启动失败处理

游戏进程以非 0 退出码结束时会保留失败副本。

1. 后端把该次日志复制成**唯一一份** `logs/blockatlas-launch-failure.log`，下次失败直接覆盖，不会堆积。
2. 前端轮询 `/api/launch/status` 发现新失败后弹出「游戏启动失败 · 退出码 N」，
   并显示自动保存路径。
3. 点「查看日志」打开日志弹窗，也可点「在文件夹中显示」定位到本机文件。
4. 弹窗每个失败只提示一次（按 stamp 记录在 `sessionStorage`）。用户主动停止不算失败。

### 命令行菜单

在仓库根目录运行。以下步骤只生成示例、列出日志和执行本地规则，不调用模型。

```powershell
$demo = Join-Path $env:TEMP ("atlas-demo-" + [guid]::NewGuid())
.\.venv\Scripts\python.exe -m scripts.log_tui --demo --root "$demo"
.\.venv\Scripts\python.exe -m scripts.log_tui --list --root "$demo"
.\.venv\Scripts\python.exe -m scripts.log_tui --local --root "$demo"
.\.venv\Scripts\python.exe -m scripts.log_tui --root "$demo"
```

最后一条打开交互菜单。使用 `--log` 可指定具体文件，默认扫描启动器生成的 `blockatlas-launch-*.log`，排除失败副本。需要调用模型时可选菜单 6，或追加 `--analyze --json` 运行一次分析。

| 项 | 作用 |
| --- | --- |
| `[1]` 概览与统计 | 版本、Java、内存、窗口、各级别计数 |
| `[2]` 错误分组 | 按 signature 归并 WARN/ERROR/FATAL，显示次数、首行号与堆栈 |
| `[3]` 浏览原始日志 | 按级别/关键字过滤后分页浏览 |
| `[4]` 预览证据包 | 检查首轮脱敏证据 |
| `[5]` 本地规则诊断 | 无模型也能用，覆盖 Java 版本、OOM、依赖缺失、Mixin、GLFW、退出码等 |
| `[6]` AI 分析 | 调用文本模型。模型可主动要求追加一轮受限查询 |
| `[7]` 切换日志 | 从历史启动日志中选择 |
| `[8]` 导出结果 | 把诊断结果与证据包写入 JSON |

### 模型配置优先级

命令行工具先检查 `--url`、`--model`、`--api-key`。缺少的模型名和密钥可由 `DEEPSEEK_MODEL`、`DEEPSEEK_API_KEY` 补齐。**显式指定任一模型选项，或环境变量提供完整的模型名和密钥时，都会跳过社区配置。** 显式配置不完整时只能本地诊断。其他情况下工具尝试读取应用数据库中的社区文本模型。不要把凭据写进脚本或命令历史。

### 隐私边界

摘要可包含版本、Java 文件名、内存、窗口、Mod 数量、退出码、错误分组和日志尾部。解析器会过滤启动命令、常见路径、用户名、认证字段和聊天行。第三方 Mod 可能使用无法识别的日志格式。发送前请检查原文件，命令行菜单 4 可预览首轮证据。

### 命令行与旧版接口的二次查询

首轮返回 `need_more=true` 时可追加最多 4 条查询。`grep` 按字面量匹配，可限定级别，最多 50 条。`read` 按行号取最多 80 行。累计结果上限 8 KB，非法查询记入 `rejected`。最多两轮，默认总预算 60 秒，第二轮失败时保留首轮结果并标记 `partial`。命令行加 `--no-followup` 可关闭追加查询。

## 实现入口

下列文件位于 `atlas/launch/`。

| 文件 | 职责 |
| --- | --- |
| `spec.py` | 版本钉死、`.minecraft` 目录布局、`minecraft-launcher-lib` 可选依赖加载 |
| `java.py` | 本机 Java 探测（Mojang 运行时 / PATH / JAVA_HOME / 常见厂商目录）与运行时清单 |
| `memory.py` | 按物理内存与 Mod 数推荐堆大小、手填上限 |
| `settings.py` | `launch_settings` 表、自定义 JVM 参数解析与保留项拦截、请求模型 |
| `runtime.py` | 本体安装任务、安装状态判定、启动命令组装 |
| [downloads/](../atlas/launch/downloads/) | `download_runtime` 仍为安装入口。[sources.py](../atlas/launch/downloads/sources.py) 处理镜像回退和分文件校验，[files.py](../atlas/launch/downloads/files.py) 负责路径与普通文件发布。详见[索引更新](#重装与索引更新) |
| `mods_sync.py` | 目录差异、批量校验、备份与回滚 |
| `process.py` | 单实例进程注册表、保留最近一次失败副本 |
| `dialogs.py`、`_picker.py` | 用独立 Python 进程和 Tk 调用 Windows 系统级目录、打开和另存为对话框，处理取消和超时 |
| `logs.py` | 手动选取的日志路径白名单、账号隔离的临时日志附件 |
| `log_analysis.py` | 统一导出网页和终端共用的日志分析接口 |
| `log_evidence.py` | 错误归并、证据脱敏与字节预算 |
| `log_rules.py` | 本地诊断、图形 Mod 冲突识别、离线误报过滤与模型结论复核 |
| `log_model.py` | 校验模型响应，按白名单查询日志，最多请求两轮 |
| `diagnosis.py` | SSE 分析阶段的用户可读文案 |
| `log_parser.py` | 定位和解析日志，隐藏命令、路径、玩家名和凭据（含游戏内助手令牌） |
| `log_routes.py` | 日志增量读取、选取、导出、附件、失败记录与 SSE 诊断 |
| `instances.py`、`tasks.py` | 本机实例标识、任务记录及中断恢复 |
| `startup.py` | 合并启动参数、准备 Fabric API、写日志头并创建子进程 |
| `game_chat.py` | 为单次启动加载客户端 JAR，仅在本机将临时令牌换成原会话授权 |
| `routes.py` | 注册路由，协调设置、安装、目录同步和启动互斥 |

修改启动流程时，请让 `routes.py` 从空闲检查到 `startup.py` 注册进程全程持有 `spec.launch_lock`，避免并发请求在检查和启动之间切换实例。日志路由由同一入口注入登录与本机访问检查。单机和本地网关都在本机处理助手令牌，云端只接收经授权的会话请求。其他 Mod 也能读取同一进程的临时令牌，只在可信实例启用助手。组件构建与实机验收见[游戏内助手维护说明](../game-assistant/README.md)。

前端[启动页](../frontend/js/launch/launch.js)负责设置草稿、串行保存、状态轮询和切页清理。[安装与状态面板](../frontend/js/launch/launch-panels.js)显示下载、已安装内容和运行状态。[诊断面板](../frontend/js/launch/launch-diagnostics.js)负责失败提示、日志查看和导出。[设置字段](../frontend/js/launch/launch-fields.js)渲染内存、窗口和 Java 选项。[JVM 参数](../frontend/js/launch/launch-jvm.js)解析玩家填写的内容并检查助手建议，修改允许项时同步更新 `settings.py` 的 `is_assistant_jvm_arg`。

启动功能从 `atlas.launch` 导入，日志分析从 `atlas.launch.log_analysis` 导入。旧的 `atlas.launcher` 和 `atlas.log_analysis` 转发模块已移除。

## HTTP API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/launch/settings` | 启动配置 + 推荐内存 + Java 列表 + 安装状态 + 上限值 |
| PUT | `/api/launch/settings` | 保存配置。校验内存上限、窗口范围、用户名、Java 路径存在 |
| GET | `/api/launch/java` | 已入库的 Java 列表 |
| POST | `/api/launch/java/scan` | 扫描本机 Java 并写库 |
| GET | `/api/launch/memory` | 机器信息与内存推荐（含计算依据） |
| GET | `/api/launch/install` | 安装任务快照 + 安装状态 |
| POST | `/api/launch/install` | 202 启动后台安装（仅本机、单任务） |
| POST | `/api/launch/install/pick` | 打开系统目录选择器，取消后保持原目录 |
| PUT | `/api/launch/install/directory` | 保存 `path`，空字符串恢复默认 |
| POST | `/api/launch/install/{action}` | `pause`、`resume` 或 `cancel`，返回最新状态 |
| GET | `/api/launch/status` | 进程状态 + 安装状态快照 |
| POST | `/api/launch/start` | 启动游戏（仅本机、单实例），`game_chat=true` 为本次启动加载助手 |
| POST | `/api/launch/stop` | 停止当前游戏 |
| GET | `/api/launch/logs?offset=` | 启动器日志（字节游标增量） |

### 日志接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/launch/logs/selection` | 校验当前日志文件名、行号与摘要，生成选中行的临时引用 |
| POST | `/api/launch/logs/attachment` | 选择最近日志或上传 `file`，返回本机临时引用 |
| POST | `/api/pack/chat-stream` | 携带 `context.reference` 为 `{ "kind": "log", "token": "…" }` 的聊天请求，`value` 为玩家描述 |
| POST | `/api/launch/logs/analyze` | 旧版独立诊断接口，参数 `path` / `file` / `use_latest` / `followup` |
| POST | `/api/launch/logs/export` | 系统「另存为」，复制当前日志 |
| POST | `/api/launch/logs/pick` | 系统「打开」对话框，带 `?attach=true` 时只返回临时引用与文件信息 |
| POST | `/api/launch/logs/reveal` | 在资源管理器定位失败日志 |
| GET | `/api/launch/logs/download` | 非 Windows 的浏览器下载回退 |
| GET | `/api/launch/failure` | 最近一次失败记录 |

聊天请求使用普通会话的 NDJSON 流。引用在本机服务内有效，最长保留 30 分钟，最多缓存 128 份脱敏摘要。服务重启、过期或被新引用挤出时请重新选择。附件绑定账号和游戏目录，模型无法通过聊天请求指定文件路径。

兼容接口 `/api/launch/logs/analyze` 仍通过 SSE 依次发出 `start`、`stage`、`result`、`done`。该接口的 `path` 只接受日志目录内的文件或近期通过原生选择器选过的文件。`reveal` 只允许定位日志目录内的文件。

## 验证

在仓库根目录运行自动回归，检查配置校验、单实例、下载、目录同步、日志解析以及网页交互。

```powershell
.\.venv\Scripts\python.exe -B -m tests.verify_all --require-browser --only verify_launch verify_launch_contracts verify_game_chat verify_ui verify_downloads verify_install_ui verify_directory_sync verify_logs verify_log_boundaries verify_graphics_logs verify_diagnosis_ui
```

日志工具还可单独在禁用第三方包的环境下验证。第一条覆盖解析、分组、证据预算、本地诊断和终端入口。第二条使用模拟模型，检查旧入口导出、补查时 read 和 grep 的令牌脱敏、轮次上限及关闭补查的行为。

```powershell
.\.venv\Scripts\python.exe -B -S -m tests.integration.launch.verify_logs
.\.venv\Scripts\python.exe -B -S -m tests.integration.launch.verify_log_boundaries
```

### 人工验证

真实安装需要联网、磁盘空间和图形环境。以下命令隔离社区数据和游戏文件，关闭服务后测试目录仍会保留。

```powershell
$check = Join-Path $env:TEMP ("atlas-launch-" + [guid]::NewGuid())
.\.venv\Scripts\python.exe -m scripts.dev_server --port 18183 --data-root "$check\data" --game-root "$check\game"
```

1. 打开终端显示的本机地址，注册或登录测试账号。确认安装目录，开始安装后暂停并刷新，再继续至 100%。
2. 设置 Java、内存和窗口，等待「配置已保存」。启动后检查进程号和日志增量，退出或点停止后应能再次启动。
3. 在工作台加入 Mod，核对同步前后「已安装内容」的变化。再移除该 Mod 并预览，先取消确认原文件仍在，再确认同步并检查备份目录。
