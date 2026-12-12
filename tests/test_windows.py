import unittest
from gradrelay.windows.service import define, check, ordered, next_window, suffix, manifest, validate_consumed

class TestWindows(unittest.TestCase):
    def definition(self, **changes):
        return {"name": "w", "sequence": 0, "members": ["a", "b"], "dimension": 1, **changes}

    def test_define_idempotent(self):
        definitions, first = define([], self.definition())
        same, second = define(definitions, self.definition())
        self.assertEqual(same, definitions)
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])

    def test_order(self):
        definitions, _ = define([], self.definition(name="later", sequence=10))
        definitions, _ = define(definitions, self.definition())
        self.assertEqual([x["name"] for x in ordered(definitions)], ["w", "later"])
        self.assertEqual(next_window(definitions, ["w"]), "later")
        self.assertEqual(suffix(definitions, "later"), ["later"])

    def test_sequence_collision(self):
        definitions, _ = define([], self.definition())
        with self.assertRaises(ValueError):
            define(definitions, self.definition(name="other"))

    def test_immutable(self):
        definitions, _ = define([], self.definition())
        with self.assertRaises(ValueError):
            define(definitions, self.definition(members=["a"]))

    def test_missing(self):
        definitions, _ = define([], self.definition())
        result = check(definitions, "w", [{"sample": "a", "valid": True, "gradient": [1]}])
        self.assertFalse(result["ready"])
        self.assertEqual(result["missing"], ["b"])

    def test_extra(self):
        definitions, _ = define([], self.definition())
        with self.assertRaisesRegex(ValueError, "unplanned"):
            check(definitions, "w", [{"sample": "x", "valid": True, "gradient": [1]}])

    def test_bad_members(self):
        for members in ([], ["a", "a"], [1]):
            with self.subTest(members=members), self.assertRaises(ValueError):
                define([], self.definition(members=members))

    def test_consumed_prefix(self):
        definitions, _ = define([], self.definition())
        self.assertTrue(validate_consumed(definitions, ["w"]))
        with self.assertRaises(ValueError):
            validate_consumed(definitions, ["missing"])
        self.assertEqual(manifest(definitions)["samples"], 2)
