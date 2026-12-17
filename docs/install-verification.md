# 安装前版本核验

启动器只在目录同步需要从 Modrinth 下载文件时请求版本信息。预览、仅清理多余文件、哈希匹配的现有文件和本地光影复制不发请求。游戏本体、Java 和 Fabric 的安装流程保持原样。

按草稿实际选定的版本 ID 去重，每批最多 50 个，串行请求 Modrinth API v2 的 GET /versions，绕过资源库缓存。核对项目、正式版、Minecraft 1.20.1、Fabric 或 Iris，以及下载地址、文件名、已知大小和已有哈希。下载的 Mod 还会按线上必需依赖及冲突声明核对整个已选 Mod 集合，包括本地已同步的依赖。版本范围由[统一依赖解析器](dependency-resolution.md)从 Fabric 清单读取。

网络失败、版本缺失、依赖冲突或文件变化时，任务在下载和目录变更前终止。网络恢复后可重试，版本变化需在草稿中重新选择。不会自动改写锁定版本。下载后校验实际字节，并组合临时文件和保留文件，检查每个 JAR 的完整清单和内嵌组件。若发现冲突，临时文件会被丢弃，原目录保持不变。通过后沿用原有目录备份和回滚机制。

## 隔离验证

在仓库根目录执行以下命令。测试在临时目录中工作，版本接口和归档下载使用模拟响应。

~~~powershell
.venv\Scripts\python.exe -m tests.integration.launch.verify_install_metadata
.venv\Scripts\python.exe -m tests.integration.packs.verify_workspace_upgrade
.venv\Scripts\python.exe -m tests.integration.launch.verify_directory_sync
~~~

第一项覆盖联网失败、返回缺项、依赖版本不符、冲突、光影哈希变化、批量查询、无变更跳过和旧文件保留。后两项隔离联网核验，分别验证原有工作区逻辑与浏览器目录同步事务。
