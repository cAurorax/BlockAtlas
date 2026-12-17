"""Exercise the internal guide independently of Wiki assets and remote models."""
from unittest import TestCase, main

from atlas.ai.tools.guide import GUIDE_PATH, index, lookup


class GuideTests(TestCase):
    def test_entries(self):
        records, _ = index()
        self.assertEqual(len(records), GUIDE_PATH.read_text(encoding="utf-8").count("\n### "))
        self.assertGreaterEqual(len(records), 50)
        for category, title, body, aliases, *_ in records:
            with self.subTest(title=title):
                self.assertTrue(category and aliases)
                self.assertTrue(body.startswith("1. "))
                self.assertEqual(lookup(title)[0]["title"], title)
                self.assertNotIn("<!--", body)

    def test_questions(self):
        for query, target in [
            ("网页截图怎么发给AI", "截取当前网页"),
            ("怎么用方块工坊", "有哪些功能"),
            ("我想发个帖子", "发布图文"),
            ("给地图做个备份", "回滚快照"),
            ("工坊里怎么添加好友", "添加好友"),
            ("我想建群", "创建群聊"),
            ("怎么邀请朋友一起玩", "房主开放世界"),
            ("如何把整合包发给朋友", "分享整合包"),
            ("为什么加入草稿后游戏里没有", "目录同步"),
            ("怎么使用光影包", "启用光影包"),
            ("怎么让AI帮我找光影", "帮我找光影"),
            ("重装失败提示 5.json 校验不符", "重装游戏"),
            ("如何查看模组依赖冲突", "冲突图"),
            ("怎么保存我的整合包", "存为方案"),
            ("我想看最近 30 天 AI 用量", "每日趋势"),
            ("怎么查看下载进度", "安装进度"),
            ("在哪里改内存", "调整内存"),
            ("我想改名字", "修改头像"),
            ("我想关闭游戏状态共享", "开关游戏状态"),
        ]:
            with self.subTest(query=query):
                hits = lookup(query)
                self.assertTrue(hits)
                self.assertLessEqual(len(hits), 3)
                self.assertIn(target, hits[0]["title"])
        for query in ("", "我的世界怎么做火把", "活塞怎么合成", "zzzxyzz"):
            self.assertEqual(lookup(query), [])


if __name__ == "__main__":
    main()
