# 世界存档与截图

[文档目录](README.md) · [架构与模块](ARCHITECTURE.md) · [开发与验收](DEVELOPMENT.md)

点击截图缩略图可打开与动态共用的[图片预览](PHOTO_PREVIEW.md)。用滚轮或加减按钮缩放，放大后拖动查看边角，双击放大或还原。上一张和下一张只在当前搜索结果中切换，每次切图都会重新居中。关闭预览会保留搜索词和勾选状态。

## 画廊与存档页面

[存档页面](../frontend/js/worlds/worlds.js)负责加载数据、切换分区、确认删除和发布截图。[画廊](../frontend/js/worlds/gallery.js)在页面内挂载一次，管理截图卡片、搜索结果和勾选状态。两者共用[大小和日期格式](../frontend/js/worlds/presentation.js)。[画廊样式](../frontend/css/worlds/gallery.css)固定卡片列宽，只剩一张时也保持原来的尺寸。

切换分区时保留两套列表节点。更改搜索词时重新生成当前结果并清除旧勾选，避免误删筛选范围外的截图。批量删除后只移除服务端确认删除的文件，失败项保留原勾选状态。

## 本地接口

从 `atlas/worlds/routes.py` 的 `install` 追踪本地 API。所有路由要求登录且实例已安装。社区服务无需挂载本地路由。

| 修改目标 | 模块及约束 |
| --- | --- |
| NBT 编解码 | `atlas/worlds/nbt.py` 只处理字节，限制压缩数据展开量、节点数和深度。 |
| 文件访问 | `atlas/worlds/files.py` 校验单段名称、链接、会话锁与 ZIP 成员。导入最多 5000 项，展开后最多 200 MiB。 |
| 世界与快照 | `atlas/worlds/archives.py` 在当前实例下查询快照。备份位于数据库同级的 `world_backups`，删除世界保留快照。 |
| 截图库 | `atlas/worlds/gallery.py` 识别图片实际格式，批量删除前核对大小和修改时间。 |
| 演示数据 | `atlas/worlds/demo.py` 生成带标记的示例世界和配图。 |

## 失败处理

恢复在启动锁内执行。先校验 SHA-256，在 saves 下临时展开并解析 level.dat，然后创建保护快照。旧目录移到临时清理范围之外，替换失败时尝试移回。若回滚也失败，保留 `.previous-*` 目录供人工恢复。导出文件由响应后台任务清理。

截图发布在锁内读取并校验，最多 50 MiB、2500 万像素。单体模式写入 uploads 和 media 表，数据库失败时清理文件。配置 `app.state.publish_screenshot` 后，释放锁再调用同步网关。网关收到按真实格式命名的临时副本和当前用户，必须在返回前完成读取。失败时清理副本并上抛异常，不写本地媒体表。

## 离线验证

在仓库根目录运行 `.\.venv\Scripts\python.exe -B -m tests.verify_all --only worlds world_boundaries`。前者覆盖 API 与存档全流程，后者模拟替换失败、截图被改写、网关断开和数据库不可用。使用临时实例与模拟网关。
