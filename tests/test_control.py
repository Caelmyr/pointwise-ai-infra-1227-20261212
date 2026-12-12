import tempfile
import unittest
from pathlib import Path
from gradrelay.control.service import dispatch, bootstrap
from gradrelay.__main__ import route, demo

class TestControl(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)/"relay.db"

    def test_normal_chain(self):
        receipts = bootstrap(self.path)
        result = dispatch(self.path, {"action": "status"})["result"]
        self.assertEqual(result["optimizer"]["parameters"], [4.5])
        self.assertEqual(result["delivery"]["consumed"], 2)
        self.assertEqual(len(receipts), 2)

    def test_restart_read(self):
        receipts = bootstrap(self.path)
        result = dispatch(str(self.path), {"action": "read", "token": receipts[0]["token"]})["result"]
        self.assertEqual(result["receipt"]["after"]["parameters"], [7])

    def test_revision_cas(self):
        dispatch(self.path, {"action": "init"})
        with self.assertRaisesRegex(ValueError, "stale"):
            dispatch(self.path, {"action": "ingest", "records": [], "expected_revision": -1})
        self.assertEqual(dispatch(self.path, {"action": "status"})["revision"], 0)

    def test_route_health(self):
        code, result = route(self.path, "GET", "/healthz")
        self.assertEqual(code, 200)
        self.assertEqual(result["sqlite"], "ok")

    def test_route_actions(self):
        code, result = route(self.path, "POST", "/api/action", {"action": "init"})
        self.assertEqual(code, 200)
        code, result = route(self.path, "GET", "/api/status")
        self.assertEqual(code, 200)
        self.assertEqual(result["result"]["optimizer"]["step"], 0)

    def test_route_bad(self):
        self.assertEqual(route(self.path, "GET", "/missing")[0], 404)
        self.assertEqual(route(self.path, "POST", "/api/action", {"action": "absent"})[0], 409)

    def test_empty_rejected(self):
        with self.assertRaisesRegex(ValueError, "initialize"):
            dispatch(self.path, {"action": "status"})

    def test_demo(self):
        result = demo()
        self.assertFalse(result["retry_applied"])
        self.assertEqual(result["health"]["sqlite"], "ok")

import copy
import tempfile
import unittest
from pathlib import Path
from gradrelay.control.service import bootstrap, dispatch, inspect_relay
from gradrelay.receipts.service import transport_seal, transport_receive, ingest
from gradrelay.windows.coverage import Coverage
from gradrelay.reduction.service import diagnostics
from gradrelay.reduction.diagnostics import GradientDiagnostics
from gradrelay.optimizer.verification import TrajectoryVerifier
from gradrelay.journal.service import read, export, inspect_checkpoint
from gradrelay.journal.inspection import CheckpointInspection
from gradrelay.delivery.review import DeliveryReview
from gradrelay.control.inspection import RelayInspection

