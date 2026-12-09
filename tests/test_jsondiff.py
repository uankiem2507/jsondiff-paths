import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import jsondiff


class ObjectDiffTest(unittest.TestCase):
    def test_added_key(self):
        changes = jsondiff.diff({"a": 1}, {"a": 1, "b": 2})
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0].path, "$.b")
        self.assertEqual(changes[0].kind, jsondiff.ADDED)

    def test_removed_key(self):
        changes = jsondiff.diff({"a": 1, "b": 2}, {"a": 1})
        self.assertEqual(changes[0].kind, jsondiff.REMOVED)
        self.assertEqual(changes[0].path, "$.b")

    def test_nested_path(self):
        changes = jsondiff.diff({"job": {"retry": 1}}, {"job": {"retry": 2}})
        self.assertEqual(changes[0].path, "$.job.retry")
        self.assertEqual(changes[0].kind, jsondiff.VALUE_CHANGED)

    def test_type_change(self):
        changes = jsondiff.diff({"port": "8080"}, {"port": 8080})
        self.assertEqual(changes[0].kind, jsondiff.TYPE_CHANGED)

    def test_equal_documents(self):
        payload = {"a": [1, 2], "b": {"c": True}}
        self.assertEqual(jsondiff.diff(payload, dict(payload)), [])


class ArrayDiffTest(unittest.TestCase):
    def test_index_path(self):
        changes = jsondiff.diff({"jobs": [1, 2]}, {"jobs": [1, 5]})
        self.assertEqual(changes[0].path, "$.jobs[1]")

    def test_trailing_items(self):
        added = jsondiff.diff({"jobs": [1]}, {"jobs": [1, 2]})
        removed = jsondiff.diff({"jobs": [1, 2]}, {"jobs": [1]})
        self.assertEqual(added[0].kind, jsondiff.ADDED)
        self.assertEqual(removed[0].kind, jsondiff.REMOVED)


class FormatTest(unittest.TestCase):
    def test_text_lines(self):
        changes = jsondiff.diff({"a": 1, "b": 2}, {"a": 2, "c": 3})
        text = jsondiff.format_text(changes)
        self.assertIn("~ $.a: 1 -> 2", text)
        self.assertIn("+ $.c: 3", text)
        self.assertIn("- $.b: 2", text)

    def test_record_drops_missing_values(self):
        change = jsondiff.Change("$.a", jsondiff.REMOVED, 1, jsondiff.MISSING)
        record = change.as_record()
        self.assertEqual(record["left"], 1)
        self.assertIsNone(record["right"])
