# 光影资源与工作台

[文档索引](README.md) · [整合包项目](PACK_PROJECTS.md) · [启动游戏](GAME_LAUNCH.md)

适用于 Minecraft Java 1.20.1 与 Fabric。草稿最多选择 40 个光影包。

## 用户流程

1. 在「资源库 → 光影包」搜索、按标签筛选或收藏 Modrinth 项目。Mod 和光影的收藏均在「我的收藏」中查看。在线结果支持分页。
2. 点击「加入草稿」。服务端选择声明支持 1.20.1 / Iris 的正式版，保存项目、版本、文件地址和哈希，并检查 Iris 与必需 Mod。光影不会在此时下载到本地光影库。
3. 在「资源库 → 我的草稿」或工作台查看和移除光影。草稿与工作台共用一份清单，计数包含自动补齐的依赖。在工作台点击「[目录同步](GAME_LAUNCH.md#目录同步)」将 Mod 和光影写入游戏目录。**确认前同时核对两类移出清单，光影草稿为空时也可能移出已有光影。** 同步后仍需在游戏设置中启用光影。
4. 导出 `.mrpack` 时，光影写入 `modrinth.index.json`，路径为 `shaderpacks/`，记录 Modrinth CDN 地址、文件大小和哈希，不将光影 ZIP 打包。安装方需要联网。
5. 启动页的「已安装内容」列出两个目录中的文件，提供打开目录按钮。失败时可分析该次启动日志。

## Mod 预览与收藏

打开 Mod 详情可查看 Modrinth 的项目介绍。没有本地演示素材时，优先展示作者上传的图库。仅提供预览版、或没有适配 1.20.1 / Fabric 正式版的项目仍可收藏，在「我的收藏」中可以再次查看或取消收藏。收藏只记录项目资料，不会改动草稿。等项目发布兼容的正式版后，再从详情页加入草稿。

## 资源库缓存

在「账号设置 → 资源缓存」查看各类占用、内存和磁盘命中次数，或调整容量。运行工坊的电脑和管理员可修改上限或清空缓存。默认 300 MB，允许 1–4096 MB，缩小上限会立即按最近最少使用（LRU）顺序淘汰内容。容量按缓存内容的字节数计算，SQLite 表和索引另有少量开销。

同一工坊服务共享公开的 Modrinth 数据。磁盘文件 `resource-cache.sqlite3` 位于服务数据目录，内存最多保留其中最近使用的 16 MB、512 项。浏览器只加载当前图库图片，列表和正文图片按需加载。随软件提供的贴图直接从安装目录读取，不重复计入缓存。清理不删除用户资料、收藏、草稿、版本记录、下载文件或已安装的游戏。

| 内容 | 有效期 | 到期后 |
| --- | --- | --- |
| Mod 和光影图标 | 24 小时 | 先显示缓存，后台更新 |
| Modrinth 预览图 | 12 小时 | 先显示缓存，后台更新 |
| 项目介绍 | 30 分钟 | 先显示缓存，后台更新 |
| 搜索结果 | 2 分钟 | 以关键词、分类、排序和分页区分，后台更新 |
| Fabric 文件清单 | 30 天 | 按文件 SHA-512 区分，清单不全时在同步前复核 |
| 版本列表和依赖 | 60 秒 | 重新查询，不用过期数据判断能否加入草稿 |

后台更新成功后供下一次查看使用，当前页面的滚动位置、图片和选中文字保持不变。网络失败会保留已有的介绍和图片。已选版本信息仍属于草稿和方案，下载前另行[联网核验](install-verification.md)。

### 无头 Edge 实测

在隔离目录下用 Edge 159 搜索 Skyrimcraft 并打开 Modrinth 项目。下表是单次本机测量，冷启动速度受网络影响。后两列分别进行独立计时，都从点击资源卡片开始。

| 本机状态 | 搜索至图标显示 | 点击至正文和版本显示 | 点击至高清预览显示 |
| --- | ---: | ---: | ---: |
| 初次访问 | 3217 ms | 2378 ms | 5660 ms |
| 新页面重复访问 | 93 ms | 97 ms | 110 ms |
| 另一次初次访问 | 2948 ms | 2219 ms | 5333 ms |
| 重启服务和浏览器，禁用上游请求 | 128 ms | 111 ms | 150 ms |

重复访问增加 6 次内存命中，未增加未命中次数。重启后在版本有效期内复测，7 次磁盘命中，0 次未命中。可运行 `python -m tests.integration.resources.verify_resource_cache` 使用固定延迟的模拟数据验证缓存命中、后台刷新、清理与 LRU，测试不会操作真实游戏目录。

## 本地元数据与版本冲突

Mod 本地库保存项目介绍、依赖、版本、下载链接和哈希。加入草稿时不会把 JAR 存进库中。光影包的「加入草稿」同样只保存元数据。旧版独立光影下载接口仍可保存 ZIP 文件。

本地记录满足依赖时直接复用。缺失或版本不符时，从 Modrinth 解析适配 1.20.1 / Fabric 的正式版。校验整份草稿的版本约束后，用网络结果更新库中记录和当前未锁定的依赖。用户手动锁定的版本不会自动替换，互相矛盾的依赖会提示调整。更新不改写其他玩家的草稿、已有方案或已发布的版本。

版本声明及冲突信息来自[统一依赖解析器](dependency-resolution.md)。如果需要替换已有组件，网页先列出版本差异。可在工作台的「依赖与冲突」查看和确认修复方案。

![从 Modrinth 搜索 Iris 并加入草稿后的版本组合](screenshots/iris.png)

## 工作台对话与冲突图

打开[工坊助手](assistant.md#润色动态与调整整合包)，可以输入 `加入光影包 BSL Shaders`、`移除光影包 BSL Shaders`，也可以输入 `加入光影 Complementary Shaders - Reimagined，锁定性能优化`。对话需要[启用聊天模型](assistant.md#模型配置)，未连接时可在资源库和工作台手动操作。添加光影时需打开「联网」。关闭后仍可要求移除已选光影，模型仍会收到请求。

建议使用完整名称、项目 ID 或项目 slug。加入时检查 Iris 前置，移除光影时保留已加入的 Iris。若一组操作中有名称不明确、锁定或依赖冲突，整组不写入草稿。核对预览并点「确认修改」后才写入。需要恢复时，草稿未变的情况下可在 30 分钟内点「撤销这次修改」。

打开 **工作台 → 草稿组件 → 依赖与冲突**，默认只显示当前草稿的 Mod。点击「全部资源」可预览未加入的 Mod 和潜在冲突。在 Mod 详情页点击「依赖与冲突」，可单独对比该资源与当前草稿。图内操作会同步更新打开图谱的页面。如果从另一窗口编辑草稿，点击图内「刷新」即可重新加载。

## 代码位置

| 路径 | 职责 |
| --- | --- |
| `atlas/resources/shaders.py` | Modrinth 光影查询、版本和文件元数据解析、账号收藏。兼容旧版本地库接口 |
| [AI 光影筛选](../atlas/ai/recommendations/shaders.py)、[推荐卡片与版本复核](../atlas/workbench/recommendations.py) | 搜索、筛选及确认前复核。卡片标识与项目地址的区别见[维护手册](ASSISTANT_TOOLS.md#光影的两个标识) |
| `atlas/packs/shaderpacks.py` | 光影草稿、选取与移除、Iris 前置 |
| `frontend/js/resources/shader-library.js`、`frontend/css/resources/shader-library.css` | 光影资源卡片、标签筛选和相关样式 |
| [资源库](../frontend/js/resources/library-view.js) 和 [工作台](../frontend/js/packs/bench-view.js) | 资源分类与收藏、工作台组件清单及目录同步入口 |
| [资源提供方](../atlas/resources/providers.py)、[资源接口](../atlas/resources/library_routes.py)、[工作台操作](../atlas/workbench/actions.py) 和 [导出接口](../atlas/packs/bundle_routes.py) | Mod 搜索分页、草稿修改与导出 |
| `atlas/packs/presets.py` | 草稿方案和 `.mrpack` 导入中的光影信息 |
| `atlas/launch/mods_sync.py`、`frontend/js/launch/launch.js` | Mod 和光影文件的校验与同步、已安装内容展示与目录入口 |
| [进程记录](../atlas/launch/process.py)、[日志路由](../atlas/launch/log_routes.py)、[冲突判定](../atlas/launch/log_rules.py) | 失败日志记录与诊断来源 |
| `tests/integration/resources/verify_shaderpacks.py` | 光影草稿、依赖、导入导出和安装的隔离验证 |

## 数据与边界

- 草稿以 `shaders` 保存所选版本键，以 `shader_pins` 保存文件元数据。方案保存/恢复及 `.mrpack` 导出使用这些快照。
- 默认 Sodium 0.5.13 对应 Iris 1.7.6。这是针对当前固定环境检查过的组合，不代表其他 Iris、Sodium 或 Mod 组合已通过运行验证。已锁定的不兼容 Iris 需要先解锁。
- 目录同步会把替换或移出的文件放到 `.minecraft/.blockatlas-backups/`。详见[同步范围及恢复方法](GAME_LAUNCH.md#目录同步)。
- 光影文件的下载与安装使用 Modrinth 文件大小及哈希校验。导入的光影需要能够匹配本地旧版库，或解析受支持的 Modrinth 文件链接。无法识别的条目会列入跳过结果。
- 若启用光影后崩溃，先核对实际同步的 Iris 和 Sodium 版本，再检查[启动日志](GAME_LAUNCH.md#启动失败处理)。
- 广场发布的整包版本可包含光影快照。`atlas/social/postpacks.py` 在读取缺少快照的旧版本时返回空光影清单。分享前检查文件下载地址，接收方无法使用发布者的本地路径。
- 旧版光影本地库的数据表与接口暂为兼容保留，当前界面不提供光影箱，也不会主动删除历史文件。

## 验证

在仓库根目录运行。

```powershell
.\.venv\Scripts\python.exe -m tests.integration.resources.verify_shaderpacks
.\.venv\Scripts\python.exe -m tests.integration.resources.verify_shader_chat
.\.venv\Scripts\python.exe -m tests.integration.packs.verify_conflicts
.\.venv\Scripts\python.exe -m tests.integration.packs.verify_workspace_upgrade
.\.venv\Scripts\python.exe -m tests.integration.resources.verify_online_search
.\.venv\Scripts\python.exe -m tests.integration.launch.verify_directory_sync
```

隔离测试使用模拟对象覆盖部分网络与游戏进程。真实光影效果仍需要 Minecraft、Iris 和显卡环境下的人工验证。


人工检查时，加入一个光影包并保存方案，核对草稿含 Iris 和光影。导出后检查索引中的 `shaderpacks/` 文件条目。使用独立的测试目录同步，在游戏里选择该光影并进入世界。最后从草稿移除光影，核对 Iris 仍在、同步预览列出待移出的光影文件。
