import unittest
from gradrelay.optimizer.service import initialize, step, recompute, movement, validate

class TestOptimizer(unittest.TestCase):
    def init(self, **changes):
        return initialize([10.0], {"learning_rate": 1.0, "momentum": 0.5, "clip_norm": 100, **changes})

    def test_two_steps(self):
        value, _ = step(self.init(), [3])
        value, _ = step(value, [1])
        self.assertEqual(value["current"], {"parameters": [4.5], "velocity": [2.5], "step": 2})

    def test_clip(self):
        value, diagnostic = step(self.init(clip_norm=2), [10])
        self.assertEqual(value["current"]["parameters"], [8])
        self.assertEqual(diagnostic["scale"], .2)

    def test_zero(self):
        value, diagnostic = step(self.init(), [0])
        self.assertEqual(value["current"]["parameters"], [10])
        self.assertEqual(diagnostic["scale"], 1)

    def test_replay(self):
        value, transitions = recompute(self.init(), [{"window": "w0", "gradient": [5]}, {"window": "w1", "gradient": [1]}])
        self.assertEqual(value["current"]["parameters"], [1.5])
        self.assertEqual(value["current"]["velocity"], [3.5])
        self.assertEqual(len(transitions), 2)

    def test_config(self):
        for config in ({"momentum": 1}, {"learning_rate": -1}, {"clip_norm": 0}):
            with self.subTest(config=config), self.assertRaises(ValueError):
                self.init(**config)

    def test_dimension(self):
        with self.assertRaises(ValueError):
            step(self.init(), [1, 2])

    def test_immutable_input(self):
        original = self.init()
        updated, _ = step(original, [3])
        self.assertEqual(original["current"]["step"], 0)
        self.assertEqual(movement(updated), [-3])
        self.assertEqual(len(validate(updated)), 64)

    def test_global_norm(self):
        value = initialize([0, 0], {"learning_rate": 1, "momentum": 0, "clip_norm": 5})
        updated, _ = step(value, [6, 8])
        self.assertEqual(updated["current"]["parameters"], [-3, -4])
