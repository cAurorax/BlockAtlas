<div align="center">

# 🧱 方块工坊 · Block Atlas

**面向 Minecraft（Java 1.20.1 / Fabric）的跨平台玩法社区、整合包工作台、AI 改包工坊与一键启动器**

*从一篇实机分享帖出发，把喜欢的玩法直接带进你的 `.mrpack` 整合包与本地游戏目录*

<p>
  <a href="https://github.com/cAurorax/BlockAtlas/releases/latest">
    <img alt="Release" src="https://img.shields.io/github/v/release/cAurorax/BlockAtlas?style=flat-square&color=2E7D32&label=Windows%20Release" />
  </a>
  <img alt="Platform" src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-0078D6?style=flat-square" />
  <img alt="Minecraft" src="https://img.shields.io/badge/Minecraft-Java%201.20.1%20%7C%20Fabric-3C8527?style=flat-square" />
  <img alt="Backend" src="https://img.shields.io/badge/Backend-FastAPI%20%2B%20SQLite-009688?style=flat-square&logo=fastapi&logoColor=white" />
  <img alt="AI Mode" src="https://img.shields.io/badge/AI-Local--First%20%26%20LLM--Ready-F59E0B?style=flat-square" />
</p>

<p>
  <a href="#-项目简介">项目简介</a> •
  <a href="#-界面预览">界面预览</a> •
  <a href="#-核心特性">核心特性</a> •
  <a href="#-快速开始">快速开始</a> •
  <a href="#-3-分钟完整体验路线">体验路线</a> •
  <a href="#-ai-模型配置">AI 配置</a> •
  <a href="#-技术架构与目录结构">技术架构</a> •
  <a href="#-项目文档索引">文档索引</a> •
  <a href="#-测试验证与说明">测试与说明</a>
</p>

<br />

<img src="docs/screenshots/feed.png" alt="方块工坊 · 玩家广场主界面" width="92%" />

</div>

---

## 📖 项目简介

**方块工坊（Block Atlas）** 是一款本地优先（Local-First）的 Minecraft 玩家社区、整合包工作台与游戏启动应用，致力于打通「**看到喜欢的玩法 → 搞清对应 Mod / 光影 → 派生修改整合包 → 一键同步与启动游戏 → 诊断日志并反馈实测**」的完整链路。

当你刷到一条“一斧伐倒整棵树”的分享帖时，可以直接点击作者标注的视频时间点提取对应 Mod，或一键派生作者当时发布的整份整合包版本，在自己的草稿中通过自然语言指令、推荐追问或截图检索继续调整，既可生成标准 Modrinth `.mrpack` 文件与跨端取包码，也可直接同步到游戏目录并拉起 Minecraft 1.20.1 + Fabric 实例。

```mermaid
flowchart LR
    A["🎬 玩家广场 & 社交<br/>图文/视频时间点 · 好友/群聊"] --> B["📦 云端 Mod & 光影库<br/>版本快照 · Modrinth 发现与收藏"]
    B --> C["🛠️ 整合包工作台 & AI 工坊<br/>一键派生 · 健康评估 · 对话/识图改包"]
    C --> D["🚀 导出 .mrpack & 本地启动<br/>24h 取包码 · 一键同步与安装运行"]
    D --> E["🧪 实测墙 & AI 日志诊断<br/>成功/异常反馈 · 规则与两轮 AI 排障"]
    E -.-> A
```

