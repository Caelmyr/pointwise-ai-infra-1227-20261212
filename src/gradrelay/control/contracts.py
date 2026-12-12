from gradrelay.optimizer.service import initialize as optimizer_initialize
from gradrelay.delivery.service import initialize as ledger_initialize

MUTATIONS = ("init", "define", "ingest", "reduce", "apply", "reconcile", "transport")
READS = ("status", "read", "inspect", "export", "history", "diagnostics", "preview")

def initialized(value):
    if value is None:
        raise ValueError("initialize the training relay first")
    return value

def initial(request):
    optimizer = optimizer_initialize(request.get("parameters", [10.0]), request.get("config", {
        "learning_rate": 1.0, "momentum": 0.5, "clip_norm": 100.0}))
    return {"records": [], "definitions": [], "aggregates": {},
            "optimizer": optimizer, "ledger": ledger_initialize()}

def action_name(request):
    if not isinstance(request, dict):
        raise ValueError("request must be object")
    action = request.get("action")
    if action not in MUTATIONS + READS:
        raise ValueError("unknown action")
    return action

def required(request, name):
    if name not in request:
        raise ValueError("missing field: " + name)
    return request[name]
