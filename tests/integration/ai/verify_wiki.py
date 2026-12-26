"""Exercise the optional Wiki boundary without native inference dependencies."""

import os
import subprocess
import sys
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
            with patch.object(vanilla_wiki, "LEXICAL", missing):
                self.assertFalse(vanilla_wiki.available())
                with self.assertRaisesRegex(RuntimeError, "未安装"):
                    vanilla_wiki.lookup("背包")
                self.assertFalse(missing.exists())

    def test_bundled_search_without_native_packages(self):
        # A new interpreter bypasses the suite's intentionally empty Wiki directory.
        env = os.environ.copy()
        env.pop("ATLAS_WIKI_DIR", None)
        check = """
from atlas import wiki
from atlas.wiki.paths import BUNDLED
assert wiki.ROOT == BUNDLED
assert all(path.is_file() for path in wiki.FILES)
assert wiki.available() and not wiki.vector_dependencies()
assert wiki.lookup('推荐一些新手技巧')
assert '木棍' in wiki.lookup('怎么做火把')[0]['content']
assert any(hit['title'] == '床' for hit in wiki.lookup('床'))
"""
        subprocess.run([sys.executable, "-B", "-S", "-c", check], check=True,
                       cwd=Path(__file__).resolve().parents[3], env=env)

    def test_native_load_failure_uses_keyword_search(self):
        with (
            patch.object(vanilla_wiki, "available", return_value=True),
            patch.object(vanilla_wiki, "vector_dependencies", return_value=True),
            patch.object(vanilla_wiki, "FILES", (Path(__file__),)),
            patch("atlas.wiki.hybrid.Hybrid", side_effect=[ImportError("native"), "fallback"]) as hybrid,
        ):
            self.assertEqual(vanilla_wiki._index.__wrapped__(), "fallback")
            hybrid.assert_called_with(lexical_only=True)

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
