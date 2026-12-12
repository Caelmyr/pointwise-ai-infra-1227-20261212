from .consumer import Consumer
from gradrelay.optimizer.service import verify_trajectory
from gradrelay.receipts.service import evidence

class DeliveryReview:
    def __init__(self, state):
        self.state = state
        self.consumer = Consumer(state["definitions"], state["ledger"], state["optimizer"])

    def verify(self):
        self.consumer.verify_chain()
        numeric = verify_trajectory(self.state["optimizer"], self.state["ledger"]["steps"])
        return {"valid": numeric["valid"], "numeric": numeric,
                "head": self.consumer.head(), "drift": self.evidence_drift()}

    def evidence_drift(self):
        changes = []
        for row in self.state["ledger"]["steps"]:
            current = evidence(self.state["records"], row["window"])
            if current["fingerprint"] != row["evidence"]:
                changes.append({"window": row["window"], "consumed": row["evidence"],
                                "latest": current["fingerprint"], "token": row["token"]})
        return changes

    def published(self):
        return [{"token": row["token"], "window": row["window"],
                 "step": row["after"]["step"], "trajectory": row["trajectory"]}
                for row in self.state["ledger"]["steps"]]

    def find_step(self, step):
        if type(step) is not int or step < 1:
            raise ValueError("published step must be positive integer")
        for row in self.state["ledger"]["steps"]:
            if row["after"]["step"] == step:
                return self.consumer.lookup(row["token"])
        raise ValueError("step not published")

    def trace(self, token):
        result = self.consumer.lookup(token)
        if result["status"] == "retired":
            return {"status": "retired", "replacement": result.get("replacement"),
                    "reason": result.get("reason")}
        rows = self.state["ledger"]["steps"]
        index = next(i for i, row in enumerate(rows) if row["token"] == token)
        return {"status": "active", "predecessor": rows[index-1]["token"] if index else None,
                "successor": rows[index+1]["token"] if index+1 < len(rows) else None,
                "receipt": result["receipt"]}

    def debt_for(self, window):
        return [row for row in self.state["ledger"]["debts"] if row["window"] == window]

    def obligations(self):
        drift = self.evidence_drift()
        debts = {row["window"] for row in self.state["ledger"]["debts"]}
        return {"unresolved": [row for row in drift if row["window"] not in debts],
                "declared_debt_windows": sorted(debts),
                "retired_tokens": len(self.state["ledger"]["retired"])}

    def evidence_accounts(self):
        """Per consumed window: latest-received vs actually-adopted evidence.

        Under the retain policy these can legitimately differ; whenever they do,
        a matching evidence debt must be declared so parameters can never claim
        to come from evidence that was not adopted.
        """
        from gradrelay.receipts.service import evidence
        ledger = self.state["ledger"]
        debts = {row["window"]: row for row in ledger["debts"]}
        accounts = []
        for row in ledger["steps"]:
            window = row["window"]
            latest = evidence(self.state["records"], window)
            accounts.append({
                "window": window,
                "latest_received": {"fingerprint": latest["fingerprint"],
                                    "revisions": latest["revisions"]},
                "adopted": {"fingerprint": row["evidence"],
                            "revisions": row.get("revisions", {}),
                            "token": row["token"], "step": row["after"]["step"]},
                "drift": latest["fingerprint"] != row["evidence"],
                "declared_debt": debts.get(window)})
        return {"strategy": "retain_trajectory_with_evidence_debt",
                "accounts": accounts,
                "debt_windows": sorted(debts),
                "adjudication_events": list(ledger["adjudication_events"])}
