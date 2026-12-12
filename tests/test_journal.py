import tempfile
import unittest
from pathlib import Path
from gradrelay.journal.store import Store
from gradrelay.journal.service import mutate, read, history, health, export, restore_new
from gradrelay.journal.contracts import unpack

class TestJournal(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)/"state.db"

    def test_restart(self):
        result = mutate(self.path, "start", lambda old: ({"step": 1}, True))
        self.assertEqual(result["revision"], 0)
        self.assertEqual(read(self.path)["state"], {"step": 1})

    def test_stale(self):
        mutate(self.path, "start", lambda old: ({}, True))
        with self.assertRaisesRegex(ValueError, "stale"):
            mutate(self.path, "stale", lambda old: ({"bad": True}, True), expected=-1)
        self.assertEqual(read(self.path)["state"], {})

    def test_rollback(self):
        mutate(self.path, "start", lambda old: ({"x": 1}, True))
        def failing(old):
            old["x"] = 2
            raise ValueError("abort")
        with self.assertRaises(ValueError):
            mutate(self.path, "bad", failing)
        self.assertEqual(read(self.path)["state"], {"x": 1})
        self.assertEqual(len(history(self.path)), 1)

    def test_checksum(self):
        mutate(self.path, "start", lambda old: ({"x": 1}, True))
        backup = export(self.path)
        backup["state"]["x"] = 2
        with self.assertRaisesRegex(ValueError, "checksum"):
            unpack(backup)

    def test_restore(self):
        mutate(self.path, "start", lambda old: ({"velocity": [3]}, True))
        other = Path(self.directory.name)/"copy.db"
        restore_new(other, export(self.path))
        self.assertEqual(read(other)["state"], {"velocity": [3]})
        with self.assertRaisesRegex(ValueError, "empty"):
            restore_new(other, export(self.path))

    def test_health(self):
        result = health(self.path)
        self.assertEqual(result["sqlite"], "ok")
        self.assertFalse(result["initialized"])

    def test_transaction_save(self):
        with Store(self.path) as store:
            with self.assertRaises(ValueError):
                with store.transaction():
                    store.save(-1, {"value": 1}, "start")
                    raise ValueError("abort")
            self.assertEqual(store.load(), (-1, None))

    def test_history_digest(self):
        mutate(self.path, "start", lambda old: ({"x": 1}, True))
        mutate(self.path, "next", lambda old: ({"x": 2}, True))
        rows = history(self.path)
        self.assertEqual([x["revision"] for x in rows], [0, 1])
        self.assertNotEqual(rows[0]["digest"], rows[1]["digest"])
