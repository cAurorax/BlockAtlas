# Windows 桌面入口

[文档目录](README.md) · [架构与模块](ARCHITECTURE.md) · [开发与验收](DEVELOPMENT.md)

| 入口 | 默认地址 | 如何选模式 |
| --- | --- | --- |
| [源码播放器](../desktop/Player.cs) | http://127.0.0.1:18182/ | 优先复用已有页面。自行启动时继承 atlas.server 的 ATLAS_MODE，默认 standalone |
| [发行服务入口](../desktop/service_entry.py) | http://127.0.0.1:18283/ | ATLAS_CLOUD_URL 非空白时选 local，否则选 standalone，覆盖外部 ATLAS_MODE |

两个入口独立。Player.cs 没有调用 service_entry.py。仓库中的源码播放器不能用来推断已发布 EXE 的内部实现。

## 源码播放器

Windows 构建需要 WinForms、System.Drawing、WebView2 Core 与 WinForms 程序集，SDK 版本记录在 [sdk-version.txt](../desktop/sdk-version.txt)。运行需要匹配架构的 WebView2Loader 和 WebView2 Runtime。播放器先在 EXE 所在目录的上一级检查 `atlas/server.py`，找不到时再向上一级定位仓库，读取 frontend/vanilla/block/crafting_table_front.png 作为可选启动图标。

首页探测失败后，播放器使用仓库 .venv/Scripts/python.exe 和 [requirements.txt](../requirements.txt) 中的依赖。单机模式先运行 scripts.seed，再用 Uvicorn 启动 atlas.server:app。连接远端社区时同时设置 ATLAS_MODE=local 和 ATLAS_CLOUD_URL，跳过演示数据初始化。[双击启动脚本](../start.cmd)也只在单机模式初始化演示数据。关闭窗口不会停止服务。切换模式前先确认端口上是否已有旧进程，首页探测只检查 HTML 标记，不能识别模式。可通过 /api/system/capabilities 查看实际模式。

普通 WebView2 配置目录为 %LOCALAPPDATA%/BlockAtlas/Player。传入 --smoke-test 时使用 EXE 旁的 SmokeProfile，结果写入上级目录 evidence/desktop-smoke.txt。指定 ATLAS_DESKTOP_SMOKE_PORT（1 到 65535）只连接指定服务，无效值或服务不可用时失败。省略时仍可能启动默认服务并写入数据。烟测会创建隐藏窗口，检查登录框或侧栏。

## 发行服务

单机发行包需要把 `atlas/ai/tools/guide/guide.md` 与同目录的索引器一起打包。分离部署时由社区服务携带这份文件。可关闭「联网」提问「如何备份存档」，检查指南工具是否返回步骤。参见[指南维护](ASSISTANT_TOOLS.md#维护内部指南)。

每个新进程仅调用一次 bootstrap()。它在首次导入 atlas.server 前设置 ATLAS_DATA 为 %LOCALAPPDATA%/BlockAtlas/StudioRelease/data。单机首次启动会写入演示账号及帖子。local 模式由本地网关校验社区地址并按来源隔离设备数据库。GET /release/ready 返回 {"product":"BlockAtlasDesktop-v1"}，只表示本机应用能响应，无法证明远端可达。

发行服务直接调用 `atlas.core.demo_data.seed_demo`，不需要打包开发脚本和测试。检查打包内容时保留 `frontend/` 完整目录结构、`atlas/resources/sources.json` 和 `docs/user-stories/stories.json`。ui_assets 读取 index.html、admin.html、pickup.html，并生成 /ui/版本号/ 下的 JS 和 CSS 地址，其余静态资源仍通过 /static/ 访问。单机还需 mc-demo/catalog.js、mc-demo/assets/tree.mp4、frontend/images/jei-scene.jpg 和 sodium-scene.jpg。mc-demo/assets/minecraft-showcase.webm 存在时会追加演示帖子。以上只覆盖入口及示例数据，游戏、知识库等扩展功能需另行验证。

## 回归

在仓库根目录运行以下命令。

~~~powershell
.\.venv\Scripts\python.exe -B -m tests.verify_all --only verify_desktop
~~~

[测试](../tests/integration/clients/verify_desktop.py) 在两个独立子进程和临时目录中运行真实应用，替换 uvicorn.run，使用进程内 HTTP 客户端检查模式、数据位置、账号初始化、就绪响应和首页直接引用的资源。它不监听端口、不访问真实社区，不编译 C#，也不验证 WebView2 渲染、安装包、游戏或发布流程。

### 从源码验证播放器

在 Windows x64 上准备 WebView2 Runtime、.NET Framework 4 的 `csc.exe` 和已解压的官方 Microsoft.Web.WebView2 NuGet 包。SDK 版本必须与 [sdk-version.txt](../desktop/sdk-version.txt) 一致。下面的 `--sdk` 指向包含 `Microsoft.Web.WebView2.nuspec` 的包目录，按本机实际路径替换。

```powershell
.\.venv\Scripts\python.exe -B -m scripts.desktop_smoke --sdk 'C:\SDK\Microsoft.Web.WebView2'
```

[隐藏窗口测试](../scripts/desktop_smoke.py)使用系统 Framework64 编译器，必要时通过 `--compiler` 指定路径。它只从本地包选取 net462 程序集与 x64 加载器，在临时目录编译并启动播放器，连接随机回环端口的新应用。验证登录框或侧栏出现后关闭窗口，并回收独立的 WebView2 配置目录。成功输出保存在 `test-results/desktop-smoke.txt`，请同时核对本次命令退出码。该步骤需要 Windows 和完整 SDK，独立于默认的跨平台测试。
