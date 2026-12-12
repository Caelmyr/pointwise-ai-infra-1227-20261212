from .contracts import receipt, validate_ledger
from gradrelay.optimizer.service import step
from gradrelay.windows.service import next_window, validate_consumed
from gradrelay.reduction.service import validate

class Consumer:
    def __init__(self, definitions, ledger, optimizer):
        self.definitions = definitions
        self.ledger = ledger
        self.optimizer = optimizer
        validate_ledger(ledger)
        validate_consumed(definitions, [row["window"] for row in ledger["steps"]])

    def apply(self, aggregate):
        aggregate = validate(aggregate)
        name = aggregate["window"]
        for old in self.ledger["steps"]:
            if old["window"] == name:
                if old["evidence"] != aggregate["evidence"]:
                    raise ValueError("consumed evidence changed; reconciliation required")
                return old, False
        if next_window(self.definitions, [row["window"] for row in self.ledger["steps"]]) != name:
            raise ValueError("optimizer steps must follow declared window order")
        before = self.optimizer["current"]
        updated, diagnostic = step(self.optimizer, aggregate["gradient"])
        row = receipt(self.ledger["trajectory"], aggregate, before, updated["current"], diagnostic)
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
                "pending_debts": len(self.ledger["debts"])}
