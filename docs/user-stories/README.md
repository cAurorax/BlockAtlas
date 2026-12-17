# 用户故事与接口验收

[文档目录](../README.md) · [开发与验收](../DEVELOPMENT.md) · [界面验收](../vanilla-ui.md)

[stories.json](stories.json) 是课程用户故事和验收条件的来源。[故事接口](../../atlas/core/stories.py) 用它提供 `GET /api/stories` 和 `GET /api/stories/{id}`，[验收脚本](../../tests/integration/quality/verify_stories.py) 按清单顺序执行请求，检查响应并生成报告。

## 执行

先按[开发环境](../DEVELOPMENT.md#搭建环境)安装依赖。在仓库根目录用 PowerShell 执行。

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m tests.integration.quality.verify_stories --list
& $python -m tests.integration.quality.verify_stories --only US-001 US-002
& $python -m tests.integration.quality.verify_stories --strict
```

`--list` 只显示编号、标题和数量。`--only` 支持多个编号，执行顺序仍由清单决定。每次执行都会新建临时数据库，所选故事可以共用变量和会话。例如 `US-002` 用到了 `US-001` 注册的账号，单独跑 `US-002` 会缺少该账号。

`--strict` 会把没有验收条件的故事计为失败。每次实际执行都覆盖 `last-report.json`，单独运行几条故事后不要把局部报告当成全量结果。报告包含生成时间、耗时、各故事通过数和失败原因，由脚本生成且已被 Git 忽略。

## 如何读一条验收条件

下面是 `US-009.A1`。它要求已登录玩家能获取内置资源，并检查第一条记录的标识、版本与文件信息。

```json
{
  "id": "US-009.A1",
  "scenario": "资源库能列出内置 Mod",
  "actor": "alice",
  "when": { "method": "GET", "path": "/api/library" },
  "then": { "status": 200, "present": ["0.slug", "0.version", "0.file"] }
}
```

| 字段 | 约定 |
| --- | --- |
| `id`、`scenario` | 保留故事编号，条件编号用 `US-编号.A序号`。描述玩家操作和预期结果 |
| `actor` | 匿名请求用 `guest`。其他角色使用验收脚本定义的测试账号 |
| `when` | HTTP 方法、路径及可选请求体。路径可引用之前保存的 `{变量}` |
| `then` | 检查状态码和响应字段。可用 `present`、`contains`、`not_contains`、`at_least` 等断言 |
| `capture` | 从响应提取字段，后续条件可复用。字段路径中的数字代表列表下标 |
| `model_reply` | 固定模型返回，`null` 模拟未启用。保留业务校验和数据库操作，不调用真实模型 |

`US-010.A2` 通过 `/api/pack/action` 验证模型生成的加入与锁定预览，并检查确认前草稿保持原样。随后按顺序执行 A9 确认、A10 重新读取草稿，最后由 A3 验证锁定保护。玩家端的流式对话、修改预览与确认由 [verify_assistant_ui](../../tests/integration/ai/verify_assistant_ui.py) 另行覆盖。两类测试使用的入口不同。

## 修改故事

1. 在 `stories.json` 中保留现有编号，为新故事填写角色、目标、价值、模块、优先级、迭代和来源。模块键与 `modules` 保持一致。
2. 给每条故事添加可重复的验收条件。断言可见性、权限、返回字段或状态变化，清楚标注依赖的前序用例。
3. 先验证本次改动涉及的故事，再运行 `--strict` 和[完整回归](../DEVELOPMENT.md#选择要运行的检查)。需要提交课程附件时，用同一清单和最新全量报告核对编号与结果。
