# Java 1.20.1 原版 Wiki 资料

这五个运行文件随源码检出，供[工坊助手](../docs/assistant.md)在本机只读检索。保留目录结构，启动与验证见[部署说明](../docs/WIKI.md)。不要把运行时数据库、访问令牌或个人配置放入此目录。

| 文件 | 内容 |
| --- | --- |
| `java-1.20.1.sqlite3` | 按 Java 1.20.1 筛选的 1,398 篇页面、原文链接、正文片段与向量 |
| `keywords-1.20.1.sqlite3` | SQLite FTS5 索引，记录对应正文库的 SHA-256 |
| `recipes-1.20.1.sqlite3` | 根据 Minecraft Java 版 1.20.1 客户端配方数据整理的材料和摆法 |
| `model/tokenizer.json`、`model/model_fp16.onnx` | 本机语义检索的分词器与 512 维编码器，不含对话模型 |

## 来源与署名

- 中文资料来自[中文 Minecraft Wiki](https://zh.minecraft.wiki/)各条目贡献者。每篇原文的链接保存在 `pages.url`，作者见对应页面修订历史。内容经过版本筛选、清洗、重排、切分及索引，不是历史版本的完整存档。除另有声明的内容外，Wiki 文字及其改编沿用 [CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/)。配方数据来自游戏客户端，相关权利归原权利人。
- 数据集使用 [Ink-bai/MC-Wiki-Chinese 快照](https://huggingface.co/datasets/Ink-bai/MC-Wiki-Chinese/tree/808a3702fc9fbca8d27f9276ee251edae9c83ced)，数据集封装采用 [Apache 2.0](LICENSE-Apache-2.0.txt)。本目录仅提供筛选后的检索库。
- 编码模型为 [BAAI/bge-small-zh-v1.5](https://huggingface.co/BAAI/bge-small-zh-v1.5)，使用 [Xenova 的 ONNX FP16 版本及分词器](https://huggingface.co/Xenova/bge-small-zh-v1.5/tree/75c43b069aac4d136ba6bc1122f995fedcfd2781)，附 [FlagEmbedding 许可](model/LICENSE.txt)。
