"""文档与代码仓库基础可用性冒烟测试。"""

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
README = REPO_ROOT / "README.md"


class ReadmeTestSectionTest(unittest.TestCase):
    def test_readme_documents_test_command(self):
        content = README.read_text(encoding="utf-8")
        self.assertIn("## 运行测试", content)
        self.assertIn("python -m unittest discover -s tests -v", content)


if __name__ == "__main__":
    unittest.main()
