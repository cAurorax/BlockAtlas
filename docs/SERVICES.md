# 后端部署与接口

[文档目录](README.md) · [架构](ARCHITECTURE.md) · [游戏启动](GAME_LAUNCH.md)

## 选择运行方式

| 模式 | 入口 | 数据与操作 |
| --- | --- | --- |
| `standalone` | 默认，适合课程演示 | 同一进程提供社区和游戏功能，沿用原有启动命令 |
| `cloud` | 社区网页、小程序、桌面端上游 | 账号、社区、AI、资源、项目与方案。没有 Java、游戏目录、联机进程和世界存档路由 |
| `local` | 玩家电脑的回环地址 | 在本机管理游戏与截图，向固定的社区地址转发账号、工作台和 AI 等请求 |

在仓库根目录安装 [开发依赖](../requirements-dev.txt)，使用两个终端分别启动社区和本地服务。两个终端用不同数据目录。以下命令仅监听本机，适合验证服务拆分。

```powershell
.\.venv\Scripts\python.exe -m scripts.dev_server --mode cloud --port 18182 --data-root .\atlas\data\cloud
```

```powershell
.\.venv\Scripts\python.exe -m scripts.dev_server --mode local --port 18183 --cloud-url http://127.0.0.1:18182 --data-root .\atlas\data\local --game-root .\.mc-dev
```

开发脚本在未传 `--data-root` 且未设置 `ATLAS_DATA` 时沿用仓库根目录下的 `data/`，社区和本机模式分别使用其 `cloud/` 与 `local/` 子目录。根目录 `start.cmd` 和直接运行 `atlas.server:app` 的默认位置为 `atlas/data/`。为避免换启动方式后读到另一套测试数据，建议像上例一样明确指定目录。

