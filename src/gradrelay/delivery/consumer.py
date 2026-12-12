from .contracts import receipt, validate_ledger
from gradrelay.optimizer.service import step
from gradrelay.windows.service import next_window, validate_consumed
from gradrelay.reduction.service import validate

class Consumer:
    def __init__(self, definitions, ledger, optimizer, allow_retained_drift=False):
        self.definitions = definitions
        self.ledger = ledger
        self.optimizer = optimizer
        self.allow_retained_drift = allow_retained_drift
        validate_ledger(ledger)
        validate_consumed(definitions, [row["window"] for row in ledger["steps"]])

    def apply(self, aggregate, revisions=None):
        aggregate = validate(aggregate)
        name = aggregate["window"]
        for old in self.ledger["steps"]:
            if old["window"] == name:
                if old["evidence"] != aggregate["evidence"] and not self.allow_retained_drift:
                    raise ValueError("consumed evidence changed; reconciliation required")
                # A consumed window is consumed exactly once. After a retain
                # adjudication the pending aggregate may carry newer evidence;
                # restating apply still returns the original receipt and never
                # performs a second optimizer step.
                return old, False
        if next_window(self.definitions, [row["window"] for row in self.ledger["steps"]]) != name:
            raise ValueError("optimizer steps must follow declared window order")
        before = self.optimizer["current"]
        updated, diagnostic = step(self.optimizer, aggregate["gradient"])
        row = receipt(self.ledger["trajectory"], aggregate, before, updated["current"],
                      diagnostic, revisions)
        self.optimizer = updated
        self.ledger["steps"].append(row)
        return row, True

    def lookup(self, token):
        if token in self.ledger["retired"]:
            return {"status": "retired", **self.ledger["retired"][token]}
        for row in self.ledger["steps"]:
            if row["token"] == token:
                return {"status": "active", "receipt": row}
        raise ValueError("unknown published token")

    def verify_chain(self):
        previous = self.optimizer["initial"]
        for row in self.ledger["steps"]:
            if row["before"] != previous:
                raise ValueError("broken optimizer checkpoint chain")
            previous = row["after"]
        if previous != self.optimizer["current"]:
            raise ValueError("current state differs from published chain")
        return True

    def head(self):
        rows = self.ledger["steps"]
        return {"trajectory": self.ledger["trajectory"], "consumed": len(rows),
                "head": rows[-1]["token"] if rows else None,
                "pending_debts": len(self.ledger["debts"]),
                "adjudicated_windows": sorted(self.ledger["adjudications"])}
