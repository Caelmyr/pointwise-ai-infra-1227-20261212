import argparse
import json
import random
import tempfile
import time
import tracemalloc
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from gradrelay.control.service import dispatch, bootstrap, sample_records
from gradrelay.reduction.service import partition_probe, calculate
from gradrelay.journal.service import health

ROUTES = {"/healthz": "GET", "/routes": "GET", "/api/action": "POST",
          "/api/status": "GET", "/api/history": "GET", "/api/export": "GET"}

def route(path, method, url, payload=None):
    if url not in ROUTES or ROUTES[url] != method:
        return 404, {"error": "route not found"}
    try:
        if url == "/routes":
            return 200, ROUTES
        if url == "/healthz":
            return 200, health(path)
        if url == "/api/action":
            return 200, dispatch(path, payload)
        action = url.rsplit("/", 1)[-1]
        return 200, dispatch(path, {"action": action})
    except (ValueError, TypeError, KeyError, OverflowError) as error:
        return 409, {"error": str(error)}

def serve(path, port):
    class Handler(BaseHTTPRequestHandler):
        def process(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 <= length <= 4*1024*1024:
                    raise ValueError("request exceeds byte limit")
                body = json.loads(self.rfile.read(length)) if length else None
                code, result = route(path, self.command, self.path, body)
            except (ValueError, TypeError) as error:
                code, result = 400, {"error": str(error)}
            data = json.dumps(result, allow_nan=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        do_GET = process
        do_POST = process
        def log_message(self, *args):
            pass
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        server.serve_forever()

def demo():
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory)/"relay.db"
        receipts = bootstrap(path)
        again = dispatch(path, {"action": "apply", "window": "w1"})
        return {"receipts": receipts, "retry_applied": again["result"]["applied"],
                "status": dispatch(path, {"action": "status"}), "health": health(path)}

def bench(size):
    if not 1 <= size <= 100000:
        raise ValueError("bench size must be 1..100000")
    rows = [{"window": "bench", "sample": str(i), "gradient": [float(i % 17)],
             "weight": 1.0} for i in range(size)]
    definitions = [{"name": "bench", "sequence": 0, "dimension": 1,
                    "members": [str(i) for i in range(size)]}]
    tracemalloc.start()
    timings = []
    start = time.perf_counter()
    for _ in range(5):
        tick = time.perf_counter()
        result = calculate(rows, definitions, "bench")
        timings.append(time.perf_counter()-tick)
    elapsed = time.perf_counter()-start
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {"records": size, "rounds": 5, "records_per_second": size*5/elapsed,
            "p95_seconds": sorted(timings)[-1], "peak_bytes": peak,
            "gradient": result["gradient"]}

def fuzz(rounds, seed):
    if not 1 <= rounds <= 10000:
        raise ValueError("rounds must be 1..10000")
    definitions = [{"name": "w0", "sequence": 0, "dimension": 1, "members": ["a", "b"]}]
    rows = sample_records()[:2]
    rows += [rows[0], {"window": "w0", "sample": "padding", "valid": False}]
    randomizer = random.Random(seed)
    for _ in range(rounds):
        result = partition_probe(rows, definitions, "w0", randomizer.randrange(2**31))
        if not result["passed"]:
            raise ValueError("partition comparison failed")
    adjudication = reconcile_fuzz(randomizer)
    return {"passed": True, "rounds": rounds, "seed": seed,
            "reconcile_fuzz": adjudication}

def reconcile_fuzz(randomizer):
    """Randomized retain-policy adjudication on a disposable database."""
    import tempfile
    from pathlib import Path
    from gradrelay.control.service import dispatch
    path = Path(tempfile.mkdtemp())/"fuzz.db"
    dispatch(path, {"action": "init", "parameters": [10],
                    "learning_rate": 1, "momentum": .5, "clip_norm": 100})
    dispatch(path, {"action": "define",
                    "window": {"name": "w0", "sequence": 0,
                               "members": ["a", "b"], "dimension": 1}})
    base = [{"window": "w0", "sample": "a", "gradient": [2.0], "revision": 1},
            {"window": "w0", "sample": "b", "gradient": [4.0], "revision": 1}]
    # shuffled, split transport of the same logical input
    shuffled = base[:]
    randomizer.shuffle(shuffled)
    cut = randomizer.randrange(1, 2)
    dispatch(path, {"action": "ingest", "records": shuffled[:cut]})
    dispatch(path, {"action": "ingest", "records": shuffled[cut:]})
    dispatch(path, {"action": "reduce", "window": "w0"})
    receipt = dispatch(path, {"action": "apply", "window": "w0"})["result"]["receipt"]
    # random series of legal higher revisions, each reconciled (some repeated)
    events = 0
    for revision in range(2, 2+randomizer.randrange(1, 5)):
        gradient = [float(randomizer.randrange(-20, 20))]
        dispatch(path, {"action": "ingest", "records": [
            {"window": "w0", "sample": "b", "revision": revision,
             "gradient": gradient}]})
        dispatch(path, {"action": "reduce", "window": "w0"})
        first = dispatch(path, {"action": "reconcile", "window": "w0"})["result"]
        events += 1
        repeat = dispatch(path, {"action": "reconcile", "window": "w0"})["result"]
        if repeat["event_appended"] or repeat["training_steps_added"] != 0:
            raise ValueError("reconcile not idempotent")
    state = dispatch(path, {"action": "status"})["result"]
    if state["optimizer"] != receipt["after"]:
        raise ValueError("retain policy moved the published trajectory")
    if len(state["adjudication_events"]) != events or state["delivery"]["consumed"] != 1:
        raise ValueError("adjudication bookkeeping mismatch")
    read_back = dispatch(path, {"action": "read", "token": receipt["token"]})["result"]
    if read_back["status"] != "active" or read_back["receipt"]["token"] != receipt["token"]:
        raise ValueError("published token semantics changed")
    return {"events": events, "debt_windows": state["delivery"]["pending_debts"],
            "parameters": state["optimizer"]["parameters"],
            "velocity": state["optimizer"]["velocity"], "step": state["optimizer"]["step"]}

def main():
    parser = argparse.ArgumentParser(description="Gradient window training relay")
    parser.add_argument("--db", default="relay.db")
    sub = parser.add_subparsers(dest="command", required=True)
    action = sub.add_parser("action")
    action.add_argument("request", help="JSON object or @file")
    sub.add_parser("demo")
    benchmark = sub.add_parser("bench")
    benchmark.add_argument("--size", type=int, default=1000)
    probe = sub.add_parser("fuzz")
    probe.add_argument("--rounds", type=int, default=20)
    probe.add_argument("--seed", type=int, default=17)
    server = sub.add_parser("serve")
    server.add_argument("--port", type=int, default=24241)
    args = parser.parse_args()
    try:
        if args.command == "action":
            raw = Path(args.request[1:]).read_text() if args.request.startswith("@") else args.request
            result = dispatch(args.db, json.loads(raw))
        elif args.command == "demo":
            result = demo()
        elif args.command == "bench":
            result = bench(args.size)
        elif args.command == "fuzz":
            result = fuzz(args.rounds, args.seed)
        else:
            serve(args.db, args.port)
            return
        print(json.dumps(result, sort_keys=True, allow_nan=False))
    except (ValueError, TypeError, KeyError, OverflowError) as error:
        print(json.dumps({"error": str(error)}))
        raise SystemExit(2)

if __name__ == "__main__":
    main()