- **Windows 用户**：可直接前往 [Releases](https://github.com/cAurorax/BlockAtlas/releases/latest) 下载绿色免安装桌面版（`BlockAtlas-v1.0.0-win64.zip`），无需安装 Python 或 Minecraft，双击即用。
- **macOS / Linux / 开发者**：克隆本仓库源码，4 行命令即可在本地启动完整 Web 玩家端与管理后台；仓库同时包含原生微信小程序工程与 Windows WebView2 桌面壳源码。

---

## 🖼️ 界面预览

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/login.png" alt="登录界面" />
      <br />
      <sub><b>登录页</b> · 分屏视觉入口与内置演示账号折叠面板</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/library.png" alt="Mod 资源库" />
      <br />
      <sub><b>Mod 资源库</b> · 版本锁定清单、收藏筛选与 Modrinth 一键导入</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/bench.png" alt="整合包工作台" />
      <br />
      <sub><b>整合包工作台</b> · 草稿来源对比、锁定/撤销保护与 AI 对话改包</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/ai-workshop.png" alt="AI 工坊" />
      <br />
      <sub><b>AI 工坊</b> · 对话改整合包与画面找玩法双入口及模式状态</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/vision-search.png" alt="画面找玩法" />
      <br />
      <sub><b>画面找玩法</b> · 支持图片/视频抽帧框选检索相似效果 Mod</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/personal-models.png" alt="我的模型设置" />
      <br />
      <sub><b>个人模型设置</b> · 独立覆盖文本/视觉通道，密钥 DPAPI 加密不回显</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/admin-dashboard.png" alt="社区运营概览" />
      <br />
      <sub><b>独立运营后台</b> · 活跃指标、七日增长柱状图与举报审核入口</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/admin-ai.png" alt="后台 AI 模型设置" />
      <br />
      <sub><b>社区 AI 配置</b> · 管理员统一管理社区默认与审核辅助模型</sub>
    </td>
  </tr>
</table>

<details>
<summary>📱 展开查看移动端 / 窄屏响应式布局（左侧像素物品栏导航）</summary>
<p align="center">
  <br />
  <img src="docs/screenshots/mobile.png" alt="移动端像素物品栏布局" width="320" />
</p>
</details>

---

## ✨ 核心特性

### 1. 玩家广场、个人主页与通知中心
- **富媒体动态分享**：支持发布文字、图片（JPG / PNG / WebP / GIF）与 MP4 视频动态，按关键词、标签与日期（北京时间）组合检索。
- **权限与社区互动**：帖子支持设置 **公开 / 好友可见 / 仅自己可见** 三级权限，并支持 1–5 星评分、嵌套评论回复、敏感词过滤与举报。
- **玩法与整包绑定**：作者可为帖子关联 Mod 与视频秒数标记（点击即可跳至对应片段并加入草稿），也可在发帖时冻结当前草稿生成**不可变整包版本**。
- **个人主页与通知中心**：支持预设高清玩家头像与自定义头像上传、个人简介维护，以及评论、好友申请、系统处理等站内通知提醒。

### 2. 好友社交、群聊与冲突协作
- **好友关系与私信**：点击作者头像或昵称直达玩家主页发起或处理好友申请；支持好友一对一私聊与多人群聊。
- **群内整合包共享与差异对比**：支持将整合包草稿直接分享到对话中，接收方可在会话内查看双方组件差异并一键合并入己方草稿。
- **Mod 冲突图谱**：可视化展示工作台组件间的兼容关系、冲突节点与必需前置依赖链路，并在群聊协作时提前拦截冲突组件并入。

### 3. 云端 Mod 与光影资源库
- **Modrinth 在线发现与分页**：面向 **Minecraft Java 1.20.1 / Fabric**，内置 5 款真实 Modrinth 热门资源并固定版本与校验信息，同时支持在线关键词检索、分类浏览、分页与链接/slug 预览导入。
- **光影包支持（初版）**：资源库提供 **Mod / 光影包 / 我的收藏** 三个分类；光影包可直接加入草稿，自动校验 Iris 与匹配版本的 Sodium 前置（更多细节与限制见 [光影资源说明](docs/SHADER_RESOURCES.md)）。
- **收藏与实测笔记**：Mod 与光影收藏均按账号保存，并支持按具体锁定版本记录个人实测笔记。

### 4. 整合包工作台、版本派生与导出
- **不可变版本快照与派生谱系树**：每次随帖发布的整合包都会生成带 SHA-256 摘要的不可变版本快照；任意玩家可查看完整派生血缘树并点击 **「基于这一版修改」** 派生到个人草稿，实时展示增删差异，不影响原帖。
- **健康度评估与方案预设**：工作台实时评估整合包健康等级、依赖完整度与冲突风险，并支持将常用搭配保存为草稿预设或导入已有 `.mrpack` 方案。
- **版本实测墙与跨端取包**：每个整包版本拥有独立的实测记录墙（**成功 / 异常 / 未启动**），支持关联公开媒体帖作为实测证据；一键导出标准 `.mrpack` 与 **24 小时有效取包码**，可在电脑端 `/pickup` 页面直接取回下载。

### 5. AI 工坊（对话改包、候选推荐与截图检索）
- **对话改包与多轮推荐追问**：支持添加、移除、锁定、解锁与多步撤销（最多保留 30 步历史）；可在工作台直接发送「推荐三个小地图」等指令由模型给出真实候选列表与理由，继续追问或确认加入后才修改草稿，并自动补齐必需前置、防止误删锁定/基础依赖与跨端并发覆盖。
- **画面找玩法（图片 / 视频抽帧）**：支持上传或拖入 JPG / PNG / WebP 截图及 MP4 / WebM 游戏录像（视频可拖动进度条定格抽帧），缩放平移并自由框选局部区域，结合可选描述检索实现相似效果的候选 Mod 与理由（原始画面不落库）。
- **离线可用 + 在线大模型双模式**：默认本地模式采用中文指令解析与参考图特征比对，无需任何 API Key 即可完整体验；配置在线模型后无缝切换。

### 6. 启动游戏与 AI 日志诊断
- **一键安装游戏本体**：无 Minecraft 环境的机器点一次即可在共享目录下装好 **1.20.1 + Fabric 0.19.4** 与 Mojang Java 运行时，后台任务 + 阶段状态追踪。
- **组件同步与启动配置**：支持一键将工作台中的 Mod 与光影同步安装到游戏目录；自动探测本机 Java、按物理内存与 Mod 数推荐堆大小、支持窗口尺寸与自定义 JVM 参数。
- **单实例运行与两轮 AI 日志诊断**：实时显示进程 PID 与增量日志流，失败自动留存诊断副本，支持离线规则排障、两轮 AI 深度日志诊断以及命令行工具 `atlas/tools/log_tui.py`（详见 [启动游戏模块文档](docs/GAME_LAUNCH.md)）。

### 7. 独立 Web 运营后台
- 提供完全独立的 `/admin` 后台界面与管理员 Bearer 会话，覆盖运营统计概览、举报审核闭环、帖子下架/恢复、用户停用/删除、资源说明维护、敏感词库、社区 AI 模型设置与完整操作审计日志。
- 举报审核支持按需生成 **AI 辅助证据摘要**（离线时自动降级为本地证据整理），辅助审核员核对原帖并人工做出保留或下架决定。

### 8. 用户故事可执行化与全量回归
- 将需求清单与自动化接口验收统一在 [`docs/user-stories/stories.json`](docs/user-stories/stories.json)（16 条用户故事、78 条可执行验收条件），同时通过 `GET /api/stories` 对外提供只读查询。
- 提供 `python -m atlas.tools.verify_stories` 逐条执行验证并生成汇报文档，以及 `python -m atlas.tools.verify_all` 隔离跑完所有测试套件（详见 [用户故事文档](docs/user-stories/README.md)）。

---

## 🚀 快速开始

### 方式一：Windows 绿色免安装桌面版（推荐）
1. 前往 [Releases](https://github.com/cAurorax/BlockAtlas/releases/latest) 下载 `BlockAtlas-v1.0.0-win64.zip`。
2. 完整解压后双击 **`方块工坊.exe`** 即可打开桌面客户端（内置本地服务，监听 `127.0.0.1:18283`，无需安装 Python 或 Minecraft）。
3. 桌面发行版业务数据存放于 `%LOCALAPPDATA%\BlockAtlas\StudioRelease\data`。

### 方式二：macOS / Linux / Windows 源码运行（推荐跨平台与开发者）

需要 **Python 3.10+**（推荐 3.12）：

```bash
git clone https://github.com/cAurorax/BlockAtlas.git
cd BlockAtlas

# 创建虚拟环境并安装依赖
python3 -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 初始化演示数据并启动服务（已有用户时不会覆盖数据）
python -m atlas.seed
python -m uvicorn atlas.server:app --host 127.0.0.1 --port 18182
```

> Windows 源码用户也可直接双击 [`atlas/start.cmd`](atlas/start.cmd) 一键创建环境并启动。

启动后在浏览器访问：

| 入口 | 源码运行地址（端口 `18182`） | Windows 发行版地址（端口 `18283`） | 用途 |
| --- | --- | --- | --- |
| **玩家社区** | `http://127.0.0.1:18182/` | `http://127.0.0.1:18283/` | 玩家广场、资源库、AI 工坊、整合包工作台、启动游戏 |
| **Web 管理后台** | `http://127.0.0.1:18182/admin` | `http://127.0.0.1:18283/admin` | 独立管理员登录，审核举报、用户/帖子与 AI 设置 |
| **电脑取包页** | `http://127.0.0.1:18182/pickup` | `http://127.0.0.1:18283/pickup` | 输入 24 小时取包码下载 `.mrpack` |

### 方式三：原生微信小程序（可选）
- 在微信开发者工具中导入 `atlas/miniprogram/`（含 12 个原生页面，默认连接 `http://127.0.0.1:18182`）。
- 本地调试请在开发者工具开启「不校验合法域名」；真机调试需将 `atlas/miniprogram/app.js` 中的 `baseUrl` 改为局域网/公网可达地址。

### 内置演示账号

| 角色 | 昵称 | 用户名 | 初始密码 |
| --- | --- | --- | --- |
| 玩家 | 北岸松林 | `alice` | `Alice123!` |
| 玩家 | 林地巡游者 | `bob` | `Bob12345!` |
| 玩家 | 红石档案员 | `carol` | `Carol123!` |
| 管理员 | 工坊管理员 | `admin` | `Admin123!` |

---

## 🎯 3 分钟完整体验路线

1. **看玩法与时间点标记**：用 `alice` 登录，打开《林场日志｜一斧伐倒整棵树》，展开 **「关联玩法与整合包」**，点击作者标记跳至视频第 3 秒。
2. **从作者版本派生整合包**：点击 **「查看整包与实测 → 基于这一版修改」**，在工作台查看草稿来源、血缘树与差异，后续增删不影响原帖。
3. **对话改包与规则保护**：输入 `加上配方查询，锁定性能优化`，观察 `JEI` 自动加入、`Sodium` 被锁定；再输入 `移除性能优化` 或 `移除基础依赖` 触发保护提示，点击 **「撤销」** 回退。
4. **画面找玩法 & Modrinth 导入**：在「AI 工坊 → 画面找玩法」上传图片或拖入游戏视频抽帧框选检索候选 Mod；在「资源库」检索 Mod 或光影并加入草稿、确认入库。
5. **导出 `.mrpack` 或本地启动游戏**：在工作台点击 **「生成最终包」** 下载 `.mrpack` 或复制取包码到 `/pickup`，也可同步安装到游戏目录并在「启动游戏」页拉起实例。
6. **独立后台审核闭环**：打开 `/admin` 使用 `admin` 登录，查看运营统计、用户/帖子管理及举报证据摘要审核流程。

---

## 📚 内置 Mod 资源目录

预置目录对应 **Minecraft Java 1.20.1** 与 **Fabric Loader 0.19.4**，支持通过 Modrinth 在线扩充 Mod 与光影包：

| Slug | Mod 名称 | 锁定版本 | 必需依赖 | 核心作用 |
| --- | --- | --- | --- | --- |
| `fabric-api` | Fabric API | `0.92.12+1.20.1` | — | Fabric 生态通用前置与基础钩子库 |
| `sodium` | Sodium | `mc1.20.1-0.5.13-fabric` | — | 高性能渲染引擎，大幅提升帧率、减少卡顿 |
| `jei` | Just Enough Items (JEI) | `15.56.0.205` | `fabric-api` | 物品清单与合成配方查询 |
| `fallingtree` | FallingTree | `1.20.1-4.3.6` | `fabric-api` | 砍伐一格木头即可连锁伐倒整棵树 |
| `appleskin` | AppleSkin | `2.5.2+mc1.20.1` | `fabric-api` | 饥饿值、饱食度与食物恢复量 HUD 增强 |

---

## 🤖 AI 模型配置

**无需任何 API Key 即可完整体验本地模式。** 配置在线大模型后，工作台可根据真实候选给出推荐与多轮追问（默认最多 3 项，指定数量时最多 5 项），并由服务端统一校验正式版本、必需依赖与已知冲突。

### 支持的服务商与两级配置
- **内置预设服务商**：DeepSeek（`api.deepseek.com`）、Google Gemini（文本）、阿里云百炼 DashScope（`dashscope.aliyuncs.com`）、OpenAI（`api.openai.com`）及受支持的阿里云百炼区域 MaaS HTTPS 端点。
- **文本通道**：需兼容 Chat Completions 且支持 JSON 输出；用于玩家对话改包、候选推荐、日志两轮诊断与后台举报摘要。
- **视觉通道**：需支持多模态 `image_url` 输入；玩家主动勾选在线识图时仅发送重新编码的裁剪区域。
- **Windows 网页实时配置**：
  - 玩家在 **「AI 工坊 → 我的模型设置」**（`/#ai`）配置个人模型，优先级高于社区默认；
  - 管理员在 **「AI 模型设置」**（`/admin#ai`）配置社区默认与后台审核模型；
  - 密钥使用 Windows **DPAPI（`CryptProtectData`）** 加密落盘，永不回显明文；点击 **「测试连接」** 才会发起探针请求。
- **macOS / Linux 环境变量配置**：
  非 Windows 系统出于安全原因拒绝明文落盘密钥，启动服务前通过环境变量配置即可：
  ```bash
  # 文本模型（对话改包、日志诊断 & 审核摘要）
  export DEEPSEEK_API_KEY="your-api-key"
  export DEEPSEEK_MODEL="deepseek-chat"

  # Google Gemini 文本通道（密钥从服务进程环境读取）
  export GEMINI_MODEL="<模型 ID>"
  export GEMINI_API_KEY="<本机密钥>"

  # 视觉模型（画面找玩法，可选）
  export ATLAS_VISION_URL="https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
  export ATLAS_VISION_MODEL="qwen-vl-max"
  export ATLAS_VISION_KEY="your-vision-key"
  ```

---

## 🏗️ 技术架构与目录结构

### 技术栈

| 层级 | 技术选型 |
| --- | --- |
| 后端服务 | Python 3.12 + FastAPI + Uvicorn + Pydantic + Pillow |
| 数据存储 | SQLite（WAL 模式 + 强制外键 + 参数化 SQL）+ 本地媒体文件存储 |
| Web 前端 | 原生 HTML5 / CSS3 / ES Modules（零外部 CDN 依赖，响应桌面/平板/手机宽度） |
| 桌面壳（Windows） | C# (.NET WinForms) + Microsoft Edge WebView2 SDK（`atlas/desktop/`） |
| 小程序端 | 原生微信小程序 WXML / WXSS / JS，12 个页面（`atlas/miniprogram/`） |

### 安全设计要点
- **密码与会话**：随机盐 + 260,000 轮 `PBKDF2-HMAC-SHA256` 密码存储；会话表仅保存令牌 SHA-256 摘要，7 天过期；Web 使用 `HttpOnly` + `SameSite=Strict` Cookie；改密或停用立即撤销全部会话。
- **接口与媒体防护**：登录接口按 IP 限流（20 次/分钟）；全局设置 `X-Content-Type-Options: nosniff`、`Referrer-Policy: same-origin` 与 `Cache-Control: no-store`；私密媒体经服务端权限校验后输出。
- **上传与外呼校验**：上传校验字节上限（媒体 ≤ 50 MB，截图检索 ≤ 8 MB）、MP4 `ftyp` 头签名与 Pillow 解码；大模型接口地址经 HTTPS 白名单与禁止重定向校验。

### 仓库目录结构

```text
BlockAtlas/
├── atlas/                          # 方块工坊核心应用
│   ├── server.py                   #   主服务入口、工作台路由、AI 改包与 .mrpack 导出
│   ├── seed.py                     #   首次运行示例社区数据初始化
│   ├── sources.json                #   内置 5 款 Mod 描述与图标映射
│   ├── start.cmd                   #   Windows 源码一键启动脚本
│   ├── ui_assets.py                #   前端静态资源内容哈希防缓存挂载
│   ├── resources.py / providers.py #   Modrinth API v2 在线发现、预览、依赖与冲突校验
│   ├── shaders.py / shaderpacks.py #   光影检索、收藏、Iris 校验与游戏目录同步安装
│   ├── postpacks.py                #   不可变整包版本快照、派生血缘与版本实测墙
│   ├── pack_health.py / presets    #   整合包健康度评估（pack_health.py）与预设方案（pack_presets.py）
│   ├── conflicts.py                #   Mod 冲突图谱与依赖链路接口
│   ├── chat.py / notifications.py  #   好友私聊/群聊协作、站内通知中心
│   ├── profiles.py / feedback.py   #   个人主页/头像设置、收藏/分版本笔记与举报
│   ├── ai_settings.py              #   个人/社区两级模型配置、DPAPI 加密与连通性探针
│   ├── conversation.py / vision.py #   对话推荐与多轮追问、截图裁剪与视觉检索
│   ├── recommendations.py          #   AI 与规则候选推荐引擎
│   ├── admin_extra.py              #   管理员审核决策、AI 辅助证据摘要与资源说明维护
│   ├── stories.py                  #   用户故事清单只读接口（GET /api/stories）
│   ├── launcher.py / log_analysis.py # 历史兼容转发入口（转发至 atlas/launch/）
│   ├── launch/                     #   启动游戏功能包（安装 → 同步 → 启动 → 日志诊断）
│   │   ├── spec.py / java.py       #     版本钉死、.minecraft 目录、本机 Java 探测
│   │   ├── memory.py / settings.py #     堆内存推荐、启动配置与自定义 JVM 参数
│   │   ├── runtime.py / mods_sync.py #   本体安装、Mod/光影同步与启动命令组装
│   │   ├── process.py / dialogs.py #     单实例进程表、失败日志留存与原生文件框
│   │   ├── logs.py / diagnosis.py  #     日志路径白名单与 SSE 诊断阶段文案
│   │   ├── log_analysis.py         #     纯标准库日志解析、脱敏证据包、规则与两轮 AI 诊断
│   │   └── routes.py               #     全部 /api/launch/* 路由
│   ├── web/                        #   Web 玩家端与独立管理后台源码
│   │   ├── index.html / admin.html #     玩家社区与管理员后台 HTML 入口
│   │   ├── css/                    #     12 个模块化样式表（含 video-timeline.css）
│   │   ├── js/                     #     22 个原生 ES Modules 交互脚本（含 video-timeline.js）
│   │   └── images/                 #     内置 Mod/场景图与高清像素头像资源
│   ├── miniprogram/                #   原生微信小程序源码（12 个页面）
│   ├── desktop/                    #   Windows WinForms + WebView2 桌面壳 C# 源码与构建入口
│   └── tools/                      #   自动化测试、CLI 工具与浏览器脚本
│       ├── verify_all.py           #     全量隔离回归总入口（逐一汇总结果与耗时）
│       ├── verify_*.py             #     各模块与用户故事（verify_stories.py）隔离验证套件
│       ├── browser/*.cjs           #     Playwright 端到端界面与小程序静态检查脚本
│       ├── log_tui.py              #     日志诊断命令行交互工具
│       └── dev_server.py           #     本地开发启动器（密钥只读环境变量）
├── backend/                        # 共享社交、鉴权、媒体权限、敏感词与 SQLite 底座
├── mc-demo/                        # 内置 Mod 清单（catalog.js）、实机录像（minecraft-showcase.webm）与示例动画
├── docs/                           # 项目文档中心、设计规范、截图与用户故事清单
├── requirements.txt                # 运行时 Python 依赖
├── requirements-dev.txt            # 测试验证依赖
└── README.md
```

---

## 📑 项目文档索引

更多模块设计细节与开发维护指南已集中收拢至 [`docs/`](docs/README.md)：

| 文档 | 内容摘要 |
| --- | --- |
| [文档中心总览 (`docs/README.md`)](docs/README.md) | 文档目录索引与定位说明 |
| [视觉与空间设计规范 (`docs/DESIGN.md`)](docs/DESIGN.md) | Obsidian & Emerald 色彩系统、体素 3D 元素与响应式交互约束 |
| [启动游戏模块文档 (`docs/GAME_LAUNCH.md`)](docs/GAME_LAUNCH.md) | 游戏本体安装、Java/内存规划、自定义 JVM 参数、进程管理与 AI 日志诊断 |
| [光影资源说明 (`docs/SHADER_RESOURCES.md`)](docs/SHADER_RESOURCES.md) | 光影库筛选、Iris 前置校验、`.mrpack` 导出与游戏目录安装边界 |
| [用户故事与验收指南 (`docs/user-stories/README.md`)](docs/user-stories/README.md) | 需求单一事实来源 [`stories.json`](docs/user-stories/stories.json) 格式与自动验收说明 |

---

## 🧪 测试验证与说明

### 一键全量回归

所有验证脚本均使用独立临时 SQLite 数据库（位于仓库内 `.verify-tmp/` 并自动清理），**不会修改运行中的社区数据**：

```bash
pip install -r requirements-dev.txt
python -m atlas.tools.verify_all
```

> - `requirements-dev.txt` 使用 `httpx2`：当前 Starlette 的 `TestClient` 依赖该包名，装成 `httpx` 会在导入时报 `requires the httpx2 package`。
> - `verify_social` 需要 Node + Playwright + 本机 Chrome；`verify_all` 检测不到浏览器环境时会标记为 `SKIP` 而不是失败。
> - 也可用 `--only` 指定子集，例如：`python -m atlas.tools.verify_all --only verify_stories verify_shaderpacks`。

### 分模块验证脚本清单

| 领域 | 验证脚本（`python -m atlas.tools.<名称>`） | 覆盖范围 |
| --- | --- | --- |
| **总控 & 需求** | `verify_all`、`verify_stories` | 全套一键回归；16 条用户故事 / 78 条自动化接口验收 |
| **社区与社交** | `verify`、`verify_profiles`、`verify_chat`、`verify_social`、`verify_timeline` | 广场发帖/权限/后台治理、个人主页头像、群聊共享、Playwright 社交端到端、视频多时间点玩法轴与 WebM 上传 |
| **资源与工坊** | `verify_studio`、`verify_online_search`、`verify_conflicts`、`verify_packdiff`、`verify_health_and_tree`、`verify_shaderpacks`、`verify_workspace_upgrade` | 在线检索与依赖校验、冲突图谱、版本派生谱系与差异、健康度、光影包与工作台集成 |
| **AI 与启动器** | `verify_models`、`verify_personal_ai`、`verify_launch`、`verify_logs`、`verify_chain` | 两级模型配置与加密、无 Key 路径、游戏安装/启动、日志规则/两轮 AI 诊断与全链路联动 |
| **浏览器脚本** | `atlas/tools/browser/*.cjs` | Playwright 界面布局、缓存策略（`ui-cache.cjs`）及小程序静态检查（`node atlas/tools/browser/mini.cjs`） |

### 用户故事与需求追溯

需求和验收位于同一份清单 [`docs/user-stories/stories.json`](docs/user-stories/stories.json)，同时通过 `GET /api/stories` 对外提供：

```bash
python -m atlas.tools.verify_stories --list                 # 只看清单
python -m atlas.tools.verify_stories --only US-004 US-012   # 只跑指定故事
python -m atlas.tools.verify_stories --strict               # 把"没有验收条件的故事"判为失败
```

运行结果自动写入 `docs/user-stories/last-report.json`（已被 `.gitignore` 忽略），可直接作为测试报告与汇报材料。

### 使用范围与已知边界
- **关于启动游戏**：版本固定为 Minecraft Java 1.20.1 + Fabric 0.19.4，与资源库的版本钉死保持一致。游戏本体与 Mojang Java 运行时由「启动游戏」页一键安装到 `%LOCALAPPDATA%\BlockAtlas\mvp`（可用 `ATLAS_MVP_ROOT` 覆盖），首次约 500 MB。仅允许本机回环地址启动；同一时间只允许一个游戏进程与一个安装任务。仅支持离线启动，不接入正版账号登录。
- **关于 `.mrpack` 导出**：导出的 `.mrpack` 包含 `modrinth.index.json` 元数据、文件校验哈希与官方 CDN 下载链接，不包含 Mod 或光影本体；在支持 Modrinth 格式的启动器（Modrinth App、Prism Launcher、HMCL、PCL2 等）首次导入安装时需联网，建议使用独立的 Minecraft Java 1.20.1 + Java 17 实例。
- **关于兼容性校验**：导入与工作台依赖检查基于 Modrinth 固定版本声明的必需前置与冲突字段，生成整合包不等于已完成进游戏实机启动测试；暂不支持 CurseForge 抓取。
- **关于演示素材**：示例帖《真实 1.20.1 模组实机演示》采用未经剪辑的 Minecraft 1.20.1 + JEI 实机录屏，支持点击播放器「自动识别」现场抽帧分析并 5 秒定格框选；《林场日志》短片为原创像素动画示意；画面找玩法返回的是资源库候选 Mod 与推理依据。
- **关于单机与联机定位**：默认运行于本机回环地址（`127.0.0.1`），适合个人与本地演示；如需公网多人部署，建议配合反向代理（Nginx + HTTPS）并在公网屏蔽 `/admin` 与 `/api/admin/*` 路由，仅通过 SSH 隧道或内网访问管理后台。

### 素材归属与致谢
- 内置资源图标与示例场景图来源于 Modrinth 公开项目图库：[Sodium](https://modrinth.com/mod/sodium)、[Just Enough Items (JEI)](https://modrinth.com/mod/jei)、[FallingTree](https://modrinth.com/mod/fallingtree)、[AppleSkin](https://modrinth.com/mod/appleskin)、[Fabric API](https://modrinth.com/mod/fabric-api) 及 [Iris](https://modrinth.com/mod/iris)。公开再分发前请核对各上游项目授权条款。
- 内置真实 1.20.1 模组实机录像素材 `mc-demo/assets/minecraft-showcase.webm` 来源于 [mezz/JustEnoughItems Issue #4543](https://github.com/mezz/JustEnoughItems/issues/4543) 公开上传的未经剪辑 Minecraft Forge 1.20.1 JEI 实机录屏（保留原始编码，仅作技术研究与社区演示展示）。
- Windows 桌面壳使用的 Microsoft Edge WebView2 SDK 许可详见 [`atlas/desktop/LICENSE.txt`](atlas/desktop/LICENSE.txt)。