class TestInspections(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)/"relay.db"
        self.receipts = bootstrap(self.path)
        self.state = read(self.path)["state"]

    def test_transport_contract(self):
        rows = [{"window": "w0", "sample": "a", "gradient": [2]}]
        batch = transport_seal("worker", 0, rows)
        records, seen, first = transport_receive([], {}, [batch])
        self.assertEqual(first["accepted_batches"], 1)
        self.assertEqual(first["repeated_batches"], 0)
        records, seen, second = transport_receive(records, seen, [batch])
        self.assertEqual(second["accepted_batches"], 0)
        self.assertEqual(second["repeated_batches"], 1)
        self.assertEqual(len(records), 1)
        changed = transport_seal("worker", 0, [{**rows[0], "gradient": [3]}])
        with self.assertRaisesRegex(ValueError, "serial reused"):
            transport_receive(records, seen, [changed])
        corrupt = copy.deepcopy(batch)
        corrupt["digest"] = "bad"
        with self.assertRaisesRegex(ValueError, "checksum"):
            transport_receive([], {}, [corrupt])
        for sender, serial in (("", 0), ("worker", -1), ("worker", True)):
            with self.subTest(sender=sender, serial=serial), self.assertRaises(ValueError):
                transport_seal(sender, serial, rows)
        before = read(self.path)
        reply = dispatch(self.path, {"action": "transport", "batches": [batch]})
        self.assertEqual(reply["result"]["accepted_batches"], 1)
        reply = dispatch(self.path, {"action": "transport", "batches": [batch]})
        self.assertEqual(reply["result"]["repeated_batches"], 1)
        self.assertEqual(read(self.path)["state"]["records"], before["state"]["records"])
        with self.assertRaises(ValueError):
            transport_receive([], {}, {})

    def test_coverage_frontier(self):
        probe = Coverage(self.state["definitions"], self.state["records"])
        report = probe.report()
        self.assertEqual([row["window"] for row in report], ["w0", "w1"])
        self.assertTrue(all(row["ready"] for row in report))
        self.assertEqual(probe.ready_prefix()["ready"], ["w0", "w1"])
        self.assertEqual(probe.ready_prefix(["w0"])["ready"], ["w1"])
        self.assertEqual(probe.pending_members(), {})
        self.assertEqual(probe.unknown_windows(), [])
        frontier = probe.revision_frontier()
        self.assertEqual(probe.compare_frontier(frontier), [])
        rows, _ = ingest(self.state["records"], [{"window": "w0", "sample": "b", "revision": 2, "gradient": [8]}])
        changed = Coverage(self.state["definitions"], rows)
        self.assertEqual(changed.compare_frontier(frontier), [{"window": "w0", "sample": "b", "before": 1, "after": 2}])
        self.assertTrue(probe.validate_training_dimension(1))
        with self.assertRaisesRegex(ValueError, "dimension"):
            probe.validate_training_dimension(2)
        missing = Coverage(self.state["definitions"], rows[:1])
        self.assertEqual(missing.ready_prefix()["blocked_at"], "w0")
        self.assertEqual(missing.pending_members()["w0"], ["b"])
        unknown = copy.deepcopy(rows)
        unknown.append({"window": "other", "sample": "x", "revision": 1,
                        "gradient": [1], "weight": 1, "valid": True})
        self.assertEqual(Coverage(self.state["definitions"], unknown).unknown_windows(), ["other"])

    def test_gradient_diagnostics(self):
        rows, _ = ingest([], [{"window": "w", "sample": "a", "gradient": [2], "weight": 3},
                              {"window": "w", "sample": "b", "gradient": [10], "weight": 1}])
        result = diagnostics(rows, "w", [["a"], ["b"]])
        self.assertEqual(result["mean"], [4])
        self.assertEqual(result["mass"], 4)
        self.assertAlmostEqual(result["effective_samples"], 1.6)
        self.assertEqual(result["retained_fraction"], [1])
        self.assertEqual(result["partition_bias"]["transport_average"], [6])
        self.assertEqual(result["partition_bias"]["maximum_error"], 2)
        probe = GradientDiagnostics(rows, "w")
        self.assertEqual(probe.leave_one_out("a")["gradient"], [10])
        self.assertEqual(probe.leave_one_out("b")["mass"], 3)
        with self.assertRaisesRegex(ValueError, "unknown"):
            probe.leave_one_out("missing")
        for groups in ([["a"], ["a", "b"]], [["a"]], [["missing"]]):
            with self.subTest(groups=groups), self.assertRaises(ValueError):
                probe.compare_batch_means(groups)
        one = GradientDiagnostics(rows[:1], "w")
        self.assertFalse(one.leave_one_out("a")["available"])
        with self.assertRaisesRegex(ValueError, "no gradient"):
            GradientDiagnostics([], "w")
        cancellation, _ = ingest([], [{"window": "x", "sample": "a", "gradient": [1e20]},
                                      {"window": "x", "sample": "b", "gradient": [-1e20]}])
        self.assertEqual(diagnostics(cancellation, "x")["retained_fraction"], [0])

    def test_trajectory_verifier(self):
        probe = TrajectoryVerifier(self.state["optimizer"])
        report = probe.verify(self.state["ledger"]["steps"])
        self.assertTrue(report["valid"])
        self.assertEqual(report["steps"], 2)
        self.assertEqual(report["recomputed"]["velocity"], [2.5])
        comparison = probe.compare(self.state["optimizer"]["current"])
        self.assertEqual(comparison["parameter_distance"], 0)
        self.assertEqual(comparison["velocity_distance"], 0)
        self.assertEqual(comparison["step_difference"], 0)
        projection = probe.projection([[0], [0]])
        self.assertEqual(projection[0]["state"]["parameters"], [3.25])
        self.assertEqual(projection[1]["state"]["velocity"], [.625])
        self.assertEqual(self.state["optimizer"]["current"]["step"], 2)
        sensitivity = probe.sensitivity([1], [3])
        self.assertEqual(sensitivity["parameter_delta"], [-2])
        self.assertEqual(sensitivity["velocity_delta"], [2])
        clip = probe.explain_clipping([200])
        self.assertEqual(clip["clipped_gradient"], [100])
        self.assertEqual(clip["applied_scale"], .5)
        tampered = copy.deepcopy(self.state["ledger"]["steps"])
        tampered[1]["aggregate"]["gradient"] = [3]
        bad = probe.verify(tampered)
        self.assertFalse(bad["valid"])
        self.assertIn("optimizer_transition", [row["reason"] for row in bad["errors"]])
        self.assertIn("head_state", [row["reason"] for row in bad["errors"]])

    def test_checkpoint_inspection(self):
        probe = CheckpointInspection(self.path)
        result = probe.verify()
        self.assertTrue(result["valid"])
        self.assertEqual(result["commit_count"], 8)
        backup = export(self.path)
        self.assertTrue(probe.compare(backup)["same"])
        self.assertIn('"checksum"', probe.export_text())
        self.assertEqual(probe.action_counts()["apply"], 2)
        self.assertTrue(probe.assert_revision(7)["matches"])
        with self.assertRaises(ValueError):
            probe.assert_revision(6)
        self.assertGreater(probe.storage_size()["used_bytes"], 0)
        self.assertTrue(inspect_checkpoint(self.path)["verification"]["valid"])
        empty = CheckpointInspection(Path(self.directory.name)/"empty.db")
        self.assertFalse(empty.compare(backup)["same"])
        self.assertTrue(empty.verify()["valid"])
        self.assertEqual(empty.action_counts(), {})
        from gradrelay.journal.store import Store
        with Store(self.path) as store:
            store.connection.execute("DELETE FROM commits WHERE revision=2")
        invalid = probe.verify()
        self.assertFalse(invalid["valid"])
        self.assertIn("commit history has gap", invalid["issues"])

    def test_delivery_review(self):
        probe = DeliveryReview(self.state)
        self.assertTrue(probe.verify()["valid"])
        self.assertEqual(probe.evidence_drift(), [])
        self.assertEqual(len(probe.published()), 2)
        first, second = self.receipts
        self.assertEqual(probe.find_step(1)["receipt"]["token"], first["token"])
        trace = probe.trace(first["token"])
        self.assertIsNone(trace["predecessor"])
        self.assertEqual(trace["successor"], second["token"])
        self.assertEqual(probe.trace(second["token"])["predecessor"], first["token"])
        self.assertEqual(probe.obligations()["unresolved"], [])
        self.assertEqual(probe.debt_for("w0"), [])
        for step in (0, 3, True):
            with self.subTest(step=step), self.assertRaises(ValueError):
                probe.find_step(step)
        rows, _ = ingest(self.state["records"], [{"window": "w0", "sample": "b", "revision": 2, "gradient": [8]}])
        changed = copy.deepcopy(self.state)
        changed["records"] = rows
        review = DeliveryReview(changed)
        self.assertTrue(review.verify()["valid"])
        self.assertEqual(len(review.evidence_drift()), 1)
        self.assertEqual(review.obligations()["unresolved"][0]["window"], "w0")
        changed["ledger"]["debts"].append({"window": "w0", "reason": "preserved"})
        self.assertEqual(DeliveryReview(changed).obligations()["unresolved"], [])
        self.assertEqual(DeliveryReview(changed).debt_for("w0")[0]["reason"], "preserved")

    def test_control_preview(self):
        probe = RelayInspection(self.state)
        full = probe.full()
        self.assertTrue(full["delivery"]["valid"])
        self.assertEqual(full["record_revisions"], 3)
        self.assertTrue(probe.summary()["numeric_chain_valid"])
        before = copy.deepcopy(self.state)
        result = probe.preview([{"action": "apply", "window": "w1"}])
        self.assertTrue(result["valid"])
        self.assertFalse(result["committed"])
        self.assertFalse(result["outcomes"][0]["result"]["applied"])
        self.assertEqual(self.state, before)
        failed = probe.preview([{"action": "reduce", "window": "missing"}])
        self.assertFalse(failed["valid"])
        self.assertEqual(self.state, before)
        with self.assertRaises(ValueError):
            probe.preview({})
        with self.assertRaises(ValueError):
            RelayInspection(None)
        self.assertEqual(probe.stale_aggregates(), [])
        changed = {"window": "w0", "sample": "b", "revision": 2, "gradient": [8]}
        batch = transport_seal("worker", 1, [changed])
        preview = probe.transport_preview([batch])
        self.assertEqual(preview["transport"]["accepted_batches"], 1)
        self.assertEqual(len(preview["inspection"]["delivery"]["drift"]), 1)
        self.assertEqual(self.state, before)
        dispatch(self.path, {"action": "ingest", "records": [changed]})
        inspection = inspect_relay(self.path)
        self.assertEqual(inspection["summary"]["stale_aggregates"][0]["window"], "w0")
        self.assertTrue(dispatch(self.path, {"action": "diagnostics"})["full"]["delivery"]["valid"])
        self.assertTrue(dispatch(self.path, {"action": "preview", "requests": []})["valid"])
