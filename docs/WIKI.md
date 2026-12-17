# 原版 Wiki 运维与验证

[文档目录](README.md) · [架构与模块](ARCHITECTURE.md) · [开发与验收](DEVELOPMENT.md)

原版检索仅覆盖 Java 1.20.1。网页与游戏内助手共享服务端工具，分离部署时在社区服务端安装。用法与资料署名见[助手说明](assistant.md)。

## 启动与检查

从仓库克隆或下载 ZIP 后完整解压，在 Windows 双击 `start.cmd`。单机版与社区服务端会在项目虚拟环境里安装缺少的向量检索依赖。本机网关无需安装。对话仍需要已配置的模型。向量检索使用 CPU，首次查询才加载编码器。

仓库的 [wiki-assets](../wiki-assets/README.md) 已包含以下同批次文件，无需另行下载。启动前显式设置 `ATLAS_WIKI_DIR` 可改用其他资料目录，哪怕指定目录为空也不会混用内置文件。只有仓库未包含 `wiki-assets` 且没有指定路径时，才会尝试项目同级旧目录 `BlockAtlas-Wiki`。

- `java-1.20.1.sqlite3` 存放页面、片段和向量。
- `keywords-1.20.1.sqlite3` 存放全文索引，meta 表的 sha256 必须匹配上面的数据库。
- `recipes-1.20.1.sqlite3` 存放配方与摆法。
- `model/tokenizer.json` 和 `model/model_fp16.onnx` 应与 512 维向量匹配。

若未安装向量依赖或本机无法加载原生扩展，仍可使用 SQLite FTS5 关键词检索和配方查询。缺少数据库时检查是否完整解压、是否误设了 `ATLAS_WIKI_DIR`。检索失败时检查目录权限、索引是否匹配和 SQLite 的 FTS5 支持。更新文件后重启服务。单次检索等待上限为 20 秒。

手动部署时在运行社区服务的 Python 环境执行以下命令。Windows 使用 DirectML 发行包，编码器仍指定 CPU。其他平台使用 ONNX Runtime CPU 包。

```powershell
python -m pip install -r requirements-wiki.txt -c requirements.txt
python -c "from atlas import wiki; print(wiki.ROOT); print(wiki.lookup('推荐一些新手技巧')[0]['title'])"
```

## 数据边界

数据库只读，检索和编码在本机完成。助手会把查询结果作为工具消息交给配置的对话模型，关闭联网搜索仍可能调用远程对话服务。对话历史可含来源标题、配方及回答。点击 Wiki 原文链接时浏览器会访问外站。

## 验证

- `python -m tests.integration.ai.verify_wiki` 检查内置资料完整性、无向量依赖时的检索、查询边界、版本过滤、配方与校验失败。
- 安装浏览器测试依赖（`npm ci`）后运行 `python -m tests.verify_all --only wiki_ui --require-browser`。默认使用临时 SQLite 样本、真实全文检索和模拟对话，无需外部资料或推理包。样本不覆盖向量召回。
- `python -m tests.integration.ai.verify_wiki_ui --local-index` 使用完整本地索引与 CPU 编码器，仍模拟对话。显式传入 `--opencode-go` 会使用完整索引并调用真实对话服务，可能产生费用，默认套件不会启用。
