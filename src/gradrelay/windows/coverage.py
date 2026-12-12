from .planner import Plan
from gradrelay.receipts.service import selected

class Coverage:
    def __init__(self, definitions, records):
        self.plan = Plan(definitions)
        self.records = records

    def report(self):
        reports = []
        for definition in self.plan.ordered():
            rows = selected(self.records, definition.name)
            status = self.plan.readiness(definition.name, rows)
            reports.append({"window": definition.name, **status,
                            "dimension": definition.dimension,
                            "masked": sum(not row["valid"] for row in rows)})
        return reports

    def ready_prefix(self, consumed=()):
        used = set(consumed)
        ready = []
        blocked = None
        for row in self.report():
            if row["window"] in used:
                continue
            if not row["ready"]:
                blocked = row["window"]
                break
            ready.append(row["window"])
        return {"ready": ready, "blocked_at": blocked}

    def pending_members(self):
        return {row["window"]: row["missing"] for row in self.report() if row["missing"]}

    def unknown_windows(self):
        known = {window.name for window in self.plan.ordered()}
        observed = {row["window"] for row in self.records}
        return sorted(observed-known)

    def validate_training_dimension(self, dimension):
        wrong = [window.name for window in self.plan.ordered() if window.dimension != dimension]
        if wrong:
            raise ValueError("optimizer dimension incompatible with windows: " + ",".join(wrong))
        return True

    def revision_frontier(self):
        result = {}
        for definition in self.plan.ordered():
            rows = selected(self.records, definition.name)
            result[definition.name] = {row["sample"]: row["revision"] for row in rows}
        return result

    def compare_frontier(self, previous):
        current = self.revision_frontier()
        changes = []
        for window, members in current.items():
            old = previous.get(window, {})
            for sample, revision in members.items():
                prior = old.get(sample)
                if prior != revision:
                    changes.append({"window": window, "sample": sample,
                                    "before": prior, "after": revision})
        return changes