在 [本机客户端](http://127.0.0.1:18183) 注册和登录。新建的社区数据库没有默认演示账号。直接访问 [社区网页](http://127.0.0.1:18182) 时，启动、联机和世界管理会提示使用本机客户端。两个服务分别提供 `/docs`。本地接口文档只展示本机处理的路由，转发接口见社区文档。

生产入口为 `atlas.server:app`。用 `ATLAS_MODE` 选择运行方式，`ATLAS_DATA` 指定当前服务的数据根目录，`ATLAS_MVP_ROOT` 指定本地实例注册使用的基础目录。桌面端启动时若配置了 `ATLAS_CLOUD_URL`，则使用本地网关。远程社区地址必须是 HTTPS 源地址，不带路径、账号或查询参数。只在回环地址允许 HTTP。模型服务密钥由社区进程管理，开发时的 OpenCode 账号只在显式启用时读取。

## HTTP 约定

- 服务能力由 `GET /api/system/capabilities` 返回，字段为 `api_version`、`mode`、`local_runtime` 和 `community`。客户端可据此决定是否显示本机工具。
- 响应头提供 `X-Atlas-API`、`X-Request-ID` 和 `Server-Timing`。计时截止到响应头就绪，流式响应的总耗时另计。慢请求日志只记路由模板、请求编号、状态码和耗时。
- 认证使用原有会话 Cookie 或 Bearer 令牌。本地服务每次通过社区验证身份，本机数据库只记录账号 ID 和用户名，不复制密码或会话表。各社区源地址有独立的数据子目录。
- 输入错误返回 422，未登录返回 401，无权操作返回 403，资源不存在返回 404。409 表示状态已经改变，重新获取最新状态后再操作。数据库忙时返回 503 和 `Retry-After`。错误信息沿用 `detail`。
- AI 流式响应使用 NDJSON，每行一个事件。响应开始后的错误通过 `error` 事件传递。非幂等操作不做透明重试，聊天重试使用同一请求编号。

### 接口按服务分工

| 模式 | 直接提供的能力 | 客户端如何使用 |
| --- | --- | --- |
| `standalone` | 社区、设备、资源缓存和单机整合包检查 | 浏览器直接访问当前端口 |
| `cloud` | 社区、资源、聊天、审核、监控和授权的 `GET /api/device/pack` | 浏览社区可直连，游戏和存档由本机服务提供 |
| `local` | 设备管理、启动、存档、联机、资源缓存和转发 | 浏览器打开本机地址。社区请求携带会话转发，未知的本机操作留在本机返回 404 |

`/openapi.json` 列出该进程直接登记的接口。网页、小程序和游戏客户端按 HTTP 方法、路径与 JSON 字段交互。自动生成的 schema 名可能包含 Python 模块路径，移动请求模型后需要重新生成依赖这些名字的客户端。示例见[本轮接口对比](VERIFICATION.md#接口兼容性)。

目录调整只改变源码导入和开发命令。客户端继续使用原有 HTTP 路径、请求字段和认证方式，静态资源地址以服务生成的页面为准。比较版本时，分别在两个工作区执行对应版本的导出命令，并按运行模式核对路径、方法、操作编号及请求和响应模型。

新增接口时，先选定业务所属进程，声明 Pydantic 请求模型和认证依赖。在[应用工厂](../atlas/application.py)对应阶段注册，确保本机转发仍然排在最后。[接口契约测试](../tests/integration/quality/verify_api_contract.py)逐个启动三种模式，检查公开路由是否重复、方法和路径是否出现在 OpenAPI、共享操作编号是否一致，并检查能力声明与导入边界。业务行为另由领域用例验证。

### 导出接口定义

在仓库根目录执行下面的命令。验证工具会在临时目录分别创建三种应用，检查全部通过后将接口定义写入指定目录。无需启动日常使用的服务。

```powershell
.\.venv\Scripts\python.exe -B -m tests.integration.quality.verify_api_contract --export test-results/openapi
```

输出为 `standalone.json`、`cloud.json`、`local.json`。同名文件会被覆盖。比较两个版本时，分别导出到不同目录，先看 `paths` 中的方法、路径和操作编号，再看 `components.schemas` 的必填项、字段类型和引用。模型重名时 FastAPI 可能把 Python 模块名放进组件名，移动模块后也要检查使用这些名字生成的客户端。

## 管理监控与举报

管理员从 [管理台](http://127.0.0.1:18182/admin#server) 顶栏进入监控。四个只读接口都要求管理员身份，普通玩家返回 403。拆分部署时由社区服务提供统计，本机网关不重复采集。

| 页面 | GET 路径 | 数据来源 |
| --- | --- | --- |
| 运行监控 | `/api/admin/operations/server` | 当前服务进程占整机的 CPU 比例、运行时间、线程和请求数，主机内存、数据盘、业务库可读性与资源缓存 |
| 后台任务 | `/api/admin/operations/tasks` | 当前 AI 流式回复与排队、运行中的缓存刷新。单机版还列出最多 30 条安装与同步记录，优先展示活动任务 |
| API 统计 | `/api/admin/operations/api?hours=24` | 按请求方法和路由模板汇总次数、平均耗时、4xx 和 5xx 次数。包含流式输出时间，排除监控接口和静态资源 |
| AI 用量 | `/api/admin/operations/usage?hours=24` | 按模型与用途汇总上游请求、失败或中断、耗时和 Token。一次对话可发起多次请求，未发往上游的本地操作不计入 |

运行和任务页在前台每 5 秒刷新，可关闭自动刷新。进程和任务快照只反映当前服务实例。缺少系统采样依赖或读不到指标时显示横线。社区服务看不到远程设备的游戏任务。

统计页支持 `hours=1`、`24`、`168`，依次按 5 分钟、1 小时、24 小时分组，默认近 24 小时。输入、输出、命中缓存分别统计已上报的数值。命中缓存不再加到输入上。若只有部分响应提供数据，页面附上报次数与总调用次数，完全缺失显示“未上报”。不据此估算费用。

[采集器](../atlas/admin/operations.py)从部署开始按分钟汇总，单独写入数据目录中的 `operations.sqlite3`，保留近 7 天。正常情况下每 30 秒、读取统计时和正常停服时写入，异常退出可能丢失未写入的一批。统计不保存用户标识、原始请求路径、查询参数、对话、密钥、游戏目录或错误原文。多进程共享统计库时，其他进程尚未写入的请求暂不可见。

玩家可在他人的动态、评论或楼中楼点**举报**，选择理由或填写说明，合计最多 250 字。每个对象单独显示**已举报**，重复提交不会覆盖待审记录。管理员从[举报工单](http://127.0.0.1:18182/admin#reports)核对内容，填写处理原因并人工结案。下架评论保留原帖和其他回复。处理规则见[审核约定](MODERATION.md#审核约定)。

## 数据归属与接口

### 工作台

`POST /api/pack/export` 生成有效期 24 小时的取包码。匿名访问 `GET /download/{code}` 可下载标准 `.mrpack`。登录后向 `POST /api/pack/pickup` 提交 JSON `{"code":"取包码"}`，可将导出时的组件、光影、版本、锁定状态和标签存为个人方案。服务只写方案和领取记录，保留当前草稿、撤销历史和分支。同名方案会追加序号，同一账号再次领取同一个码会返回原方案及 `already_saved: true`。删除或覆盖该方案后可重新领取。取包码过期不影响已保存的方案。

旧取包码缺少组件快照时，服务按下载清单逐一核对可用版本。无法完整匹配时返回 422，仍可在有效期内下载文件。无效或已过期的码返回 404。验证命令为 `python -m tests.verify_all --only pickup services ui --require-browser`。

[整合包服务](../atlas/packs/service.py)负责写入组件、锁定、版本与标签，调用者负责事务。短操作先获取写事务，含外部请求的操作先读取快照，在联网结束后开启写事务并校验草稿。项目提交与撤销记录保留 JSON 快照。组件顺序、锁定顺序、版本和标签分别存入 `pack_draft_items` 与 `pack_draft_tags`。

`GET /api/device/pack` 由本地服务向社区请求，返回所选 Mod 和光影的版本元数据，不包含聊天、历史和本机文件路径。同步前及文件落盘前都要核对草稿。社区断开时不得按空清单清理目录。

### AI 会话

当前和历史会话均使用 `ai_conversations`、`ai_messages`、`ai_tool_calls`、`ai_attachments`。普通回答和草稿修改可以同时完成。涉及整合包的预览和应用仍要检查版本。模型和工作台默认读取最近 10 轮。

`GET /api/pack/threads/{tid}/messages?limit=30` 返回 `thread_id`、`items` 和 `next_before`。每项含 `id`、`created_at` 与一轮 `message`。下一次传入 `before=next_before` 读取更早的记录，游标不包含在下一页。页内按消息 ID 升序排列，页长范围为 1 至 100。

在本地准备附件时，日志原文留在玩家电脑。发送时网关解析同一账号的本地引用，仅把脱敏摘要或选中行放入本次请求。读取 JVM 参数时只允许通过校验的参数。聊天历史保存可见引用标签与工具反馈。用户直接粘贴到聊天框的文字不经过日志附件脱敏。

### 游戏实例与任务

| 接口 | 说明 |
| --- | --- |
| `GET /api/launch/instances` | 返回当前实例 ID 和已注册实例 |
| `POST /api/launch/instances` | 提交 `path` 和可选的 `name`，登记目录，保留当前实例 |
| `POST /api/launch/instances/{id}/select` | 空闲时切换，保留原目录文件 |
| `GET /api/launch/tasks` | 读取当前玩家在当前实例的最近 50 项安装与同步任务 |
| `POST /api/launch/tasks/{id}/retry` | 重试失败、取消或中断的任务，成功受理返回 202 |

实例 ID 由规范化安装目录确定。启动设置按账号和实例存储。世界快照按实例和存档目录关联。游戏文件属于本机实例，使用同一实例的不同账号仍共用这个游戏目录。

[任务管理器](../atlas/launch/tasks.py)在 `local-runtime.sqlite3` 记录状态和进度。进程重启时，将未完成的任务标记为 `interrupted`。重试会创建新任务并复用校验通过的文件。需要替换或移除文件时，先请求 `GET /api/launch/sync/plan`，用户确认后提交当前 `revision` 和 `confirm_removal=true`。目录或草稿已经变化时须重新发起同步。

## 数据库与部署边界

- 现阶段社区和本地分别使用 SQLite。新表通过[版本迁移](../backend/database/migrations.py)按模块顺序登记在 `schema_versions`，新增版本应在独立事务中执行。旧实验版的草稿和会话没有自动迁移，验证请使用空数据目录。
- 两个服务各使用一个进程。广场顺序快照、流式停止信号、启动器进程句柄仍在内存。横向扩展前需处理共享状态和任务归属。独立模式需要社区在线完成认证。
- 当前运行器支持 Java 版 1.20.1 与 Fabric 0.19.4，一台电脑同时激活一个实例。多实例与任务重试已提供后端接口，现有网页仍以目录切换和原来的进度控件为主。

## 回归验证

```powershell
.\.venv\Scripts\python.exe -m tests.verify_all --require-browser --only api_contract community services services_ui instances pack_domain ai_conversations feed_queries operations ops_sources ai_usage operations_ui report_ui
```

接口测试在两个临时数据库上启动独立 HTTP 服务，使用模拟模型检查日志附件和流式回复。浏览器测试分别登录社区与本机入口，验证工作台、存档、缩略图及刷新行为。检查步骤不会启动真实 Minecraft。
