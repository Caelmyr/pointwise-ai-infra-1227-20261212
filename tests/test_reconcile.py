import copy
import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from gradrelay.control.service import dispatch, bootstrap
from gradrelay.delivery.service import initialize, apply, reconcile
from gradrelay.delivery.adjudication import STRATEGY
from gradrelay.journal.service import read
from gradrelay.receipts.service import ingest
from gradrelay.reduction.service import calculate
from gradrelay.delivery.review import DeliveryReview


def window(name, sequence, members):
    return {"name": name, "sequence": sequence, "members": members, "dimension": 1}


class TestAdjudicationUnit(unittest.TestCase):
    def setUp(self):
        self.definitions = [window("w", 0, ["a", "b"])]
        self.ledger = initialize()
        from gradrelay.optimizer.service import initialize as opt_init
        self.optimizer = opt_init([10], {"learning_rate": 1, "momentum": .5, "clip_norm": 100})
        self.records, _ = ingest([], [
            {"window": "w", "sample": "a", "gradient": [2], "revision": 1},
            {"window": "w", "sample": "b", "gradient": [4], "revision": 1}])
        self.aggregate = calculate(self.records, self.definitions, "w")

    def consume(self):
        self.ledger, self.optimizer, out = apply(
            self.definitions, self.ledger, self.optimizer, self.aggregate,
            {"a": 1, "b": 1})
        return out["receipt"]

    def test_retain_keeps_trajectory_and_declares_debt(self):
        receipt = self.consume()
        records, _ = ingest(self.records, [
            {"window": "w", "sample": "b", "revision": 2, "gradient": [8]}])
        latest = calculate(records, self.definitions, "w")
        self.assertEqual(latest["gradient"], [5.0])
        ledger, result = reconcile(self.definitions, self.ledger, self.optimizer,
                                   records, "w", latest)
        self.assertEqual(result["strategy"], STRATEGY)
        self.assertEqual(result["verdict"], "trajectory_retained_debt_declared")
        self.assertEqual(result["training_steps_added"], 0)
        self.assertTrue(result["event_appended"])
        # parameters and momentum stay exactly on the original (gradient 3) step
        self.assertEqual(self.optimizer["current"]["parameters"], [7.0])
        self.assertEqual(self.optimizer["current"]["velocity"], [3.0])
        self.assertEqual(self.optimizer["current"]["step"], 1)
        # debt names both evidence sets and the published token
        debt = result["unadopted_debt"]
        self.assertEqual(debt["token"], receipt["token"])
        self.assertEqual(debt["adopted_revisions"], {"a": 1, "b": 1})
        self.assertEqual(debt["latest_revisions"], {"a": 1, "b": 2})
        self.assertEqual(ledger["debts"], [debt])

    def test_repeated_adjudication_is_idempotent(self):
        self.consume()
        records, _ = ingest(self.records, [
            {"window": "w", "sample": "b", "revision": 2, "gradient": [8]}])
        latest = calculate(records, self.definitions, "w")
        ledger, first = reconcile(self.definitions, self.ledger, self.optimizer,
                                  records, "w", latest)
        ledger, second = reconcile(self.definitions, self.ledger, self.optimizer,
                                   records, "w", latest)
        self.assertFalse(second["event_appended"])
        self.assertEqual(len(ledger["adjudication_events"]), 1)
        self.assertEqual(len(ledger["debts"]), 1)
        self.assertEqual(first["unadopted_debt"], second["unadopted_debt"])
        self.assertEqual(self.optimizer["current"]["step"], 1)

    def test_higher_revision_updates_debt_in_place(self):
        self.consume()
        records, _ = ingest(self.records, [
            {"window": "w", "sample": "b", "revision": 2, "gradient": [8]}])
        latest2 = calculate(records, self.definitions, "w")
        ledger, _ = reconcile(self.definitions, self.ledger, self.optimizer,
                              records, "w", latest2)
        records, _ = ingest(records, [
            {"window": "w", "sample": "b", "revision": 3, "gradient": [12]}])
        latest3 = calculate(records, self.definitions, "w")
        ledger, result = reconcile(self.definitions, self.ledger, self.optimizer,
                                   records, "w", latest3)
        self.assertTrue(result["event_appended"])
        self.assertEqual(len(ledger["debts"]), 1)  # replaced, not accumulated
        self.assertEqual(ledger["debts"][0]["latest_revisions"], {"a": 1, "b": 3})
        self.assertEqual(ledger["debts"][0]["adopted_revisions"], {"a": 1, "b": 1})

    def test_no_drift_declares_no_debt(self):
        self.consume()
        ledger, result = reconcile(self.definitions, self.ledger, self.optimizer,
                                   self.records, "w", self.aggregate)
        self.assertEqual(result["verdict"], "no_drift")
        self.assertIsNone(result["unadopted_debt"])
        self.assertEqual(ledger["debts"], [])
        # restating the same no-drift verdict appends no second event
        ledger, again = reconcile(self.definitions, self.ledger, self.optimizer,
                                  self.records, "w", self.aggregate)
        self.assertFalse(again["event_appended"])
        self.assertEqual(len(ledger["adjudication_events"]), 1)

    def test_unconsumed_window_updates_pending_reduction(self):
        records, _ = ingest(self.records, [
            {"window": "w", "sample": "b", "revision": 2, "gradient": [8]}])
        latest = calculate(records, self.definitions, "w")
        ledger, result = reconcile(self.definitions, self.ledger, self.optimizer,
                                   records, "w", latest)
        self.assertFalse(result["consumed"])
        self.assertEqual(result["verdict"], "pending_reduction_updated")
        self.assertIsNone(result["adopted"]["token"])
        self.assertEqual(ledger["debts"], [])
        # the refreshed pending reduction is then consumed normally
        ledger, optimizer, out = apply(self.definitions, ledger, self.optimizer,
                                       latest, {"a": 1, "b": 2})
        self.assertTrue(out["applied"])
        self.assertEqual(optimizer["current"]["parameters"], [5.0])  # p=10-mean5

    def test_unadjudicated_drift_still_rejected_at_delivery(self):
        self.consume()
        records, _ = ingest(self.records, [
            {"window": "w", "sample": "b", "revision": 2, "gradient": [8]}])
        latest = calculate(records, self.definitions, "w")
        with self.assertRaisesRegex(ValueError, "reconciliation"):
            apply(self.definitions, self.ledger, self.optimizer, latest)


