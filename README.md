# 方块工坊 · Block Atlas

在玩家广场看到感兴趣的玩法？点开右下角的书本，框选视频里的画面，问[工坊助手](docs/assistant.md)「这个物品栏是哪个 Mod？我的整合包能用吗？」助手可以搜索候选、核对依赖，并列出草稿中要改动的组件。确认后，再到工作台导出 `.mrpack` 或同步到本机游戏。

当前支持 **Minecraft Java 1.20.1 · Fabric Loader 0.19.4**。

[快速开始](#快速开始) · [演示账号](#演示账号) · [体验路线](#体验路线) · [文档目录](docs/README.md) · [架构与设计模式](docs/ARCHITECTURE.md) · [开发与验收](docs/DEVELOPMENT.md)

![玩家广场](docs/screenshots/feed.png)

如果你负责维护代码，先看[目录迁移指南](docs/PROJECT_LAYOUT.md)与[模块分工与请求流程](docs/ARCHITECTURE.md)，再按[开发与验收](docs/DEVELOPMENT.md)运行针对性测试。[本轮验证](docs/PROJECT_LAYOUT.md#本轮验证)记录了目录迁移、接口对照和实机验证范围。

## 快速开始

### 从源码运行

在仓库根目录运行。请使用 Python 3.11 或更高版本，项目已在 Python 3.11 和 3.13 环境验证。启动社区和浏览资源不需要安装 Minecraft、配置 AI 密钥或构建前端。

**Windows 快速启动**　在仓库根目录双击 [start.cmd](start.cmd)。脚本会检查虚拟环境和依赖，首次启动单机版时准备演示数据，并自动安装原版 Wiki 的向量检索依赖。保持终端开启，用浏览器打开 [玩家端](http://127.0.0.1:18182/)。如果默认端口已占用，见[更换端口](docs/PROJECT_LAYOUT.md#更换端口)。

也可以在 PowerShell 里按以下步骤启动单机版。部署到两台电脑时，请按[社区服务和本机网关](docs/SERVICES.md)分别启动。

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m scripts.seed
.\.venv\Scripts\python.exe -m uvicorn atlas.server:app --host 127.0.0.1 --port 18182
```

<details>
<summary>macOS 和 Linux 命令</summary>

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m scripts.seed
.venv/bin/python -m uvicorn atlas.server:app --host 127.0.0.1 --port 18182
```

</details>

| 打开页面 | 可以做什么 |
| --- | --- |
| [玩家端](http://127.0.0.1:18182/) | 浏览动态、聊天、搜索资源、制作整合包和管理游戏 |
| [管理台](http://127.0.0.1:18182/admin) | 查看[运行监控、后台任务、API 与 AI 用量](docs/SERVICES.md#管理监控与举报)，审核举报、管理用户和社区默认模型 |
| [取包页](http://127.0.0.1:18182/pickup) | 输入取包码或下载链接获取整合包 |
| [接口文档](http://127.0.0.1:18182/docs) | 查看当前服务的请求和响应结构 |

`scripts.seed` 仅在用户表为空时写入演示数据。已有数据保存在 `atlas/data/`，换版本前请先备份。修改 HTML、JS 或 CSS 后要重启服务，前端资源地址会随内容更新。

### 其他客户端

- **Windows 桌面版**　从 [Releases](https://github.com/cAurorax/BlockAtlas/releases/latest) 获取已发布的压缩包，完整解压后运行 `方块工坊.exe`。桌面服务默认使用 `127.0.0.1:18283`。发行包可能与当前源码有版本差异。两种桌面入口的区别见[Windows 桌面端](docs/DESKTOP.md)。
- **微信小程序**　在微信开发者工具中导入 [miniprogram](miniprogram/)。[app.js](miniprogram/app.js) 默认连接电脑本机的 `18182` 端口。真机调试需要手机可达的服务地址。功能范围见[小程序说明](docs/MINIPROGRAM.md)。

## 演示账号

以下账号仅供本地演示。默认服务监听本机回环地址，请勿将带有这些账号的实例公开到互联网。

| 入口 | 昵称 | 用户名 | 初始密码 |
| --- | --- | --- | --- |
| 玩家端 | 北岸松林 | `alice` | `Alice123!` |
| 玩家端 | 林地巡游者 | `bob` | `Bob12345!` |
| 玩家端 | 红石档案员 | `carol` | `Carol123!` |
| 管理台 | 工坊管理员 | `admin` | `Admin123!` |

## 体验路线

1. 用 `alice` 登录，在广场播放《林场日志｜一斧伐倒整棵树》。查看帖子关联的版本，点「添加到方案」。当前草稿会保留。
2. 打开资源库，搜索 Sodium，试试收藏、预览和加入草稿。Mod 与光影包都可以在列表底部输入页码，按回车或点「跳转」。从详情返回时恢复原页。
3. 在工作台检查模组、光影、缺失依赖和雷达图。把可以运行的组合提交到项目，再创建分支试验另一套玩法。参见[项目与版本树](docs/PACK_PROJECTS.md)。
4. 在工作台点击「导出整合包」获取取包码。收到取包码或下载链接后，打开 **工作台 → 取包 → 添加到方案**，按回车也能保存。只有主动加载方案才会切换草稿。也可以直接下载 `.mrpack`，未登录时可用[取包页](http://127.0.0.1:18182/pickup)。导出包包含索引、校验值和下载地址，首次安装仍需联网下载资源。
5. 要实机游玩，先在启动页选择安装目录并安装游戏。**目录同步会移出与草稿不匹配的 Mod 和光影包**，确认差异后再执行。详见[同步范围和备份恢复](docs/GAME_LAUNCH.md#目录同步)。
6. 在他人的动态卡片或详情页点击**举报**，再用 `admin` 登录管理台，打开**举报工单**处理。

| 资源库 | 工作台 |
| --- | --- |
| ![资源卡片和分类](docs/screenshots/library.png) | ![工作台和组件清单](docs/screenshots/bench.png) |
| **工坊助手** | **运营后台** |
| ![选取资源并查看工具记录](docs/screenshots/ai-workshop.png) | ![运营概览](docs/screenshots/admin-dashboard.png) |

## 工坊助手

点击书本打开助手。也可以在玩家端任意页面拖选文字，右键点「引用」，再输入问题。想问整条动态时，打开助手的「选取」并点带细框的动态标题。还可以引用当前 Mod、裁剪视频帧、附加启动日志或预览草稿变更。

玩家在「书本 → 模型设置」配置一个聊天模型，管理员可设置社区默认模型。模型能接收图片时，勾选图片和视频截帧支持。详见 [OpenCode Go 接入和高级设置](docs/assistant.md#模型配置)。使用本机 OpenCode Go 进行[临时复测](docs/assistant.md#在本机复测)会消耗当前账号额度。请勿把密钥放进源码、截图或提交记录。

仓库内置 [Java 1.20.1 Wiki 资料和编码模型](wiki-assets/README.md)。手动启动可按[部署说明](docs/WIKI.md)安装向量依赖，未安装时仍能查关键词和配方。另可启用[游戏内助手](game-assistant/README.md)。游戏内助手通过本机服务连接同一账号，仅建议在可信 Mod 环境中开启。

## 开发与验收

- [后端部署与接口](docs/SERVICES.md)说明如何独立运行社区与本机服务，以及如何验证它们的交互。
- [代码结构与设计模式](docs/ARCHITECTURE.md)说明客户端、服务、数据库与游戏目录的关系，并按功能列出实现入口。
- [开发与验收](docs/DEVELOPMENT.md)提供依赖安装、无头 Edge、分模块验证、文档规范及合并前检查步骤。
- [用户故事](docs/user-stories/README.md)维护课程验收条件。[界面验收](docs/vanilla-ui.md)区分真实操作、固定响应和模拟触摸。

## 支持范围与素材

依赖检查以固定版本的 Modrinth 元数据为准。通过检查的整合包仍需在目标环境实机验证。游戏目录操作由服务所在的电脑执行。当前资源库支持 Modrinth，内置资源的版本和依赖见[版本清单](mc-demo/catalog.js)，图标和介绍见[展示信息](atlas/resources/sources.json)。

- 物品与方块来自本地提供的 Minecraft Java Edition 1.21.1 资源，详见[贴图来源](frontend/vanilla/README.md)和[登录标题署名](frontend/images/login-titles/CREDITS.md)。
- 内置资源图标与示例场景图来源于 Modrinth 公开项目图库：[Sodium](https://modrinth.com/mod/sodium)、[Just Enough Items (JEI)](https://modrinth.com/mod/jei)、[FallingTree](https://modrinth.com/mod/fallingtree)、[AppleSkin](https://modrinth.com/mod/appleskin)、[Fabric API](https://modrinth.com/mod/fabric-api) 及 [Iris](https://modrinth.com/mod/iris)。公开再分发前请核对各上游项目授权条款。
- 内置真实 1.20.1 模组实机录像素材 `mc-demo/assets/minecraft-showcase.webm` 来源于 [mezz/JustEnoughItems Issue #4543](https://github.com/mezz/JustEnoughItems/issues/4543) 公开上传的未经剪辑 Minecraft Forge 1.20.1 JEI 实机录屏（保留原始编码，仅作技术研究与社区演示展示）。
- Windows 桌面壳使用的 Microsoft Edge WebView2 SDK 许可详见 [`desktop/LICENSE.txt`](desktop/LICENSE.txt)。
