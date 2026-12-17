# 工坊助手的资源推荐与换批

[工具调度](ASSISTANT_TOOLS.md) · [助手使用说明](assistant.md) · [光影版本核验](SHADER_RESOURCES.md)

## 追问如何延续

首次请求「找几款光影」会创建一份光影候选队列。追问「电脑配置比较差，换点轻量的」，模型可调用 `next_batch`，把 `kind` 设为 `shader`，把 `alternatives` 设为 `["low", "potato"]`。系统立即检索新增关键词，优先筛选新候选，保留旧队列中尚未处理的项目。之后直接点击「换一批」，筛选仍会收到原始需求和已识别的轻量偏好。

同一会话分别维护 Mod 和光影队列。切换推荐类型后仍可回到之前的队列。新主题会替换对应类型的队列。点击换批按钮会指定类型，文本追问可以由模型指定类型，省略时使用最近一次推荐的类型。

## 处理流程

| 阶段 | 代码入口 | 约定 |
| --- | --- | --- |
| 参数校验 | [queries.py](../atlas/ai/recommendations/queries.py) | 换批允许补充至多四个短关键词，沿用或重新指定数量 |
| 会话协调 | [assistant_search.py](../atlas/workbench/assistant_search.py) | 各类推荐独立计算并汇总展示，失败的队列不前移 |
| 偏好与卡片 | [recommendations.py](../atlas/workbench/recommendations.py) | 原始需求、后续偏好与当前追问共同参与筛选。偏好使用[会话记忆](../atlas/ai/conversations/memory.py)的固定标签 |
| 并发查询 | [discovery.py](../atlas/ai/recommendations/discovery.py) | 每次查询最多五个关键词、三路并发、每词十二项。候选不足时可拆分复合词补查至多两个词 |
| 队列管理 | [pool.py](../atlas/ai/recommendations/pool.py) | 单类候选上限 24 项，模型每批接收至多 `max(6, 请求数量 + 3)` 项。保留尚未筛选和排序后尚未核验的项目 |
| 排序与核验 | [ranking.py](../atlas/ai/recommendations/ranking.py) · [mods.py](../atlas/ai/recommendations/mods.py) · [shaders.py](../atlas/ai/recommendations/shaders.py) | 限定可选标识，按顺序核验正式版、依赖和冲突。推荐成功只更新卡片，修改草稿仍须预览确认 |

## 分页边界

[Mod 适配器](../atlas/resources/providers.py)和[光影适配器](../atlas/resources/shaders.py)都将 `offset` 传给 Modrinth。每个词独立记录下次读取位置，按关键词顺序交替取项目。比如三个词各返回十二项且没有重复，容量为 24 项时，每个词只消费八项，下一次都从偏移量 8 开始。重复项也会推进对应词的游标。返回不足十二项并且已全部消费时，记录为已读完。

换批会先消费剩余队列，数量不足时继续翻页。若旧会话没有游标或搜索页整体重复，允许再跳过一页，避免长期循环请求。按类型最多记住十二个关键词和最近 240 个已处理项目标识。超出这个窗口后，排序变化或主题重置可能使项目再次出现。

某个关键词查询暂时失败时保留位置，其他结果仍可参与筛选。单类版本核验发生两次临时服务错误就停止继续核验，保留已通过的项目，尚未核验的备选放回队尾。没有可展示项目时返回错误。各队列保存在服务端会话上下文，成功提交回合时才写入。取消或整个回合失败不会消耗候选。

## 离线验证

在项目根目录执行。测试使用模拟资源和模型，浏览器用例通过无头模式运行。

```powershell
.\.venv\Scripts\python.exe -B -m pytest -q tests/unit/test_ai_candidate_pages.py
.\.venv\Scripts\python.exe -B -m tests.verify_all --only assistant online_search shader_chat shader_search_ui --require-browser --jobs 3
```

[分页单测](../tests/unit/test_ai_candidate_pages.py)覆盖真实适配器的偏移参数、跨词去重、队列序列化、偏好继承和部分失败。[光影浏览器回归](../tests/browser/ai/shader-search.cjs)覆盖按钮与自然语言换批、加入预览、确认和撤销。
