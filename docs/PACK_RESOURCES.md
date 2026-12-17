# 资源与整合包维护

[文档目录](README.md) · [架构与模块](ARCHITECTURE.md) · [开发与验收](DEVELOPMENT.md)

## 按数据用途选择入口

| 用途 | 入口 | 生命周期 |
| --- | --- | --- |
| Modrinth 公开响应 | `atlas.resources.cache.ResourceCache` | 本机可清理。版本列表过期后必须重取，其他类别允许先返回旧值并后台刷新。 |
| Mod 元数据和版本 | `atlas.packs.catalog.allmods / save_entries` | 业务库的共享目录。调用方控制事务，用户的 `pins` 覆盖目录版本。 |
| 用户当前选择 | `atlas.packs.service.load_draft / save_draft` | 草稿、锁、标签、版本和历史。保存时清理基础组件，未选中的 pin 不写入条目。 |
| 方案与项目 | `atlas.packs.presets`、`atlas.packs.projects` | 方案保存快照，项目维护版本与分支。合并使用 `atlas.packs.merge` 离线计算。 |

`atlas.resources.providers.CatalogService` 保留服务接口，负责组织外部解析和目录访问。清理公开响应缓存不应删除资源目录、预设或下载文件。写入目录请使用同一连接上的 `save_entries`，避免直接更新 resources。一次调用中同一 slug 以最后一项为准。只有最终版本 ID 改变，才把写入前的元数据补到尚未固定版本的草稿条目和预设，已有 pin 保持不变。不同调用之间不会合并批次。

## 新增写入功能

1. 纯本地编辑在读取前调用 `begin_edit`。涉及外部解析时，先保存原始草稿快照，释放读事务后联网，最后调用 `begin_edit(c, uid, original)`。并发修改返回 409。
2. 在副本上准备选择。快速加入和 mrpack 导入共用 `atlas.packs.rules.prepare_selection`，按声明顺序补全依赖，再验证版本和冲突。该函数会原地修改列表。Fabric API 由启动器提供，兼容性按内置版本检查。
3. 体检允许跳过尚未收录的依赖。光影加入只扩展 Iris 依赖链。预设加载保留快照内容。不要把严格加入规则应用到所有读取或还原操作。
4. 在同一事务中保存目录变化、历史和草稿，相关项目指针也由调用方一起提交。若操作替换了当前版本，撤销快照需保留旧 pin。目录写入和草稿存储函数均不自行提交。

## 隔离回归

在项目根目录执行以下命令。新增的 pack_resources 使用内存数据库覆盖批内重复、显式 pin、回滚和严格加入规则。

```powershell
.\.venv\Scripts\python.exe -B -m tests.verify_all --only pack_resources pack_domain pack_merge pack_health pack_projects packdiff fabric_api shaderpacks conflicts
```
