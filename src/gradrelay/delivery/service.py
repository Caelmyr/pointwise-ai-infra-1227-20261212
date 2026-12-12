from .consumer import Consumer
from .contracts import empty_ledger

def initialize():
    return empty_ledger()

def apply(definitions, ledger, optimizer, aggregate):
    consumer = Consumer(definitions, ledger, optimizer)
    consumer.verify_chain()
    row, changed = consumer.apply(aggregate)
    consumer.verify_chain()
    return consumer.ledger, consumer.optimizer, {"applied": changed, "receipt": row}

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
