from .contracts import action_name, MUTATIONS
from .engine import change, view
from gradrelay.journal.service import mutate, read, export, history

def dispatch(path, request):
    action = action_name(request)
    if action in MUTATIONS:
        expected = request.get("expected_revision")
        if expected is not None and type(expected) is not int:
            raise ValueError("expected_revision must be integer")
        return mutate(path, action, lambda state: change(state, request), expected)
    if action in ("diagnostics", "preview"):
        return inspect_relay(path, request.get("requests", []) if action == "preview" else None)
    if action == "export":
        return export(path)
    if action == "history":
        return {"commits": history(path)}
    snapshot = read(path)
    return {"revision": snapshot["revision"], "result": view(snapshot["state"], request)}

def sample_records():
    return [{"window": "w0", "sample": "a", "gradient": [2.0], "weight": 1.0},
            {"window": "w0", "sample": "b", "gradient": [4.0], "weight": 1.0},
            {"window": "w1", "sample": "c", "gradient": [1.0], "weight": 1.0}]

def bootstrap(path):
    dispatch(path, {"action": "init"})
    for sequence, members in enumerate((["a", "b"], ["c"])):
        dispatch(path, {"action": "define", "window": {"name": "w"+str(sequence),
                 "sequence": sequence, "members": members, "dimension": 1}})
    dispatch(path, {"action": "ingest", "records": sample_records()})
    receipts = []
    for window in ("w0", "w1"):
        dispatch(path, {"action": "reduce", "window": window})
        receipts.append(dispatch(path, {"action": "apply", "window": window})["result"]["receipt"])
    return receipts

def inspect_relay(path, requests=None):
    from .inspection import RelayInspection
    state = read(path)["state"]
    inspection = RelayInspection(state)
    if requests is not None:
        return inspection.preview(requests)
    return {"full": inspection.full(), "summary": inspection.summary()}
