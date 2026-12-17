# 原版 Wiki 运维与验证

[文档目录](README.md) · [架构与模块](ARCHITECTURE.md) · [开发与验收](DEVELOPMENT.md)

原版检索仅覆盖 Java 1.20.1。网页与游戏内助手共享服务端工具，分离部署时在社区服务端安装。用法与资料署名见[助手说明](assistant.md)。

## 可选安装

在项目根目录、运行服务的虚拟环境中执行 `python -m pip install -r requirements-wiki.txt -c requirements.txt`。SQLite 需要支持 FTS5 与扩展加载。Windows 使用 DirectML 发行包，编码器指定 CPU 执行。

默认目录为项目同级的 `BlockAtlas-Wiki`，可在服务启动前设置 `ATLAS_WIKI_DIR` 为绝对路径。将同一批次的以下文件放入该目录，更新后重启进程。

- `java-1.20.1.sqlite3` 存放页面、片段和向量。
- `keywords-1.20.1.sqlite3` 存放全文索引，meta 表的 sha256 必须匹配上面的数据库。
- `recipes-1.20.1.sqlite3` 存放配方与摆法。
- `model/tokenizer.json` 和 `model/model_fp16.onnx` 应与 512 维向量匹配。

服务不下载这些文件。缺少文件或依赖时，普通聊天仍可用，显式检索会提示未安装。可用性检查仅检查文件和包，首次查询才加载索引和编码器。若检索返回 503，检查文件权限、校验值、原生扩展与模型兼容性。查询等待上限为 20 秒，已开始的推理可能继续占用唯一的检索线程。

## 数据边界

数据库只读，检索和编码在本机完成。助手会把查询结果作为工具消息交给配置的对话模型，关闭联网搜索仍可能调用远程对话服务。对话历史可含来源标题、配方及回答。点击 Wiki 原文链接时浏览器会访问外站。

## 验证

- `python -m tests.integration.ai.verify_wiki` 检查缺少文件和依赖、查询边界、版本过滤、配方与校验失败。
- 安装浏览器测试依赖（`npm ci`）后运行 `python -m tests.verify_all --only wiki_ui --require-browser`。默认使用临时 SQLite 样本、真实全文检索和模拟对话，无需外部资料或推理包。样本不覆盖向量召回。
- `python -m tests.integration.ai.verify_wiki_ui --local-index` 使用完整本地索引与 CPU 编码器，仍模拟对话。显式传入 `--opencode-go` 会使用完整索引并调用真实对话服务，可能产生费用，默认套件不会启用。
