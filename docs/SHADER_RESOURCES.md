# 光影资源与工作台

本文记录本次光影、资源库和游戏安装相关实现，适用于 Minecraft Java 1.20.1 / Fabric。

## 用户流程

1. 在「资源库 → 光影包」搜索、按标签筛选或收藏 Modrinth 项目；Mod 和光影的收藏均在「我的收藏」中查看。在线结果支持分页。
2. 点击「加入草稿」。服务端选择声明支持 1.20.1 / Iris 的正式版，保存项目、版本、文件地址和哈希，并检查 Iris 与必需 Mod。光影不会在此时下载到本地光影库。
3. 在整合包工作台的组件清单中查看或移除光影。点击「安装到游戏」依次同步草稿中的 Mod 和光影到游戏目录；光影安装后仍需在游戏设置中选择启用。
4. 导出 `.mrpack` 时，光影写入 `modrinth.index.json`，路径为 `shaderpacks/`，记录 Modrinth CDN 地址、文件大小和哈希，不将光影 ZIP 打包。安装方需要联网。
5. 启动页的「已安装内容」列出两个目录中的文件，提供打开目录按钮；失败时可分析该次启动日志。

## 代码位置

| 路径 | 职责 |
| --- | --- |
| `atlas/shaders.py` | Modrinth 光影查询、版本和文件元数据解析、账号收藏；兼容旧版本地库接口 |
| `atlas/shaderpacks.py` | 光影草稿、Iris 前置、光影文件校验和游戏目录安装 |
| `atlas/web/js/shader-library.js`、`atlas/web/css/shader-library.css` | 光影资源卡片、标签筛选和相关样式 |
| `atlas/web/js/app.js` | 资源库分类、收藏及工作台组件清单与安装入口 |
| `atlas/providers.py`、`atlas/server.py` | Mod 搜索分页，以及草稿和导出入口 |
| `atlas/pack_presets.py` | 草稿方案和 `.mrpack` 导入中的光影信息 |
| `atlas/launch/mods_sync.py`、`atlas/web/js/launch.js` | Mod 同步、已安装内容展示与目录入口 |
| `atlas/launch/process.py`、`routes.py`、`log_analysis.py` | 失败日志记录与诊断来源 |
| `atlas/tools/verify_shaderpacks.py` | 光影草稿、依赖、导入导出和安装的隔离验证 |

## 数据与边界

- 草稿以 `shaders` 保存所选版本键，以 `shader_pins` 保存文件元数据；方案保存/恢复及 `.mrpack` 导出使用这些快照。
- 默认 Sodium 0.5.13 对应 Iris 1.7.6；这是针对当前固定环境检查过的组合，不代表其他 Iris、Sodium 或 Mod 组合已通过运行验证。已锁定的不兼容 Iris 需要先解锁。
- 安装 Mod 时，识别出与草稿中 Iris 或 Sodium 重复的旧文件会移到 `mods/.blockatlas-disabled`；其他草稿外文件保留，可能仍需玩家排查冲突。
- 光影文件的下载与安装使用 Modrinth 文件大小及哈希校验。导入的光影需要能够匹配本地旧版库，或解析受支持的 Modrinth 文件链接；无法识别的条目会列入跳过结果。
- 启动器按次生成独立日志。诊断结果展示日志文件名和内容标识；失败副本用于快速定位，不能代替原始日志。模型诊断结果仅供排查，不能保证与实机结果一致。
- 社区帖子发布的整包版本目前仍以 Mod 快照为主，不应视作已经完整支持分享光影快照；本次光影支持的分享路径是 `.mrpack` 导出。
- 旧版光影本地库的数据表与接口暂为兼容保留，当前界面不提供光影箱，也不会主动删除历史文件。

## 验证

```bash
python -m atlas.tools.verify_shaderpacks
python -m atlas.tools.verify_workspace_upgrade
python -m atlas.tools.verify_online_search
python -m atlas.tools.verify_launch
python -m atlas.tools.verify_logs
```

隔离测试使用模拟对象覆盖部分网络与游戏进程。真实光影效果仍需要 Minecraft、Iris 和显卡环境下的人工验证。
