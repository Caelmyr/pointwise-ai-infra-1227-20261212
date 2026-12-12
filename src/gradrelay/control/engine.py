from .contracts import initialized, initial, required
from gradrelay.receipts.service import ingest, inspect, transport_receive
from gradrelay.windows.service import define, manifest
from gradrelay.reduction.service import calculate
from gradrelay.delivery.service import apply, lookup, status

def change(state, request):
    action = request["action"]
    if action == "init":
        if state is not None:
            raise ValueError("training already initialized")
        return initial(request), {"initialized": True}
    state = initialized(state)
    if action == "define":
        state["definitions"], result = define(state["definitions"], required(request, "window"))
    elif action == "ingest":
        state["records"], result = ingest(state["records"], required(request, "records"))
    elif action == "transport":
        state["records"], state["transport"], result = transport_receive(
            state["records"], state.get("transport", {}), required(request, "batches"))
    elif action == "reduce":
        name = required(request, "window")
        result = calculate(state["records"], state["definitions"], name)
        state["aggregates"][name] = result
    elif action == "apply":
        name = required(request, "window")
        if name not in state["aggregates"]:
            raise ValueError("reduce window before consumption")
        state["ledger"], state["optimizer"], result = apply(
            state["definitions"], state["ledger"], state["optimizer"], state["aggregates"][name])
    elif action == "reconcile":
        raise ValueError("post-consumption reconciliation not available")
    else:
        raise ValueError("not a mutation")
    return state, result

def view(state, request):
    state = initialized(state)
    if request["action"] == "read":
        return lookup(state["definitions"], state["ledger"], state["optimizer"], required(request, "token"))
    if request["action"] == "inspect":
        return inspect(state["records"], required(request, "window"), request.get("sample"))
    return {"optimizer": state["optimizer"]["current"],
            "delivery": status(state["definitions"], state["ledger"], state["optimizer"]),
            "plan": manifest(state["definitions"]), "aggregates": state["aggregates"]}
