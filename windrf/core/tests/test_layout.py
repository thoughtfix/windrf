"""Every part must be workable on its own: its own README and its own tests."""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class Layout(unittest.TestCase):
    def test_every_part_has_tests_and_a_readme(self):
        for part in sorted(p.parent for p in ROOT.glob("*/__init__.py")):
            with self.subTest(part.name):
                self.assertTrue(list((part / "tests").glob("test_*.py")))
                self.assertTrue((part / "README.md").exists())

    def test_links_between_documents_work(self):
        repo = ROOT.parent
        docs = [*repo.glob("*.md"), *repo.glob("esp32-c5-firmware/*.md"), *repo.glob("dev/**/*.md"), *ROOT.rglob("*.md")]
        self.assertGreater(len(docs), 8)
        for doc in docs:
            for link in re.findall(r"\]\(([^)#]+)\)", doc.read_text()):
                if "://" not in link:
                    with self.subTest(doc.name, link=link):
                        self.assertTrue((doc.parent / link).exists())

    def test_the_core_api_is_documented(self):
        text = (ROOT / "core/API.md").read_text()
        for file in (ROOT / "core").glob("*.py"):
            for node in ast.parse(file.read_text()).body:
                if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                    with self.subTest(file.name, name=node.name):
                        self.assertRegex(text, rf"`{node.name}\b")


if __name__ == "__main__":
    unittest.main()
