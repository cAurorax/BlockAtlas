"""Exercise the optional Wiki boundary without native inference dependencies."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

from atlas import wiki as vanilla_wiki
from tests.support.wiki_sample import build_sample


class WikiTests(TestCase):
    def test_missing_installation(self):
        with TemporaryDirectory() as folder:
            missing = Path(folder) / "missing.db"
            with patch.object(vanilla_wiki, "FILES", (missing,)):
                self.assertFalse(vanilla_wiki.available())
                with self.assertRaisesRegex(RuntimeError, "未安装"):
                    vanilla_wiki.lookup("背包")
                self.assertFalse(missing.exists())
            with (
                patch.object(vanilla_wiki, "FILES", (Path(__file__),)),
                patch.object(vanilla_wiki, "find_spec", return_value=None),
            ):
                self.assertFalse(vanilla_wiki.available())

    def test_query_and_integrity(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            lookup = build_sample(root)
            with patch.object(vanilla_wiki, "_lookup", lookup):
                for query in (" ", "字" * 401):
                    with self.assertRaises(ValueError):
                        vanilla_wiki.lookup(query)
                self.assertEqual(vanilla_wiki.lookup("???"), [])
                self.assertEqual(
                    vanilla_wiki.lookup("背包"),
                    [{"source": "wiki", "title": "物品栏", "content": "默认按下 E 键打开物品栏。"}],
                )
                self.assertIn("有序合成", vanilla_wiki.lookup("怎么做火把")[0]["content"])
                self.assertFalse(vanilla_wiki.lookup("火把怎么用"))
                with (root / "java.db").open("ab") as db:
                    db.write(b"changed")
                with self.assertRaisesRegex(ValueError, "不匹配"):
                    vanilla_wiki.lookup("背包")


if __name__ == "__main__":
    main()
