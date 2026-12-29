import unittest

from version import next_version


class Versions(unittest.TestCase):
    def test_commit_priority(self):
        for messages, expected in [
            (["docs: example", "chore: deps", "ci: workflow", "plain"], ""),
            (["fix(hook): edge case"], "0.3.10"),
            (["perf: speed up"], "0.3.10"),
            (["revert: regression"], "0.3.10"),
            (["feat: add", "fix: repair"], "0.4.0"),
            (["feat: add", "refactor(api)!: remove"], "1.0.0"),
            (["fix: change\n\nBREAKING CHANGE: old format"], "1.0.0"),
        ]:
            with self.subTest(messages=messages):
                self.assertEqual(next_version("0.3.9", messages), expected)
