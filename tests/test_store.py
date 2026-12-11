import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import jsondiff

STAMP = "2024-01-01T00:00:00+00:00"


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "history.db"
        self.connection = jsondiff.open_store(self.db)
        self.addCleanup(self.connection.close)

    def test_record_run_counts_changes(self):
        changes = jsondiff.diff({"a": 1}, {"a": 2, "b": 3})
        run_id = jsondiff.record_run(self.connection, "a.json", "b.json", STAMP, changes)
        self.assertGreater(run_id, 0)
        rows = jsondiff.recent_runs(self.connection)
        self.assertEqual(rows[0]["change_count"], len(changes))

    def test_change_rows_keep_payloads(self):
        changes = jsondiff.diff({"a": 1}, {"a": 2})
        jsondiff.record_run(self.connection, "a.json", "b.json", STAMP, changes)
        row = self.connection.execute("SELECT path, left_json, right_json FROM changes").fetchone()
        self.assertEqual(row["path"], "$.a")
        self.assertEqual(row["left_json"], "1")
        self.assertEqual(row["right_json"], "2")

    def test_recent_runs_limit(self):
        for index in range(4):
            jsondiff.record_run(self.connection, f"l{index}.json", "r.json", STAMP, [])
        self.assertEqual(len(jsondiff.recent_runs(self.connection, limit=2)), 2)

    def test_schema_is_reentrant(self):
        second = jsondiff.open_store(self.db)
        self.addCleanup(second.close)
        self.assertEqual(jsondiff.recent_runs(second), [])
