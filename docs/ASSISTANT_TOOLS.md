# 工坊指南与资源推荐维护手册

[文档目录](README.md) · [工坊助手使用方法](assistant.md) · [包结构](PROJECT_LAYOUT.md) · [游戏安装](GAME_LAUNCH.md#重装与索引更新)

同一句话里的“怎么找光影”和“帮我找光影”有不同的处理路径。前者需要说明界面操作，后者需要查询实际项目。以下示例也可以用来课堂演示。

| 玩家提问 | 助手使用的能力 | 验收要点 |
| --- | --- | --- |
| 在方块工坊怎么备份存档？ | `search_workshop_guide` | 关闭联网仍可查询。回答说明创建快照的入口，工具记录不展示内部文档 |
| 原版里没有煤炭怎么做火把？ | `search_vanilla_wiki` | 依赖另行部署的 [Wiki 资料](WIKI.md)。允许展示原版来源 |
| 帮我找两款低配原版风光影 | `recommend_shaders` | 需要联网。检查候选、项目来源、Iris 和 Java 1.20.1 正式版 |
| 第一款和第二款有什么区别？ | 当前会话的有序推荐列表 | 按展示顺序解释。没有实测依据时不承诺帧率 |
| 把第一款光影加入草稿 | `edit_pack` 的 `choose` 操作 | 重新核验固定版本，预览依赖。确认后草稿才变化，仍需另行同步目录 |

## 入口与依赖方向

`standalone` 同时运行助手和启动器。分离部署时，指南检索、模型调用和草稿预览由社区服务处理，游戏文件由本机服务管理。一次推荐不会启动游戏安装任务。

```mermaid
flowchart TD
  Chat["会话请求"] --> Engine["conversations.engine"]
  Engine --> Tools["tools.assistant 按场景开放工具"]
  Tools --> Policy["tools.capabilities 校验页面与引用范围"]
  Policy --> Dispatch["tools.runtime 分派一批调用"]
  Dispatch --> Reads["tools.lookups 缓存与查询"]
  Reads --> Guide["guide.tool → guide.indexer"]
  Guide --> Model["命中步骤只供模型作答"]
  Engine --> Edits["conversations.edits 校验修改意图"]
  Dispatch --> Search["tools.recommendation_batch 生成检索计划"]
  Search --> Work["workbench.actions"]
  Edits --> Work
  Work --> Groups["workbench.assistant_search 按类型协调"]
  Groups --> Cards["workbench.recommendations"]
  Cards --> Verify["mods 或 shaders 选择策略"]
  Verify --> Common["discovery 搜索 → ranking 排序"]
  Verify --> Catalog["resources 核验实际版本"]
  Work --> Plan["tools.plans 预览与确认"]
```

- [会话引擎](../atlas/ai/conversations/engine.py)负责模型响应分流。[编辑校验](../atlas/ai/conversations/edits.py)将明确的序号绑定到本会话列表，检查添加、移除和否定用语。[响应校验](../atlas/ai/validation.py)允许一次格式重试。
- [场景权限](../atlas/ai/tools/capabilities.py)根据页面、引用和联网状态生成工具白名单。[工具协议](../atlas/ai/tools/protocol.py)解析参数并配对模型调用与返回值。[调度器](../atlas/ai/tools/runtime.py)处理分批、终止和重复调用。
- [推荐包](../atlas/ai/recommendations/)只返回候选、理由和进度，不导入工作台、会话引擎或启动器。[工作台](../atlas/workbench/actions.py)管理当前账号、会话版本、草稿事务和一次性预览。

## 维护内部指南

指南与 Wiki 独立。它使用本地 Markdown 和词项匹配，无需向量库、嵌入模型或额外服务。游戏内对话、启动日志诊断和指定原版 Wiki 的回合均不开放指南。模型在普通网页对话中自行选择工具，界面没有手动开关。

### 增加一个功能条目

1. 打开 `atlas/ai/tools/guide/guide.md`，选择已有的二级分类。新增分类时使用二级标题。
2. 用唯一三级标题概括用户要做的事情。紧接一行 HTML 注释，写按钮名、同义词和常见问法，按空格分隔。正文从 `1. ` 开始。写清入口、按钮、前置条件及误删风险。下例只展示格式。
3. 在[指南测试](../tests/integration/ai/verify_guide.py)增加自然语言问法及预期标题。用相近问题测试是否错配到其他功能。
4. 重启承载对话的服务。索引在进程内首次查询时构建并缓存。发行包应保留指南原相对路径，不能放到前端静态目录。

```md
## 功能分类

### 操作名称
<!-- 按钮名 常见问法 同义词 -->
1. 从哪个页面进入，点哪个按钮。
2. 核对操作结果，说明必要的限制。
```

[索引器](../atlas/ai/tools/guide/indexer.py)统一字符形式，提取中文相邻双字和英文数字词组，按标题、关键词、正文和词频评分。每次最多返回三个相关片段。格式错误或缺少指南时，应检查服务端文件和测试输出。

[工具适配器](../atlas/ai/tools/guide/tool.py)负责查询长度、检索次数和错误提示。每轮最多三次不同查询，重复调用复用结果。进度只发操作标签。命中片段会传给配置的模型，前端不接收原始检索结果或指南来源字段。模型生成的答复仍会保存在会话里。指南中不要写入凭据或个人数据。

## 组合调用与失败处理

一次模型响应可以包含多项读取和一个明确的操作目标。下表说明同一批调用的执行顺序。

| 同批调用 | 执行方式 |
| --- | --- |
| 搜索和查阅多个项目 | [读取模块](../atlas/ai/tools/lookups.py)按名称和参数去重，至多并发三次 Modrinth 搜索。先登记命中，再允许查阅对应项目。按调用顺序返回证据，单条网络错误仅返回简短提示 |
| 读取启动参数和建议 JVM 参数 | 首次读取完成后把已过滤的配置交回模型，要求核对后再生成建议。玩家仍需勾选确认。发帖建议也先核对新读取的内容 |
| 检查草稿和批量添加 | [意图校验](../atlas/ai/conversations/intent.py)只依据本轮玩家原话。明确要求批量加入才生成联合预览。纯查询误调批量工具时降为推荐 |
| 同时推荐 Mod 和光影 | 分别检索和核验，合计最多十项。某类服务暂时异常时，保留另一类成功结果和失败提示，失败队列不前移。见[分页与偏好继承](AI_RECOMMENDATIONS.md) |
| 换批和同类新搜索 | 优先继续原队列，将新词补入本次检索。网页和小程序的按钮与请求重试见[交互约定](AI_INTERACTIONS.md) |
| 无权调用、操作意图冲突、一次多种写入 | 返回具体原因。推荐夹带的额外修改会被忽略。只有可纠正的格式错误才重试一次 |

所有由聊天生成的草稿变更均先返回 `messages[-1][4].plan`。即使调用 `POST /api/pack/action` 时使用 `op=chat` 且省略 `context`，也必须另行通过 `POST /api/assistant/decision` 提交 `id` 和 `action=apply`。旧客户端需适配这一步。普通工作台按钮的显式操作保持原有行为。预览对账号、会话和草稿版本做校验，30 分钟内有效，放弃或重复确认不能生效。

[每轮预算](../atlas/ai/conversations/budget.py)在模型传输层统一扣减，图片、规划、筛选及重试共用。每轮最多 12 次模型请求，单次最大输出 4096 Token，较低的自定义上限和识图上限继续生效。累计预算为 96000 个估算 Token，按 UTF-8 字节数除以三、每张图预留 1500 和每次完整输出上限计算。此值用于限制请求规模，实际用量看服务商返回值。历史消息和视觉提示的保留范围见[会话记忆](AI_MEMORY.md)。

## 图片与组合查询

[网页图片处理](../frontend/js/assistant/assistant-image.js)将发送画面限制在 896 像素长边，先调低 JPEG 质量，仍超过 384 KiB 时再降分辨率。上传、粘贴、网页截图、视频帧和裁剪共用这一步。上传文件上限 32 MiB，裁剪画面单独留在浏览器。服务端仍检查编码、格式和解码后的像素数。

[工具分派](../atlas/ai/tools/assistant.py)在本轮缓存 `read_selection` 的结果。识图请求包含图片，后续模型调用只用识图文字。[组合查询](../atlas/ai/tools/recommendation_batch.py)先校验工具和参数，将 `search_web` 的有效关键词并入 `recommend`，避免重复搜索和累加推荐数量。图片推荐中夹带的修改调用不会执行。只将本轮画面描述交给筛选模型，原图和内部描述都不写入候选队列或历史消息。

[无头浏览器测试](../tests/browser/ai/assistant.cjs)覆盖大图压缩、裁剪和图片推荐。[工具回归](../tests/integration/ai/verify_assistant.py)检查组合调用只识图一次、未改草稿、下一轮不携带原图与内部描述。

## 增改资源推荐

| 修改目标 | 文件 | 需要保留的行为 |
| --- | --- | --- |
| 工具参数与数量 | [queries.py](../atlas/ai/recommendations/queries.py) | 校验关键词，禁止把 URL、凭据等作为搜索词。推荐默认三项，单轮最多十项 |
| 召回与进度 | [discovery.py](../atlas/ai/recommendations/discovery.py) | 最多五组初始词，最多三路并发，候选不足时扩展一次。交替合并各组，去重后最多保留 24 项 |
| 程序预筛 | [pool.py](../atlas/ai/recommendations/pool.py) | 每批最多 `max(6, 请求数量 + 3)` 个。小列表保留检索顺序，大列表优先选资料齐全、名称或标签相关的项目。冷门请求额外参考相对下载量 |
| 模型筛选 | [ranking.py](../atlas/ai/recommendations/ranking.py) | 只接受当前批中真实存在且不重复的标识。只带最近四轮简短问答，超时重试时再缩短简介和历史 |
| Mod 与光影核验 | [mods.py](../atlas/ai/recommendations/mods.py) · [shaders.py](../atlas/ai/recommendations/shaders.py) | Mod 检查依赖、冲突和版本。光影调用[资源库解析器](../atlas/resources/shaders.py)验证正式版、加载器、文件地址、大小和校验信息 |
| 卡片和历史来源 | [workbench/recommendations.py](../atlas/workbench/recommendations.py) | 最新列表可操作，历史消息保留当时的来源。草稿变更经过[预览方案](../atlas/ai/tools/plans.py) |
| 客户端显示 | [网页](../frontend/js/assistant/recommendations.js) · [小程序](../miniprogram/components/assistant/recommendations.js) | 旧记录缺少类型时按 Mod 处理。显示、复制来源、预览和已加入状态均区分资源类型 |

### 换批与中断

同一账号、同一会话的 Mod 和光影各有一份候选队列。用户开启联网且该会话已有搜索记录时，模型可以调用 `next_batch`。参数 `kind` 可选 `mod` 或 `shader`，缺省使用最近一类。`count` 缺省沿用之前的数量，可用 `alternatives` 提供至多四个补充搜索词。网页和小程序的换批按钮通过 `context.next_batch` 指定类型，跳过意图识别。两条路径共用版本核验和卡片生成逻辑。

未交给模型的候选先入队。达到展示数量后，已排好序但还没核验的备选排在队尾。新增的筛选关键词优先检索，剩余数量不足时按词继续翻页。在截取 24 项以前排除该类型最近处理的至多 240 个标识。新主题替换同类队列。队列只写入[会话上下文](../atlas/ai/conversations/storage.py)，随成功回合提交。停止、失败或会话版本冲突不会消耗下一批，客户端拿不到完整队列。

[等待与调用上限](../atlas/ai/limits.py)按模型网络读写等待计时。工具对话和图片分析为 90 秒，推荐筛选为 120 秒。筛选首次超时后会复用当前候选，精简资料再请求一次模型，可能产生额外用量。格式校验和超时共用一次重试机会。每轮问答最多六轮工具调用，单批最多十二项，去重后的读取总数上限为十二。连续重复已完成的读取时，最后一轮只接受文字答复。流式接口空闲时每 15 秒发送一次 `waiting_seconds`，不写入历史。服务端整轮时限为 5 分钟，超时后阻止迟到的结果写入。网页保留 8 分钟的连接保护，可以随时停止。

### 光影的两个标识

以项目 `forest`、项目 ID `proj123`、版本 ID `ver1` 为例。卡片的 `kind` 为 `shader`，`project_slug` 为 `forest`，用于生成 Modrinth 的光影项目链接。卡片的 `slug` 为 `proj123-ver1`，用于预览和检查 `pack.shaders`。Mod 仍按原来的 `slug` 检查 `pack.mods`。

点击预览只传资源类型和标识等展示字段。服务端从当前会话取回项目与版本 ID，再次查询并核对。旧卡片、关闭联网或版本变化时应拒绝预览。确认后才更新草稿。实际文件安装见[光影资源](SHADER_RESOURCES.md)。

## 回归验证

在项目根目录执行。默认测试使用临时数据和模拟模型，不需要密钥。

```powershell
.\.venv\Scripts\python.exe -B -m tests.verify_all --only guide guide_ui assistant assistant_protocol game_chat online_search shader_chat shader_search_ui assistant_ui miniprogram vanilla_ui --jobs 3 --require-browser
.\.venv\Scripts\python.exe -B -m tests.verify_all --only architecture web_modules api_contract docs unit --jobs 3
```

[调度单测](../tests/unit/test_ai_dispatch.py)覆盖总预算、迟到提交、重复读取和部分失败。[集成测试](../tests/integration/ai/verify_assistant.py)覆盖图片误调修改、混合推荐和失败队列回滚。

需要验证真实模型时，单独运行 `python -B -m tests.integration.ai.verify_guide_ui --opencode-go` 或 `python -B -m tests.integration.ai.verify_shader_search_ui --opencode-go`。两者都使用临时账号，通过本机 OpenCode Go 调用模型，会产生用量。光影测试还需要访问 Modrinth。
