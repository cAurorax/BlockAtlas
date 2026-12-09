# 用户故事（User Stories）

这个目录是 BlockAtlas 的需求单一事实来源。文档、接口和测试报告都读同一份清单，避免"Word 写一套、代码做一套、测试又测另一套"。

| 文件 | 作用 | 谁改 |
| --- | --- | --- |
| `stories.json` | 全部用户故事与验收条件（机器可读，也是唯一事实来源） | 需求负责人 |
| `last-report.json` | 最近一次自动验收的结果（脚本生成，不要手改） | `verify_stories` 自动写 |
| `README.md` | 本说明 | — |

配套代码：

| 位置 | 作用 |
| --- | --- |
| `atlas/stories.py` | 把清单发布成只读接口 `GET /api/stories`、`GET /api/stories/{id}` |
| `atlas/tools/verify_stories.py` | 逐条执行验收条件，打印 PASS/FAIL 并写报告 |
| `atlas/tools/verify_all.py` | 一次跑完所有 `verify_*` 回归脚本 |

---

## 1. 运行

```bash
# 只跑用户故事验收（用临时数据库，不会动 atlas/data）
python -m atlas.tools.verify_stories

# 只看清单，不执行
python -m atlas.tools.verify_stories --list

# 只跑某几条故事
python -m atlas.tools.verify_stories --only US-004 US-012

# 没有验收条件的故事也算失败（用于检查"空壳故事"）
python -m atlas.tools.verify_stories --strict

# 全量回归：所有 verify_* 脚本
python -m atlas.tools.verify_all
```

每次运行都会重新建一个临时 SQLite 库并灌入演示数据，所以结果可重复，也不会污染本地数据。

> `--only` 只适合挑选**不依赖前面步骤**的故事。例如 `US-002` 依赖 `US-001` 注册出来的账号，单独跑会失败；`US-010` 依赖默认草稿则不受影响。

---

## 2. 清单结构

```jsonc
{
  "version": "1.0",
  "stories": [
    {
      "id": "US-010",                 // 唯一编号，报告和接口都用它
      "title": "用一句话改整合包",     // 汇报时的一句话标题
      "role": "懒得一个个点按钮的玩家", // 谁需要
      "goal": "用中文指令增删 Mod",     // 想做什么
      "value": "改包更快…",            // 为什么值得做
      "module": "pack",               // 对应 modules 里的 key
      "priority": "高",                // 高 / 中 / 低
      "iteration": "迭代二",           // 计划在哪个迭代交付
      "source": "附件一 ID1000226 …",  // 对应哪条课程文档条目
      "acceptance": [ /* 见下 */ ]
    }
  ]
}
```

### 验收条件（`acceptance[]`）

一条验收条件 = 一次真实的 HTTP 调用 + 一组断言。字段：

| 字段 | 说明 |
| --- | --- |
| `id` | `故事编号.A序号`，如 `US-010.A3` |
| `scenario` | 用中文写"用户在做什么、期望什么"，会原样出现在报告里 |
| `actor` | 用哪个账号发起：`guest` / `alice` / `bob` / `carol` / `admin` / `storytester` / `storyviewer` |
| `when.method` / `when.path` | 请求方法与路径，路径可写 `{变量}` |
| `when.json` | 请求体（可选） |
| `when.params` | 查询参数（可选），中文不要手写百分号编码，交给脚本转义 |
| `then.status` | 期望状态码 |
| `then.expect` | 字段等值断言，如 `{"mods.0": "jei"}` |
| `then.present` | 字段必须存在且非空 |
| `then.at_least` | 数值下限，如评分总数、统计计数 |
| `then.contains` / `then.not_contains` | 列表必须/不得包含某元素 |
| `capture` | 把响应里的值存成变量，供后面的用例引用 |

例子：

```jsonc
{
  "id": "US-010.A2",
  "scenario": "一句话加入配方查询并锁定性能优化",
  "actor": "alice",
  "when": { "method": "POST", "path": "/api/pack/action",
            "json": { "op": "chat", "value": "加上配方查询，锁定性能优化" } },
  "then": { "status": 200, "contains": { "mods": "jei", "locks": "sodium" } }
}
```

---

## 3. 怎么加一条故事

1. 在 `stories.json` 的 `stories` 数组末尾追加一个对象；`id` 递增，不要复用。
2. 想清楚三要素：**谁**（role）、**想干什么**（goal）、**为什么值得做**（value）。
3. 至少写 1 条验收条件。写不出来说明这条故事还不够具体。
4. 跑 `python -m atlas.tools.verify_stories --only 你的编号` 确认能过。
5. 跑 `python -m atlas.tools.verify_all` 确认没有影响其他功能。
6. 同步修改 `附件一《用户故事》` 的 Word 文档（两边内容应当一一对应）。

---

## 4. 报告怎么看

`last-report.json` 结构：

```jsonc
{
  "generated_at": "2026-12-09T21:05:00",
  "passed": 78, "failed": 0, "duration_seconds": 2.8,
  "stories": [
    { "id": "US-010", "title": "…", "module": "pack",
      "passed": 6, "total": 6, "failures": [] }
  ]
}
```

- `failures` 为空 = 这条故事全部通过。
- `total` 为 0 = **空壳故事**（写了需求没写验收），`--strict` 下会被判失败。
- 附件四《白盒黑盒测试文档》的测试表可以直接从这份 JSON 生成。

---

## 5. 约定

- 验收条件只断言**产品行为**（状态码、字段、可见性、状态流转），不依赖具体实现细节和网络，保证离线可重复。
- 需要联网的能力（Modrinth 在线检索、大模型调用）不放进验收条件，改由 `verify_online_search`、`verify_models` 等专门脚本覆盖。
- 同一份清单既服务接口（`/api/stories`）也服务报告，任何一边改动都要跑一遍脚本再提交。
