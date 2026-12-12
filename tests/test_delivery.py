import copy
import unittest
from gradrelay.delivery.service import initialize, apply, lookup, audit, adopted
from gradrelay.optimizer.service import initialize as optimizer_initialize

class TestDelivery(unittest.TestCase):
    def setUp(self):
        self.definitions = [{"name": "w", "sequence": 0, "members": ["a"], "dimension": 1}]
        self.ledger = initialize()
        self.optimizer = optimizer_initialize([10], {"learning_rate": 1, "momentum": .5, "clip_norm": 100})
        self.aggregate = {"window": "w", "gradient": [3.0], "mass": 1, "count": 1, "evidence": "a"*64}

    def consume(self):
        return apply(self.definitions, self.ledger, self.optimizer, self.aggregate)

    def test_normal(self):
        ledger, optimizer, result = self.consume()
        self.assertTrue(result["applied"])
        self.assertEqual(optimizer["current"]["parameters"], [7])
        self.assertEqual(adopted(ledger, "w"), self.aggregate)

    def test_retry(self):
        ledger, optimizer, first = self.consume()
        ledger, after, second = apply(self.definitions, ledger, optimizer, self.aggregate)
        self.assertFalse(second["applied"])
        self.assertEqual(after, optimizer)
        self.assertEqual(first["receipt"], second["receipt"])

    def test_token(self):
        ledger, optimizer, result = self.consume()
        response = lookup(self.definitions, ledger, optimizer, result["receipt"]["token"])
        self.assertEqual(response["status"], "active")
        self.assertEqual(response["receipt"]["after"], optimizer["current"])

    def test_unknown_token(self):
        with self.assertRaisesRegex(ValueError, "unknown"):
            lookup(self.definitions, self.ledger, self.optimizer, "absent")

    def test_evidence_conflict(self):
        ledger, optimizer, _ = self.consume()
        with self.assertRaisesRegex(ValueError, "reconciliation"):
            apply(self.definitions, ledger, optimizer, {**self.aggregate, "evidence": "b"*64})

    def test_out_of_order(self):
        with self.assertRaisesRegex(ValueError, "order"):
            apply(self.definitions, self.ledger, self.optimizer, {**self.aggregate, "window": "later"})

    def test_checkpoint_tamper(self):
        ledger, optimizer, _ = self.consume()
        corrupt = copy.deepcopy(optimizer)
        corrupt["current"]["velocity"] = [0]
        with self.assertRaisesRegex(ValueError, "chain"):
            audit(self.definitions, ledger, corrupt)

    def test_receipt_tamper(self):
        ledger, optimizer, _ = self.consume()
        ledger["steps"][0]["after"]["step"] = 9
        with self.assertRaisesRegex(ValueError, "token"):
            audit(self.definitions, ledger, optimizer)
