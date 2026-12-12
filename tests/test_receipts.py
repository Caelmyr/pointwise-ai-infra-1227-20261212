import unittest
from gradrelay.receipts.contracts import Sample
from gradrelay.receipts.service import ingest, selected, evidence, inspect

class TestReceipts(unittest.TestCase):
    def row(self, **changes):
        return {"window": "w", "sample": "001", "gradient": [2.0], **changes}

    def test_roundtrip(self):
        row = Sample.parse(self.row())
        self.assertEqual(row.object()["sample"], "001")
        self.assertEqual(Sample.parse(row.object()), row)

    def test_duplicate(self):
        rows, result = ingest([], [self.row(), self.row()])
        self.assertEqual(len(rows), 1)
        self.assertEqual(result, {"inserted": 1, "duplicates": 1})

    def test_conflict(self):
        with self.assertRaisesRegex(ValueError, "conflicting"):
            ingest([], [self.row(), self.row(gradient=[3.0])])

    def test_revision_order(self):
        rows, _ = ingest([], [self.row(revision=2, gradient=[8]), self.row()])
        self.assertEqual(selected(rows, "w")[0]["gradient"], [8.0])
        self.assertEqual(len(inspect(rows, "w", "001")), 2)

    def test_mask(self):
        rows, _ = ingest([], [self.row(valid=False, gradient=[float("nan")])])
        self.assertEqual(selected(rows, "w")[0]["weight"], 0)
        self.assertEqual(evidence(rows, "w")["masked"], 1)

    def test_invalid_weight(self):
        for weight in (0, -1, float("inf"), True):
            with self.subTest(weight=weight), self.assertRaises(ValueError):
                Sample.parse(self.row(weight=weight))

    def test_invalid_revision(self):
        for revision in (0, True, 1.5):
            with self.subTest(revision=revision), self.assertRaises(ValueError):
                Sample.parse(self.row(revision=revision))

    def test_evidence_order(self):
        left, _ = ingest([], [self.row(), self.row(sample="002")])
        right, _ = ingest([], list(reversed(left)))
        self.assertEqual(evidence(left, "w"), evidence(right, "w"))

    def test_dimension_atomic(self):
        old, _ = ingest([], [self.row()])
        with self.assertRaises(ValueError):
            ingest(old, [self.row(sample="002", gradient=[1, 2])])
        self.assertEqual(len(old), 1)