class TestRetainPolicyEndToEnd(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = str(Path(self.directory.name) / "relay.db")
        self.receipts = bootstrap(self.path)
        self.token0 = self.receipts[0]["token"]
        self.token1 = self.receipts[1]["token"]

    def status(self):
        return dispatch(self.path, {"action": "status"})["result"]

    def test_baseline_trajectory(self):
        result = self.status()
        self.assertEqual(result["optimizer"]["parameters"], [4.5])
        self.assertEqual(result["optimizer"]["velocity"], [2.5])
        self.assertEqual(result["optimizer"]["step"], 2)

    def test_revision_reduce_reconcile_restart_token_and_continue(self):
        dispatch(self.path, {"action": "ingest", "records": [
            {"window": "w0", "sample": "b", "revision": 2, "gradient": [8]}]})
        reduced = dispatch(self.path, {"action": "reduce", "window": "w0"})["result"]
        self.assertEqual(reduced["gradient"], [5.0])
        # un-adjudicated re-apply is rejected
        with self.assertRaisesRegex(ValueError, "reconciliation"):
            dispatch(self.path, {"action": "apply", "window": "w0"})
        verdict = dispatch(self.path, {"action": "reconcile", "window": "w0"})["result"]
        self.assertEqual(verdict["verdict"], "trajectory_retained_debt_declared")
        self.assertEqual(verdict["adopted"]["revisions"], {"a": 1, "b": 1})
        self.assertEqual(verdict["latest_received"]["revisions"], {"a": 1, "b": 2})

        # restart: a brand new dispatch against the same database file
        status = self.status()
        self.assertEqual(status["optimizer"]["parameters"], [4.5])
        self.assertEqual(status["optimizer"]["velocity"], [2.5])
        self.assertEqual(status["delivery"]["pending_debts"], 1)
        # old tokens remain active and point at the original published results
        read0 = dispatch(self.path, {"action": "read", "token": self.token0})["result"]
        self.assertEqual(read0["status"], "active")
        self.assertEqual(read0["receipt"]["after"]["parameters"], [7.0])
        read1 = dispatch(self.path, {"action": "read", "token": self.token1})["result"]
        self.assertEqual(read1["receipt"]["after"]["parameters"], [4.5])

        # repeated apply returns the existing receipt, applied=false, no step
        retry = dispatch(self.path, {"action": "apply", "window": "w0"})["result"]
        self.assertFalse(retry["applied"])
        self.assertEqual(retry["receipt"]["token"], self.token0)
        # repeated reconcile creates no extra event/debt/step
        again = dispatch(self.path, {"action": "reconcile", "window": "w0"})["result"]
        self.assertFalse(again["event_appended"])
        self.assertEqual(self.status()["delivery"]["consumed"], 2)

        # a new window continues from the adjudicated (unchanged) momentum
        dispatch(self.path, {"action": "define",
                             "window": window("w2", 2, ["d"])})
        dispatch(self.path, {"action": "ingest", "records": [
            {"window": "w2", "sample": "d", "gradient": [0], "revision": 1}]})
        dispatch(self.path, {"action": "reduce", "window": "w2"})
        receipt = dispatch(self.path, {"action": "apply", "window": "w2"})["result"]["receipt"]
        self.assertEqual(receipt["after"],
                         {"parameters": [3.25], "velocity": [1.25], "step": 3})

    def test_revision_when_only_first_window_consumed(self):
        path = str(Path(self.directory.name) / "onlyw0.db")
        dispatch(path, {"action": "init"})
        dispatch(path, {"action": "define", "window": window("w0", 0, ["a", "b"])})
        dispatch(path, {"action": "define", "window": window("w1", 1, ["c"])})
        dispatch(path, {"action": "ingest", "records": [
            {"window": "w0", "sample": "a", "gradient": [2]},
            {"window": "w0", "sample": "b", "gradient": [4]}]})
        dispatch(path, {"action": "reduce", "window": "w0"})
        token = dispatch(path, {"action": "apply", "window": "w0"})["result"]["receipt"]["token"]
        dispatch(path, {"action": "ingest", "records": [
            {"window": "w0", "sample": "b", "revision": 2, "gradient": [8]}]})
        verdict = dispatch(path, {"action": "reconcile", "window": "w0"})["result"]
        self.assertTrue(verdict["consumed"])
        self.assertEqual(verdict["unadopted_debt"]["token"], token)
        # subsequent untouched window still consumes on its own evidence
        dispatch(path, {"action": "ingest", "records": [
            {"window": "w1", "sample": "c", "gradient": [1]}]})
        dispatch(path, {"action": "reduce", "window": "w1"})
        receipt = dispatch(path, {"action": "apply", "window": "w1"})["result"]["receipt"]
        self.assertEqual(receipt["after"]["step"], 2)
        self.assertEqual(receipt["before"]["parameters"], [7.0])

    def test_diagnostics_accounts_align_evidence_with_trajectory(self):
        dispatch(self.path, {"action": "ingest", "records": [
            {"window": "w0", "sample": "b", "revision": 2, "gradient": [8]}]})
        dispatch(self.path, {"action": "reconcile", "window": "w0"})
        state = read(self.path)["state"]
        accounts = DeliveryReview(state).evidence_accounts()
        w0 = next(a for a in accounts["accounts"] if a["window"] == "w0")
        self.assertTrue(w0["drift"])
        self.assertEqual(w0["adopted"]["revisions"], {"a": 1, "b": 1})
        self.assertEqual(w0["latest_received"]["revisions"], {"a": 1, "b": 2})
        self.assertIsNotNone(w0["declared_debt"])
        # numeric trajectory still independently verifies
        full = dispatch(self.path, {"action": "diagnostics"})["full"]
        self.assertTrue(full["delivery"]["valid"])
        self.assertEqual(full["delivery"]["obligations"]["unresolved"], [])

    def test_failed_reconcile_is_atomic(self):
        dispatch(self.path, {"action": "ingest", "records": [
            {"window": "w0", "sample": "b", "revision": 2, "gradient": [8]}]})
        snapshot = read(self.path)
        state = copy.deepcopy(snapshot["state"])
        state["optimizer"]["current"]["velocity"] = [999.0]  # break chain
        from gradrelay.journal.store import Store
        from gradrelay.journal.contracts import envelope
        with Store(self.path) as store:
            with store.transaction():
                store.connection.execute(
                    "UPDATE checkpoint SET payload=? WHERE id=1",
                    (json.dumps(envelope(snapshot["revision"], state),
                                sort_keys=True, separators=(",", ":")),))
        with self.assertRaisesRegex(ValueError, "chain"):
            dispatch(self.path, {"action": "reconcile", "window": "w0"})
        after = read(self.path)
        self.assertEqual(after["state"]["ledger"]["debts"], [])
        self.assertEqual(after["state"]["ledger"]["adjudications"], {})
        self.assertEqual(after["revision"], snapshot["revision"])

    def test_stale_cas_and_illegal_inputs_rejected(self):
        dispatch(self.path, {"action": "ingest", "records": [
            {"window": "w0", "sample": "b", "revision": 2, "gradient": [8]}]})
        with self.assertRaisesRegex(ValueError, "stale"):
            dispatch(self.path, {"action": "reconcile", "window": "w0",
                                 "expected_revision": 0})
        with self.assertRaisesRegex(ValueError, "dimension"):
            dispatch(self.path, {"action": "ingest", "records": [
                {"window": "w0", "sample": "a", "revision": 2, "gradient": [1, 2]}]})
        with self.assertRaisesRegex(ValueError, "conflicting"):
            dispatch(self.path, {"action": "ingest", "records": [
                {"window": "w0", "sample": "a", "revision": 1, "gradient": [99]}]})
        with self.assertRaisesRegex(ValueError, "unknown"):
            dispatch(self.path, {"action": "read", "token": "missing"})

    def test_http_action_endpoint(self):
        from http.server import ThreadingHTTPServer
        from gradrelay.__main__ import route
        server_path = str(Path(self.directory.name) / "http.db")

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length)) if length else None
                code, result = route(server_path, "POST", "/api/action", payload)
                data = json.dumps(result).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        port = httpd.server_address[1]

        def post(payload):
            conn = HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("POST", "/api/action", body=json.dumps(payload),
                         headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            return response.status, json.loads(response.read())

        code, body = post({"action": "init", "parameters": [10],
                           "learning_rate": 1, "momentum": .5, "clip_norm": 100})
        self.assertEqual(code, 200)
        code, body = post({"action": "define", "window": window("w0", 0, ["a", "b"])})
        self.assertEqual(code, 200)
        code, body = post({"action": "ingest", "records": [
            {"window": "w0", "sample": "a", "gradient": [2]},
            {"window": "w0", "sample": "b", "gradient": [4]}]})
        self.assertEqual(code, 200)
        post({"action": "reduce", "window": "w0"})
        receipt = post({"action": "apply", "window": "w0"})[1]["result"]["receipt"]
        post({"action": "ingest", "records": [
            {"window": "w0", "sample": "b", "revision": 2, "gradient": [8]}]})
        code, body = post({"action": "reconcile", "window": "w0"})
        self.assertEqual(code, 200)
        self.assertEqual(body["result"]["verdict"], "trajectory_retained_debt_declared")
        code, body = post({"action": "read", "token": receipt["token"]})
        self.assertEqual(body["result"]["status"], "active")
        self.assertEqual(body["result"]["receipt"]["after"]["parameters"], [7.0])


class TestWeightedEvidenceAlignment(unittest.TestCase):
    def test_microbatch_padding_resend_identical(self):
        definitions = [window("w", 0, ["a", "b"])]
        rows = [{"window": "w", "sample": "a", "gradient": [2], "weight": 3},
                {"window": "w", "sample": "b", "gradient": [10], "weight": 1}]
        one, _ = ingest([], rows)
        split, _ = ingest([], rows[:1])
        split, _ = ingest(split, rows[1:])
        direct = calculate(one, definitions, "w")
        via_batches = calculate(split, definitions, "w")
        # identical logical inputs arriving split vs combined: same reduction
        # and identical evidence fingerprint regardless of transport cutting
        self.assertEqual(via_batches["gradient"], [4.0])
        self.assertEqual(via_batches["mass"], 4.0)
        self.assertEqual(via_batches["count"], 2)
        self.assertEqual(via_batches["evidence"], direct["evidence"])
        self.assertLess(abs(via_batches["gradient"][0]-direct["gradient"][0]), 1e-12)
        # invalid padding and a resend of a must not move the weighted result;
        # padding does add a masked logical member, hence a distinct fingerprint
        padded, _ = ingest(split, [{"window": "w", "sample": "pad", "valid": False},
                                   rows[0]])
        via_padding = calculate(padded, definitions, "w")
        self.assertEqual(via_padding["gradient"], [4.0])
        self.assertEqual(via_padding["mass"], 4.0)
        self.assertEqual(via_padding["count"], 2)
        self.assertNotEqual(via_padding["evidence"], direct["evidence"])
        # repeated identical delivery keeps everything stable
        again, _ = ingest(padded, rows)
        self.assertEqual(calculate(again, definitions, "w"), via_padding)


if __name__ == "__main__":
    unittest.main()
