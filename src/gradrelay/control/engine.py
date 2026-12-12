from .contracts import initialized, initial, required
from gradrelay.receipts.service import ingest, evidence, inspect
from gradrelay.receipts.service import transport_receive
from gradrelay.windows.service import define, manifest
from gradrelay.reduction.service import calculate
from gradrelay.delivery.service import apply, lookup, status
from gradrelay.delivery.service import reconcile as delivery_reconcile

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
        # Record the exact per-sample revisions backing the adopted evidence so
        # later adjudication can name adopted vs latest evidence precisely.
        revisions = evidence(state["records"], name)["revisions"]
        # Only a retain-policy adjudication may legitimize re-presenting newer
        # evidence for an already consumed window; the delivery layer still
        # rejects un-adjudicated drift transactionally.
        retained = name in state["ledger"]["adjudications"]
        state["ledger"], state["optimizer"], result = apply(
            state["definitions"], state["ledger"], state["optimizer"],
            state["aggregates"][name], revisions, retained)
    elif action == "reconcile":
        name = required(request, "window")
        # Recompute from the immutable catalog so the verdict always reflects
        # the latest legal revisions and cannot be driven by a stale aggregate.
        aggregate = calculate(state["records"], state["definitions"], name)
        state["aggregates"][name] = aggregate
        state["ledger"], result = delivery_reconcile(
            state["definitions"], state["ledger"], state["optimizer"],
            state["records"], name, aggregate)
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
            "plan": manifest(state["definitions"]), "aggregates": state["aggregates"],
            "adjudications": state["ledger"]["adjudications"],
            "evidence_debts": state["ledger"]["debts"],
            "adjudication_events": state["ledger"]["adjudication_events"]}
