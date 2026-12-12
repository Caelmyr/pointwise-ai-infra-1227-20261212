from .consumer import Consumer
from .contracts import empty_ledger
from .adjudication import adjudicate

def initialize():
    return empty_ledger()

def apply(definitions, ledger, optimizer, aggregate, revisions=None, allow_retained_drift=False):
    consumer = Consumer(definitions, ledger, optimizer, allow_retained_drift)
    consumer.verify_chain()
    row, changed = consumer.apply(aggregate, revisions)
    consumer.verify_chain()
    return consumer.ledger, consumer.optimizer, {"applied": changed, "receipt": row}

def reconcile(definitions, ledger, optimizer, records, window, aggregate):
    # Constructing the Consumer validates the ledger and the consumed plan
    # prefix; verify_chain checks the parameter/momentum checkpoint chain. Any
    # failure raises before the adjudication mutates the ledger, keeping the
    # whole action transactional.
    consumer = Consumer(definitions, ledger, optimizer)
    consumer.verify_chain()
    from gradrelay.receipts.service import evidence
    latest = evidence(records, window)
    ledger, result = adjudicate(consumer.ledger, window, aggregate,
                                latest["revisions"], records)
    return ledger, result

def lookup(definitions, ledger, optimizer, token):
    consumer = Consumer(definitions, ledger, optimizer)
    consumer.verify_chain()
    return consumer.lookup(token)

def status(definitions, ledger, optimizer):
    consumer = Consumer(definitions, ledger, optimizer)
    consumer.verify_chain()
    return consumer.head()

def audit(definitions, ledger, optimizer):
    consumer = Consumer(definitions, ledger, optimizer)
    consumer.verify_chain()
    return {"valid": True, "head": consumer.head(),
            "windows": [row["window"] for row in ledger["steps"]],
            "tokens": [row["token"] for row in ledger["steps"]]}

def adopted(ledger, window):
    for row in ledger["steps"]:
        if row["window"] == window:
            return row["aggregate"]
    return None

def review(state):
    from .review import DeliveryReview
    probe = DeliveryReview(state)
    return {**probe.verify(), "published": probe.published(), "obligations": probe.obligations()}
