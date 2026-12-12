import unittest
from gradrelay.reduction.service import calculate, compare, partition_probe
from gradrelay.receipts.service import ingest

class TestReduction(unittest.TestCase):
    def definition(self, members):
        return [{"name": "w", "sequence": 0, "members": members, "dimension": 1}]

    def row(self, sample, gradient, weight=1):
        return {"window": "w", "sample": sample, "gradient": [gradient], "weight": weight}

    def compute(self, rows):
        normalized, _ = ingest([], rows)
        return calculate(normalized, self.definition(sorted({r["sample"] for r in rows if r.get("valid", True)})), "w")

    def test_weighted(self):
        result = self.compute([self.row("a", 2, 3), self.row("b", 10, 1)])
        self.assertEqual(result["gradient"], [4])
        self.assertEqual(result["mass"], 4)

    def test_cancel(self):
        result = self.compute([self.row("a", 1e20), self.row("b", 3), self.row("c", -1e20)])
        self.assertEqual(result["gradient"], [1])

    def test_padding(self):
        result = self.compute([self.row("a", 7), {"window": "w", "sample": "pad", "valid": False}])
        self.assertEqual(result["gradient"], [7])
        self.assertEqual(result["count"], 1)

    def test_empty(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            calculate([], self.definition(["a"]), "w")

    def test_revision(self):
        rows = [self.row("a", 2), {**self.row("a", 8), "revision": 2}]
        self.assertEqual(self.compute(rows)["gradient"], [8])

    def test_partition(self):
        rows = [self.row(str(i), float(i), i+1) for i in range(7)]
        rows += rows[:2]
        result = partition_probe(rows, self.definition([str(i) for i in range(7)]), "w")
        self.assertTrue(result["passed"])
        self.assertEqual(len(result["partitions"]), 4)

    def test_comparison_evidence(self):
        first = self.compute([self.row("a", 2)])
        second = self.compute([self.row("a", 2, 2)])
        self.assertFalse(compare(first, second)["equal"])
        self.assertEqual(compare(first, second)["maximum_error"], 0)

    def test_extreme_weights(self):
        result = self.compute([self.row("a", 1e200, 1e100), self.row("b", -1e200, 1e100)])
        self.assertEqual(result["gradient"], [0])
