# 启动游戏（游戏本体安装 + 启动配置）

> 对应侧栏「启动游戏」页签。版本固定在 **Minecraft Java 1.20.1 + Fabric 0.19.4**，
> 与 `resources.py` 中资源库的版本钉死保持一致；本页只调整「怎么启动」，不修改游戏内容。

## 0. 模块结构

本功能是一个独立的包 `atlas/launch/`，按职责拆分，便于单点修改与测试：

| 文件 | 职责 |
| --- | --- |
| `spec.py` | 版本钉死、`.minecraft` 目录布局、`minecraft-launcher-lib` 可选依赖加载 |
| `java.py` | 本机 Java 探测（Mojang 运行时 / PATH / JAVA_HOME / 常见厂商目录）与运行时清单 |
| `memory.py` | 按物理内存与 Mod 数推荐堆大小、手填上限 |
| `settings.py` | `launch_settings` 表、自定义 JVM 参数解析与保留项拦截、请求模型 |
| `runtime.py` | 本体安装任务、安装状态判定、启动命令组装 |
| `process.py` | 单实例进程注册表、失败日志自动留存（只保留一份） |
| `dialogs.py` | Windows 原生「打开 / 另存为」对话框（DPI 感知）与导出文件名 |
| `logs.py` | 人工挑选的日志文件路径白名单 |
| `log_analysis.py` | 纯标准库日志解析、错误归并、脱敏证据包、本地规则与两轮 AI 诊断 |
| `diagnosis.py` | SSE 分析阶段的用户可读文案 |
| `routes.py` | 全部 `/api/launch/*` 路由 |

`atlas/launcher.py` 与 `atlas/log_analysis.py` 保留为兼容入口，仅转发到上述包，
因此历史导入路径（`from atlas import launcher`）与验证脚本不受影响。

## 1. 它解决什么问题

社区里的整合包最终要落到本机能玩的游戏上。之前的流程停在「导出 .mrpack」——
文件生成了，但玩家还得自己找启动器、自己配 Java、自己决定给多少内存。本模块把这段补上：

- **装**：没有游戏本体的机器，点一次按钮就能装好 Minecraft + Fabric + Mojang Java 运行时。
- **配**：内存、窗口尺寸、用哪个 Java，按账号保存，下次进来直接启动。
- **跑**：直接拉起游戏进程，可查看日志、可停止。

PR 审阅者可以在任何一台干净机器上完整验证「安装 → 启动」全流程，不需要预置游戏文件。

## 2. 目录布局

全部文件放在一个启动器式的共享目录下，可用 `ATLAS_MVP_ROOT` 覆盖：

```text
<root>/                              # 默认 %LOCALAPPDATA%\BlockAtlas\mvp
└── .minecraft/
    ├── versions/
    │   ├── 1.20.1/                        # 原版
    │   └── fabric-loader-0.19.4-1.20.1/   # Fabric 档案（启动版本）
    ├── libraries/  assets/  runtime/       # 共享库、资源与 Mojang Java
    └── logs/blockatlas-launch-*.log        # 每次启动的命令与游戏输出
```

`root_dir()` 读 `ATLAS_MVP_ROOT`，缺省为 `%LOCALAPPDATA%\BlockAtlas\mvp`；
`minecraft_dir()` 即其下的 `.minecraft`。

## 3. 安装游戏本体

`install_runtime()` 走 `minecraft-launcher-lib`：

1. `install.install_minecraft_version("1.20.1", <minecraft_dir>)` —— 下载 client jar、
   assets、libraries，并安装 Mojang 自带的 Java 运行时（`runtime/java-runtime-gamma`）。
2. `mod_loader.get_mod_loader("fabric").install("1.20.1", ..., loader_version="0.19.4")`
   —— 安装 Fabric 档案，使用上一步下载的 Mojang Java，因此**没有系统 Java 的机器也能装**。

安装跑在后台线程里，进度通过 `GET /api/launch/install` 轮询：

| 字段 | 含义 |
| --- | --- |
| `status` | `idle` / `running` / `success` / `failed` |
| `stage` | 当前阶段（`Minecraft` / `Fabric` / `完成` / `失败`） |
| `detail` | 下载器当前的细粒度动作（如 `Download 1.20.1.jar`） |
| `current` / `total` | 阶段计数（2 个阶段） |
| `error` | 失败原因 |

> **进度条为什么不是百分比**：下载器对每个文件单独上报 `progress/max`，数字会反复归零，
> 直接当总进度会来回跳。界面因此采用**不确定态扫描条** + 阶段文字 + 当前文件名，
> 既能看出在动，又不谎报精度。条形动画是纯 CSS `transform`，不参与 JS 重绘。

## 4. 启动配置

