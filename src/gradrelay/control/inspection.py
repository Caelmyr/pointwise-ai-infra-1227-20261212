import copy
from .engine import change
from gradrelay.receipts.service import transport_receive
from gradrelay.windows.service import coverage_report
from gradrelay.delivery.service import review
from gradrelay.optimizer.service import validate

class RelayInspection:
    def __init__(self, state):
        if state is None:
            raise ValueError("relay not initialized")
        self.state = state

    def full(self):
        validate(self.state["optimizer"])
        coverage = coverage_report(self.state["definitions"], self.state["records"],
                                   len(self.state["optimizer"]["current"]["parameters"]))
        delivery = review(self.state)
        delivery["evidence_accounts"] = self.evidence_accounts()
        return {"coverage": coverage, "delivery": delivery,
                "record_revisions": len(self.state["records"]),
                "aggregate_windows": sorted(self.state["aggregates"])}

    def evidence_accounts(self):
        from gradrelay.delivery.review import DeliveryReview
        return DeliveryReview(self.state).evidence_accounts()

    def preview(self, requests):
        if not isinstance(requests, list) or len(requests) > 1000:
            raise ValueError("preview requires bounded request list")
        working = copy.deepcopy(self.state)
        outcomes = []
        for index, request in enumerate(requests):
            try:
                working, result = change(working, request)
                outcomes.append({"index": index, "ok": True, "result": result})
            except (ValueError, KeyError, TypeError) as error:
                outcomes.append({"index": index, "ok": False, "error": str(error)})
                return {"valid": False, "outcomes": outcomes, "committed": False}
        return {"valid": True, "outcomes": outcomes, "committed": False,
                "projected_optimizer": working["optimizer"]["current"]}

    def transport_preview(self, batches):
        records, ledger, result = transport_receive(self.state["records"],
                                                    self.state.get("transport", {}), batches)
        working = copy.deepcopy(self.state)
        working["records"] = records
        working["transport"] = ledger
        return {"transport": result, "inspection": RelayInspection(working).full()}

    def stale_aggregates(self):
        from gradrelay.receipts.service import evidence
        results = []
        for name, aggregate in self.state["aggregates"].items():
            current = evidence(self.state["records"], name)
            if aggregate["evidence"] != current["fingerprint"]:
                results.append({"window": name, "stored": aggregate["evidence"],
                                "latest": current["fingerprint"]})
        return results

    def summary(self):
        inspection = self.full()
        return {"numeric_chain_valid": inspection["delivery"]["valid"],
                "unknown_windows": inspection["coverage"]["unknown_windows"],
                "stale_aggregates": self.stale_aggregates(),
                "unresolved": inspection["delivery"]["obligations"]["unresolved"]}
