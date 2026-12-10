# 方块工坊 · Block Atlas 文档中心

本目录集中存放项目的架构设计、功能专题说明、界面实机截图以及可执行的用户故事验收清单。

| 文档 / 目录 | 说明 | 适用对象 |
| --- | --- | --- |
| [`DESIGN.md`](DESIGN.md) | 界面视觉与空间交互设计规范（Obsidian & Emerald Voxel Craft、3D 体素元素与可访问性约束） | 前端 / UI 开发 |
| [`GAME_LAUNCH.md`](GAME_LAUNCH.md) | 「启动游戏」模块详细说明（Minecraft 1.20.1 + Fabric 安装、Java 探测、内存规划、自定义 JVM 参数与 AI 日志诊断） | 后端 / 启动器维护 |
| [`SHADER_RESOURCES.md`](SHADER_RESOURCES.md) | 光影资源与整合包工作台实现说明（Modrinth 光影检索、Iris 依赖校验、`.mrpack` 导出与游戏目录安装） | 后端 / 资源库维护 |
| [`user-stories/README.md`](user-stories/README.md) | 需求单一事实来源说明与 `verify_stories` / `verify_all` 使用指南 | 全组开发 / 测试与验收 |
| [`user-stories/stories.json`](user-stories/stories.json) | 16 条用户故事与 78 条自动化验收条件清单（同时供 `GET /api/stories` 读取） | 产品 / 测试 / 汇报 |
| `screenshots/` | Web 玩家端、管理后台与窄屏响应式布局的实机界面截图 | 文档展示 |