| 项 | 说明 |
| --- | --- |
| **内存** | `auto` 按 `2048 + Mod 数 × 60 MB` 估算，上限为物理内存 60%；`manual` 由玩家指定，上下限 1024 MB ～ 物理内存 70%（`memory_ceiling()`），保证 JVM 真的能分配出来 |
| **窗口尺寸** | `--width` / `--height`，范围 640–7680，附 4 个常用预设 |
| **Java** | 扫描本机运行时（Mojang 运行时、`PATH`、`JAVA_HOME`、Oracle / Adoptium / Microsoft / Corretto / Zulu / BellSoft 等常见目录），逐个执行 `-XshowSettings:properties -version` 读取版本、发行方、架构后入库；列表可单选，也可手动填路径 |
| **自定义 JVM 参数** | 输入任意 JVM 选项后回车或点「添加」，已添加项以胶囊列出并可单个移除；值含空格时自动加引号。`-Xms` / `-Xmx` / `-Xmn` 由上面的「内存」统一管理，填写会被拒绝；`-cp` / `-classpath` / `-jar` / 模块参数等启动器保留选项同样拒绝。参数追加在 `-Xms512M -Xmx<内存>M` 之后 |
| **离线用户名** | 1–16 位字母/数字/下划线，离线 UUID 用 `OfflinePlayer:<name>` 的 MD5 改位生成，与主流启动器一致 |

设置按账号存在 `launch_settings` 表；Java 目录是机器维度的，存在 `java_runtimes` 表。

**Java 版本不做拦截**：Minecraft 后续版本对 Java 的要求各不相同，硬编码「1.20.1 必须 17+」
会在多版本共存时变成负担。页面只展示版本号，由玩家自己选择；选错会在日志里直接看到
`UnsupportedClassVersionError`。

## 5. 启动与停止

`POST /api/launch/start` 用 `minecraft-launcher-lib` 的 `get_minecraft_command()` 组装命令，
`subprocess.Popen` 拉起，日志重定向到 `logs/blockatlas-launch-<时间戳>-<微秒>.log`，每次启动使用独立文件。

安全与并发约束：

- **仅本机**：`launch_allowed` 只对 `127.0.0.1` / `::1` 放行，`ATLAS_ALLOW_REMOTE_LAUNCH=1` 仅供开发。
- **单实例**：同一时间只允许一个游戏进程；安装期间不允许启动，启动期间不允许安装。
- **停止**：`terminate()` 后等待 10 秒，超时改 `kill()`。

## 6. 日志

`GET /api/launch/logs?offset=<byte>` 返回该字节位置之后的新增内容：

- 首次请求（`offset` 省略）返回末尾 `lines` 行，并给出文件当前大小作为游标。
- 之后按游标增量读取，只发送**完整行**，避免多字节字符或半行被截断。
- 前端用 `appendChild(TextNode)` 追加，不重建节点；只有在滚动条本来就在底部时才自动跟随。
- 超过 2000 行时丢弃最旧的一半。

### 为什么状态面板不整块重绘

早期实现每次轮询都 `innerHTML = ...` 整个状态卡，`<pre>` 被整体替换、文字重排，
日志区肉眼可见地一闪一闪。现在：

1. 状态卡**只渲染一次骨架**，之后用「值变了才写」的方式更新 `textContent`。
2. 安装面板按 `dataset.shape`（`ready|missing` + `run|idle`）判断是否需要换结构，进度变化不重建。
3. 日志走上面的字节游标增量追加。

## 7. HTTP API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/launch/settings` | 启动配置 + 推荐内存 + Java 列表 + 安装状态 + 上限值 |
| PUT | `/api/launch/settings` | 保存配置；校验内存上限、窗口范围、用户名、Java 路径存在 |
| GET | `/api/launch/java` | 已入库的 Java 列表 |
| POST | `/api/launch/java/scan` | 扫描本机 Java 并写库 |
| GET | `/api/launch/memory` | 机器信息与内存推荐（含计算依据） |
| GET | `/api/launch/install` | 安装任务快照 + 安装状态 |
| POST | `/api/launch/install` | 202 启动后台安装（仅本机、单任务） |
| GET | `/api/launch/status` | 进程状态 + 安装状态快照 |
| POST | `/api/launch/start` | 202 启动游戏（仅本机、单实例） |
| POST | `/api/launch/stop` | 停止当前游戏 |
| GET | `/api/launch/logs?offset=` | 启动器日志（字节游标增量） |

## 8. 数据表

```sql
CREATE TABLE IF NOT EXISTS java_runtimes (
  path TEXT PRIMARY KEY, version TEXT, vendor TEXT, arch TEXT,
  major INTEGER, source TEXT, seen_at TEXT
);
CREATE TABLE IF NOT EXISTS launch_settings (
  uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  memory_mode TEXT, memory_mb INTEGER, width INTEGER, height INTEGER,
  jvm_args TEXT, java_path TEXT, username TEXT, updated_at TEXT
);
```

