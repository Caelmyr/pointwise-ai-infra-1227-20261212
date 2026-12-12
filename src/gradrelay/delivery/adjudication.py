"""Post-consumption revision adjudication under the retain-trajectory policy.

Policy (the only strategy implemented by this relay): a window that has already
been consumed keeps its published training step forever.  A later, legal higher
revision is *archived and reduced* but never silently adopted; instead the
adjudication records the divergence as explicit evidence debt.  Parameters and
momentum therefore remain exactly what the adopted (older) evidence produced,
and every published token stays readable with its original result.

Unconsumed windows have no trajectory to protect: adjudication simply refreshes
their pending reduction so the next ``apply`` consumes the latest evidence.

All structures live inside the single JSON checkpoint, so an adjudication is
atomic with the rest of the state and survives process restarts.
"""

STRATEGY = "retain_trajectory_with_evidence_debt"


def consumed_step(ledger, window):
    for row in ledger["steps"]:
        if row["window"] == window:
            return row
    return None


def _adopted_revisions(step, records, window):
    if step is not None and step.get("revisions"):
        return dict(step["revisions"])
    # Legacy receipts predate the revisions field: recover membership from the
    # current catalog. This is best effort and only used for readability.
    from gradrelay.receipts.service import evidence
    return dict(evidence(records, window)["revisions"])


def adjudicate(ledger, window, latest_aggregate, latest_revisions, records):
    """Apply the retain policy to one window inside a single transaction.

    Returns the mutated ledger together with a fully explicit result object.
    Re-adjudicating the exact same evidence set is idempotent: it never adds an
    extra training step, trajectory, event or debt, and returns the existing
    verdict and debt declaration.
    """
    latest_fingerprint = latest_aggregate["evidence"]
    step = consumed_step(ledger, window)
    before_event_count = len(ledger["adjudication_events"])
    previous = ledger["adjudications"].get(window)

    if step is None:
        # No published trajectory yet: latest evidence may freely replace the
        # pending reduction. Nothing is consumed, nothing is owed.
        ledger["adjudications"][window] = {
            "window": window, "consumed": False, "strategy": STRATEGY,
            "adopted_fingerprint": latest_fingerprint,
            "latest_fingerprint": latest_fingerprint,
            "adopted_revisions": dict(sorted(latest_revisions.items())),
            "latest_revisions": dict(sorted(latest_revisions.items())),
            "drift": False, "debt_window": None}
        verdict = "pending_reduction_updated"
        adopted_fingerprint = latest_fingerprint
        adopted_revisions = dict(sorted(latest_revisions.items()))
    else:
        adopted_fingerprint = step["evidence"]
        adopted_revisions = _adopted_revisions(step, records, window)
        if adopted_fingerprint == latest_fingerprint:
            # Evidence already matches the published step: declare no debt and
            # clear any obsolete declaration for this window.
            ledger["debts"] = [row for row in ledger["debts"] if row["window"] != window]
            ledger["adjudications"][window] = {
                "window": window, "consumed": True, "strategy": STRATEGY,
                "adopted_fingerprint": adopted_fingerprint,
                "latest_fingerprint": latest_fingerprint,
                "adopted_revisions": dict(sorted(adopted_revisions.items())),
                "latest_revisions": dict(sorted(latest_revisions.items())),
                "drift": False, "debt_window": None}
            verdict = "no_drift"
        else:
            # Retain policy: keep the published step, declare the un-adopted
            # higher revision as evidence debt keyed to the diverging window.
            ledger["debts"] = [row for row in ledger["debts"] if row["window"] != window]
            ledger["debts"].append({
                "window": window, "reason": "preserved_trajectory",
                "strategy": STRATEGY,
                "adopted_fingerprint": adopted_fingerprint,
                "latest_fingerprint": latest_fingerprint,
                "adopted_revisions": dict(sorted(adopted_revisions.items())),
                "latest_revisions": dict(sorted(latest_revisions.items())),
                "token": step["token"], "trajectory": step["trajectory"],
                "step": step["after"]["step"]})
            ledger["adjudications"][window] = {
                "window": window, "consumed": True, "strategy": STRATEGY,
                "adopted_fingerprint": adopted_fingerprint,
                "latest_fingerprint": latest_fingerprint,
                "adopted_revisions": dict(sorted(adopted_revisions.items())),
                "latest_revisions": dict(sorted(latest_revisions.items())),
                "drift": True, "debt_window": window}
            verdict = "trajectory_retained_debt_declared"

    declaration = ledger["adjudications"][window]

    # Idempotency: a repeated adjudication over the already-ruled evidence only
    # restates the verdict and never appends another event or debt.
    if previous is None or previous["latest_fingerprint"] != latest_fingerprint \
            or previous["adopted_fingerprint"] != adopted_fingerprint:
        ledger["adjudication_events"].append({
            "window": window, "verdict": verdict, "strategy": STRATEGY,
            "consumed": step is not None,
            "adopted_fingerprint": adopted_fingerprint,
            "latest_fingerprint": latest_fingerprint,
            "adopted_revisions": declaration["adopted_revisions"],
            "latest_revisions": declaration["latest_revisions"]})

    result = {
        "window": window, "strategy": STRATEGY, "verdict": verdict,
        "consumed": step is not None,
        "affected_windows": [window],
        "adopted": {
            "fingerprint": adopted_fingerprint,
            "revisions": declaration["adopted_revisions"],
            "token": step["token"] if step is not None else None,
            "step": step["after"]["step"] if step is not None else None},
        "latest_received": {
            "fingerprint": latest_fingerprint,
            "revisions": dict(sorted(latest_revisions.items())),
            "aggregate": latest_aggregate},
        "unadopted_debt": next((row for row in ledger["debts"]
                                if row["window"] == window), None),
        "event_appended": len(ledger["adjudication_events"]) > before_event_count,
        "training_steps_added": 0}
    return ledger, result