## 9. 验证

```bash
python -m atlas.tools.verify_launch
python -m atlas.tools.verify_logs   # AI 日志诊断（见第 10 节）
```

覆盖：Java 扫描与入库、Java 版本号归一化（`1.8.0_401 → 8`）、内存推荐与上限、
自定义 JVM 参数解析与保留项拦截、按账号隔离的配置读写、输入校验、固定版本命令组装、
安装任务成功/失败路径、单实例锁、停止、日志字节游标（增量 / 半行 / 空增量）、
仅回环地址可启动。

`verify_launch` 全程使用 mock，不联网、不下载、不启动真实游戏。
真实「安装 → 启动」的人工验证步骤见第 11 节。

## 10. AI 日志诊断（TUI）

启动日志动辄几千行，玩家很难从堆栈里看出根因。`atlas/tools/log_tui.py` 是一个
纯标准库的命令行工具：先把日志解析成结构化证据包，再用规则或已配置的文本模型给出诊断。

```bash
# 生成本地示例崩溃日志（不需要装 Minecraft，写完就能直接看效果）
python -m atlas.tools.log_tui --demo --root %TEMP%\atlas-demo

# 交互菜单（默认取最新一次启动日志）
python -m atlas.tools.log_tui --root %TEMP%\atlas-demo

# 只列日志 / 只跑本地规则 / 单次 AI 分析
python -m atlas.tools.log_tui --list
python -m atlas.tools.log_tui --local
python -m atlas.tools.log_tui --analyze --json

# 指定日志或目录
python -m atlas.tools.log_tui --log path/to/blockatlas-launch-*.log
set ATLAS_MVP_ROOT=%TEMP%\atlas-launch-check
```

### 页面入口

「启动游戏」页底部有独立的 **AI 日志诊断** 卡片（不再和运行状态挤在一起）：

1. 点 **选择日志并分析** 会弹出系统文件选择器，默认落在 `<minecraft>/logs`；
   一次只能选一份日志（≤ 4 MB）。
2. 选中后在该卡片自己的窗口里以 SSE 流式输出：文件信息 → 模型阶段
   （`第 1 轮` / `补充查看` / `第 2 轮`）→ 最终结论。
3. 分析期间按钮显示呼吸圆点动画（`prefers-reduced-motion` 下自动降级）并禁止重复点击。
4. 存在失败日志时，卡片里额外显示 **分析上次失败日志**。
5. 未配置文本模型时自动降级为本地规则诊断，按钮依然可用。
6. 非 Windows 或缺少 PowerShell 时，自动退回浏览器文件选择器。

「分析上次失败日志」优先读取该次启动的原始日志；结果展示文件名和内容摘要标识，便于区分多次分析。固定失败副本不参与最新启动日志的排序。

「运行状态」卡片里则是 `查看日志`、`日志导出`、`刷新`：

- **日志导出** 用系统「另存为」对话框导出当前启动日志，默认文件名与目录取自
  `<minecraft>/logs`；取消时不产生文件。
- **刷新** 只更新状态卡，不会影响 AI 诊断结果。

### 启动失败处理

游戏进程以非 0 退出码结束时（或被外部结束）：

1. 后端把该次日志复制成**唯一一份** `logs/blockatlas-launch-failure.log`；
   下次失败直接覆盖，不会堆积。
2. 前端轮询 `/api/launch/status` 发现新失败后弹窗：「游戏启动失败 · 退出码 N」，
   并显示自动保存路径。
3. 弹窗提供两个动作：
   - **查看日志**：调用 `POST /api/launch/logs/reveal`，在资源管理器中选中该文件；
   - **AI 分析**：关闭弹窗、滚动到 AI 卡片，直接用这份失败日志发起诊断。
4. 弹窗每个失败只提示一次（按 stamp 记录在 `sessionStorage`）；用户主动停止不算失败。

对应的 HTTP 接口：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/launch/logs/analyze` | SSE 诊断；参数 `path` / `file` / `use_latest` / `followup` |
| POST | `/api/launch/logs/export` | 系统「另存为」，复制当前日志 |
| POST | `/api/launch/logs/pick` | 系统「打开」对话框，默认目录为 logs |
| POST | `/api/launch/logs/reveal` | 在资源管理器定位失败日志 |
| GET | `/api/launch/logs/download` | 非 Windows 的浏览器下载回退 |
| GET | `/api/launch/failure` | 最近一次失败记录 |

`path` 只接受 `<minecraft>/logs` 内的文件，或本次会话中通过 `pick` 选过的文件，
其余一律 403；`reveal` 同样只允许 logs 目录。

响应是 `text/event-stream`，事件依次为 `start` → `stage`（可多次）→ `result` → `done`；
失败时发 `error` 再 `done`。上传只用于分析，不落盘。

### 菜单

| 项 | 作用 |
| --- | --- |
| `[1]` 概览与统计 | 版本、Java、内存、窗口、各级别计数 |
| `[2]` 错误分组 | 按 signature 归并 WARN/ERROR/FATAL，显示次数、首行号与堆栈 |
| `[3]` 浏览原始日志 | 按级别/关键字过滤后分页浏览 |
| `[4]` 预览证据包 | 展示**将发送给模型的全部内容**（已脱敏） |
| `[5]` 本地规则诊断 | 无模型也能用，覆盖 Java 版本、OOM、依赖缺失、Mixin、GLFW、退出码等 |
| `[6]` AI 分析 | 调用文本模型；模型可主动要求追加一轮受限查询 |
| `[7]` 切换日志 | 从历史启动日志中选择 |
| `[8]` 导出结果 | 把诊断结果与证据包写入 JSON |

### 模型配置优先级

1. `--url` / `--model` / `--api-key`
2. 应用数据库里管理员保存的社区 `text` 配置（`ai_settings` 表，Windows 下经 DPAPI 解密）
3. `DEEPSEEK_API_KEY` / `DEEPSEEK_MODEL`
4. 都没有 → 只提供本地规则诊断

复用 `ai_settings.request_chat()`，不新增模型客户端，也不接触个人密钥。

### 隐私边界

证据包只包含：版本文本、Java 可执行文件名、内存/窗口、Mod 数量、日志行数、退出码、
错误分组与日志尾部。以下内容**不会**发送：

- 完整启动命令行（`command=` 整行替换为 `<redacted>`）
- 用户主目录、`%LOCALAPPDATA%`、`ATLAS_MVP_ROOT` 等绝对路径（替换为 `<home>` 等占位）
- 离线用户名（替换为 `<player>`）

菜单 `[4]` 可在发送前完整预览证据包。

### 追问机制

第一轮请求后，模型可以返回 `need_more=true` 与最多 4 条查询：

- `grep`：字面量匹配（服务端用 `re.escape`，不执行模型提供的正则），可限定级别，最多 50 条
- `read`：行号区间，最多 80 行

服务端校验通过才执行，非法查询进入 `rejected` 而不报错。第二轮把查询结果一起交给模型，
并明确要求给出最终结论。**最多两轮**，总预算默认 60 秒；第二轮失败时保留第一轮结果并标记 `partial`。

### 已知边界

- 只分析本启动器捕获的 console 输出（`blockatlas-launch-*.log`），不含 Minecraft 自己的
  `logs/latest.log` 与 `crash-reports/`
- 服务重启后进程内记录丢失，但磁盘日志仍在，工具直接扫描日志目录
- 日志里的命令、路径与用户名会被脱敏，因此模型无法据此判断具体安装位置
- 目前是独立 TUI；核心逻辑在 `atlas/launch/log_analysis.py`（纯标准库），页面、TUI 与后续接口共用同一份实现


## 11. 人工验证（干净机器）

```bash
# 1. 用一个空目录，避免使用已有游戏
set ATLAS_MVP_ROOT=%TEMP%\atlas-launch-check

# 2. 启动服务
python -m uvicorn atlas.server:app --host 127.0.0.1 --port 18183

# 3. 浏览器打开 http://127.0.0.1:18183/ ，登录后进入「启动游戏」
#    4. 点「安装游戏本体」，等待阶段走到「完成」（约 500 MB）
#    5. 选 Java、设内存与窗口，点底部的「启动游戏」
```

预期：安装完成后徽标变为「可启动」；启动后状态卡显示 PID，日志逐行追加且不闪烁；
关闭游戏或点「停止游戏」后按钮回到「启动游戏」。

## 12. 已知边界

- 版本写死为 1.20.1 + Fabric 0.19.4；多版本管理未实现（本 PR 刻意不引入版本选择，避免与资源库的版本钉死冲突）。
- 在整合包工作台使用「安装到游戏」，将草稿中的 Mod 和光影分别安装到 `.minecraft/mods`、`.minecraft/shaderpacks`；启动页用于查看已安装文件和打开目录。光影需要在游戏设置里选择启用。
- 针对默认 Sodium 0.5.13，光影前置使用 Iris 1.7.6；安装替换时会把同类旧版文件移至 `mods/.blockatlas-disabled`，不清理其他额外 Mod。
- `terminate()` 不杀进程树，用第三方启动脚本包一层时可能残留子进程。
- 窗口标题不可配置：Minecraft 1.20.1 的客户端参数里没有 `--title`，标题由游戏内部 GLFW 设置，
  改写需要注入系统 API 或 mod，收益不抵复杂度，故不实现。
